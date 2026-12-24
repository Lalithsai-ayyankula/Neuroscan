import resource
import json
import os
from pathlib import Path

from celery import Celery
from psycopg.types.json import Jsonb

from . import ingest, sync
from .store import connect, decrypt, digest, encrypt, save_file

app = Celery("neuroscan", broker="redis://redis:6379/0")
app.conf.update(task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
                task_ignore_result=True, task_soft_time_limit=540, task_time_limit=570,
                broker_connection_retry_on_startup=True, accept_content=["json"])


def add(c, job, source, locator, stage, metadata, payload=None, error=None):
    return c.execute("""insert into batch_items(job,source,locator,stage,metadata,payload,state,error)
        values(%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
        (job,source,locator,stage,Jsonb(metadata),encrypt(payload) if payload else None,
         "failed" if error else "queued",error)).fetchone()["id"]


def expand(c, row, data):
    ext = row["metadata"]["ext"]
    base = row["locator"]
    if ext==".zip":
        manifest=row["metadata"].get("manifest",{})
        with ingest.archive(data) as z:
            count=0
            for n, entry in enumerate(z.infolist()):
                if entry.is_dir():
                    continue
                count+=1
                filename=entry.filename
                suffix=Path(filename).suffix.lower()
                error=None
                source=row["source"]
                if suffix not in ingest.IMAGES or not 0<entry.file_size<=ingest.MAX:
                    error="Unsupported or oversized member"
                else:
                    try:
                        source=save_file(c,row["org"],filename,z.read(entry))
                    except (ValueError, RuntimeError, ingest.zipfile.BadZipFile):
                        error="Corrupt archive member"
                meta={**manifest.get(filename,{}),"ext":suffix,"archive":str(row["source"])}
                add(c,row["job"],source,f"{base}/{n}:{filename}","mri",meta,error=error)
            if not count:
                raise ValueError("Empty archive")
    else:
        count=0
        for index, values in ingest.rows(data,ext):
            count+=1
            add(c,row["job"],row["source"],f"{base}#row{index}","reports",{"row":index},
                json.dumps(values,sort_keys=True).encode(),values.get("_error"))
        if not count:
            raise ValueError("Empty table")
    return "expanded"


def lock_org(c,org):
    c.execute("select pg_advisory_xact_lock(hashtext(%s))",(str(org),))


def register(c,row,fields,fingerprint):
    org,item=row["org"],row["id"]
    lock_org(c,org)
    duplicate=c.execute("""select i.id from batch_items i join batch_jobs j on i.job=j.id
               where j.org=%s and i.fingerprint=%s and i.id<>%s limit 1""",(org,fingerprint,item)).fetchone()
    if duplicate:
        sync.task(c,org,item,"Duplicate content / "+str(duplicate["id"]))
        c.execute("update batch_items set metadata=%s where id=%s",(Jsonb(fields),item))
        return False
    study=sync.match(c,org,item,fields)
    c.execute("update batch_items set metadata=%s,study=%s,fingerprint=%s where id=%s",
              (Jsonb(fields),study,fingerprint,item))
    return True


def report(c,row,data):
    record=None
    ocr_scores=[]
    meta=row["metadata"]
    if "row" in meta:
        record=json.loads(data)
        text="\n".join(f"{k}: {v}" for k,v in record.items())
        method="row "+str(meta["row"])
    else:
        text,method=ingest.document(data,meta["ext"],ocr_scores)
    fields,conflicts=ingest.extract(text,record)
    if ocr_scores:
        fields["ocr_word_confidence"]=round(sum(ocr_scores)/len(ocr_scores),2)
    if conflicts:
        fields["conflicts"]=conflicts
    missing=[k for k in ("patient_id","study_date","modality","classification") if not fields.get(k)]
    if not any(fields.get(k) for k in ("study_uid","accession","study_id")):
        missing.append("study identifier")
    if not register(c,row,fields,digest(data)):
        return "duplicate"
    rid=c.execute("insert into reports(item,body,method) values(%s,%s,%s) returning id",
                  (row["id"],encrypt(text.encode()),method)).fetchone()["id"]
    needs=bool(missing or conflicts or "OCR" in method or fields.get("classification","").lower() not in ingest.LABELS)
    fields["source_spans"]=ingest.references(text, rid, method, record)
    fields["extraction_method"]="rules"
    if "OCR" in method:
        fields["unreadable_pages"]=[i for i,page in enumerate(text.split("\n\f\n"),1) if not page.strip()]
    if len(fields["source_spans"])>=512:
        fields["span_limit_reached"]=True
    needs = needs or fields.get("span_limit_reached") or any(s["certainty"]=="uncertain" for s in fields["source_spans"])
    confidence=None  # No independently validated extraction confidence.
    c.execute("""insert into extraction_results(report,fields,missing,confidence,status)
                 values(%s,%s,%s,%s,%s)""",(rid,Jsonb(fields),Jsonb(missing),confidence,"review" if needs else "extracted"))
    if needs:
        sync.task(c,row["org"],row["id"],"Check report extraction")
    return "llm" if "classification" in missing and os.getenv("PLATFORM_LOCAL_LLM")=="1" else "sync"


def image(c,row,data):
    from .imaging import infer
    fields=dict(row["metadata"])
    result,quality,metadata,version,preview,overlay=infer(data,fields["ext"])
    conflicts=[k for k,v in metadata.items() if fields.get(k) and fields[k]!=v]
    if conflicts:
        fields.update(conflicts=conflicts,manifest=dict(fields))
    fields.update(metadata)
    if not register(c,row,fields,digest(data)):
        return "duplicate"
    model=c.execute("""insert into model_versions(architecture,digest) values('ResNet50',%s)
                       on conflict(digest) do update set digest=excluded.digest returning id""",(version,)).fetchone()["id"]
    iid=c.execute("insert into mri_images(item,quality,preview) values(%s,%s,%s) returning id",
                  (row["id"],Jsonb(quality),encrypt(preview))).fetchone()["id"]
    aid=c.execute("insert into mri_analyses(image,model,result) values(%s,%s,%s) returning id",
                  (iid,model,Jsonb(result))).fetchone()["id"]
    c.execute("insert into gradcam_artifacts(analysis,content) values(%s,%s)",(aid,encrypt(overlay)))
    sync.task(c,row["org"],row["id"],"Review MRI output")
    return "llm"


def language(c,row):
    from .local import ask, Extraction, Explanation
    if row["metadata"].get("explain_ids"):
        for xid in row["metadata"]["explain_ids"]:
            conflict=c.execute("""select comparison,evidence,explanation from cross_validations
                            where id=%s and (source_a=%s or source_b=%s)""",(xid,row["id"],row["id"])).fetchone()
            if not conflict:
                continue
            # Never include patient identifiers. Explain only the supplied comparison.
            if conflict["comparison"]=="patient_id":
                continue
            if conflict["evidence"].get("outcome") in {"unable_to_compare","insufficient_evidence"}:
                continue
            text=json.dumps({**conflict,"evidence":{k:conflict["evidence"][k] for k in ("report","image")}})
            try:
                answer=ask(Explanation,"Explain this mismatch without choosing a preferred source. Quote an exact evidence substring.",text)
                if answer and answer.evidence in text:
                    c.execute("update cross_validations set llm_explanation=%s where id=%s",
                              (Jsonb(answer.model_dump()),xid))
            except Exception:
                sync.task(c,row["org"],row["id"],"Discrepancy explanation unavailable")
        return "done"
    item=row["id"]
    if row["kind"]=="reports":
        r=c.execute("select * from reports where item=%s",(item,)).fetchone()
        text=decrypt(r["body"]).decode()
        try:
            proposal=ask(Extraction,"Extract only an explicitly stated category and its exact source sentence. Use empty strings if absent.",text)
            if proposal and proposal.category and proposal.category in proposal.quote and proposal.quote in text:
                start=text.index(proposal.quote)
                c.execute("update extraction_results set fields=fields || %s where report=%s",
                          (Jsonb({"unverified_proposal":dict(**proposal.model_dump(),method="ollama",
                            model=os.environ["OLLAMA_MODEL"],document_id=str(r["id"]),start=start,
                            end=start+len(proposal.quote),confidence=None)}),r["id"]))
            else:
                sync.task(c,row["org"],item,"Unsupported or absent extraction proposal")
        except Exception:
            sync.task(c,row["org"],item,"Local extraction unavailable")
        return "sync"
    from backend.app.summary import create_review, generate_summary
    rec=c.execute("select m.* from mri_images i join mri_analyses m on m.image=i.id where i.item=%s",(item,)).fetchone()
    result=rec["result"]
    args=(str(item),result["predicted_class"],result["confidence"],result["probabilities"])
    if os.getenv("PLATFORM_LOCAL_LLM")=="1":
        result["summary"],result["summary_source"]=create_review(*args)
        from backend.app.quality import evaluate
        evidence=dict(result,id=str(item),scope="Research only. Professional review required.",
                      gradcam={"layer":"layer4[-1]","overlay_available":True,"target_class":result["predicted_class"]},
                      warnings={"recommendation":result["summary"].partition("Review recommendation:")[2].partition("Limitations:")[0].strip(),
                                "limitations":result["summary"].partition("Limitations:")[2].strip()})
        assessment=evaluate(evidence)
        c.execute("insert into judge_evaluations(analysis,assessment) values(%s,%s)",
                  (rec["id"],Jsonb(assessment.model_dump())))
    else:
        result.update(summary=generate_summary(*args),summary_source="Template / local LLM disabled")
    c.execute("update mri_analyses set result=%s where id=%s",(Jsonb(result),rec["id"]))
    return "sync"


def export(c,row):
    from .queries import records
    entries=records(c,row["org"],None)
    reviews=c.execute("""select t.item,t.discrepancy,t.reason,t.status,t.comment,t.reviewer,x.source_a,x.source_b,
                         x.comparison,x.evidence,x.explanation,x.llm_explanation from review_tasks t
                         left join cross_validations x on x.id=t.discrepancy where t.org=%s""",(row["org"],)).fetchall()
    artifact=save_file(c,row["org"],"neuroscan-export.json",
                       json.dumps(dict(records=entries,reviews=reviews),default=str).encode())
    c.execute("insert into export_jobs(item,artifact) values(%s,%s)",(row["id"],artifact))
    return "done"


def execute(c,row):
    if row["kind"]=="export":
        return export(c,row)
    if row["stage"]=="llm":
        return language(c,row)
    if row["stage"]=="sync":
        lock_org(c,row["org"])
        sync.synchronize(c,row["org"],row["study"],row["id"])
        if os.getenv("PLATFORM_LOCAL_LLM")=="1":
            ids=[str(r["id"]) for r in c.execute("""select id from cross_validations where
                (source_a=%s or source_b=%s) and llm_explanation is null and comparison!='patient_id' limit 4""",
                (row["id"],row["id"]))]
            if ids:
                c.execute("update batch_items set metadata=metadata || %s where id=%s",
                          (Jsonb({"explain_ids":ids}),row["id"]))
                return "llm"
        return "done"
    if row["error"] in ("Unsupported or oversized member","Corrupt archive member","Column count mismatch"):
        raise ValueError("Invalid source")
    if row["payload"]:
        data=decrypt(row["payload"])
    else:
        file=c.execute("select content,digest from files where id=%s and org=%s",(row["source"],row["org"])).fetchone()
        data=decrypt(file["content"])
        if digest(data)!=file["digest"]:
            raise ValueError("Integrity failure")
    if row["metadata"].get("ext") in (".csv",".xlsx",".zip"):
        return expand(c,row,data)
    return image(c,row,data) if row["kind"]=="mri" else report(c,row,data)


@app.task
def process(item,stage):
    with connect() as c:
        row=c.execute("""update batch_items i set owner_token=gen_random_uuid(),state='running',tries=tries+1,lease=now()+interval '10 minutes'
            from batch_jobs j where i.id=%s and i.job=j.id and not j.cancelled and i.stage=%s and i.state='queued'
            returning i.*,j.org,j.kind""",(item,stage)).fetchone()
        if not row:
            return
        attempt=c.execute("insert into processing_attempts(item,stage) values(%s,%s) returning id",(item,stage)).fetchone()["id"]
    try:
        with connect() as c:
            outcome=execute(c,row)
            current=c.execute("select state,tries,owner_token from batch_items where id=%s for update",(item,)).fetchone()
            if not current or current["state"]!="running" or current["owner_token"]!=row["owner_token"]:
                raise InterruptedError()
            terminal=outcome in ("expanded","done","duplicate")
            next_stage=outcome if not terminal else stage
            c.execute("""update batch_items set state=%s,stage=%s,lease=null,error=null,tries=0,
                         finished=case when %s then clock_timestamp() end where id=%s""",
                      (outcome if terminal else "queued",next_stage,terminal,item))
            c.execute("update processing_attempts set ended=clock_timestamp(),outcome=%s,peak_kib=%s where id=%s",(outcome,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,attempt))
    except Exception as exc:
        with connect() as c:
            final=row["tries"]>=3 or isinstance(exc,(ValueError,KeyError,ingest.zipfile.BadZipFile))
            error=type(exc).__name__
            c.execute("""update batch_items set state=%s,error=%s,lease=now()+interval '3 seconds'
                         where id=%s and state='running' and owner_token=%s and stage=%s""",
                      ("failed" if final else "queued",error,item,row["owner_token"],stage))
            c.execute("update processing_attempts set ended=clock_timestamp(),outcome=%s where id=%s",(error,attempt))

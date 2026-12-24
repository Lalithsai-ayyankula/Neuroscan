from psycopg.types.json import Jsonb
from .ingest import LABELS, HEDGE, NEGATIVE, references
from .store import decrypt
from datetime import date


def task(c, org, item, reason, discrepancy=None):
    c.execute("""insert into review_tasks(org,item,reason,discrepancy) values(%s,%s,%s,%s)
                 on conflict(item,reason) do nothing""", (org,item,reason,discrepancy))


def unusable(value):
    return value and (len(value)>128 or value.strip().casefold() in
                      {"","unknown","n/a","none","null","anonymous","-","missing"})


def match(c, org, item, fields):
    keys = [fields.get(k) for k in ("study_id","accession","study_uid")]
    external = fields.get("patient_id")
    if any(unusable(v) for v in [*keys,external]):
        task(c,org,item,"Unusable identifier requires review")
        return None
    # Clinical disagreements still block comparison, not identifier matching.
    if not any(keys) or set(fields.get("conflicts") or ()) - {"classification","study_date","modality"}:
        task(c, org, item, "Missing or conflicting study identifiers")
        return None
    found = c.execute("""select s.*,p.external_id from studies s left join patients p on p.id=s.patient
                         where s.org=%s and (s.study_id=%s or s.accession=%s or s.study_uid=%s)""",
                      (org,*keys)).fetchall()
    if found:
        s = found[0]
        conflict = any(value and s[k] and s[k]!=value for k,value in zip(("study_id","accession","study_uid"),keys))
        if len(found)>1 or conflict or (external and s["external_id"] and external!=s["external_id"]):
            task(c,org,item,"Ambiguous patient or study association")
            return None
    patient = None
    if external:
        patient = c.execute("""insert into patients(org,external_id) values(%s,%s)
                    on conflict(org,external_id) do update set external_id=excluded.external_id returning id""",
                            (org,external)).fetchone()["id"]
    else:
        task(c,org,item,"Missing patient ID")
    if found:
        c.execute("""update studies set patient=coalesce(patient,%s), study_id=coalesce(study_id,%s),
                     accession=coalesce(accession,%s), study_uid=coalesce(study_uid,%s) where id=%s""",
                  (patient,*keys,s["id"]))
        return s["id"]
    return c.execute("""insert into studies(org,patient,study_id,accession,study_uid)
                        values(%s,%s,%s,%s,%s) returning id""",(org,patient,*keys)).fetchone()["id"]


CLINICAL = {"classification","finding","impression","conclusion","abnormality"}


def verified_spans(report, spans):
    """Compare against a fresh parse of the decrypted body, including omitted conflicts."""
    body, rid = report.get("_body"), report.get("_report_id")
    if not rid or not isinstance(body,str) or not body.strip() or not spans:
        return False
    for s in spans:
        if not isinstance(s,dict) or s.get("document_id") != str(rid):
            return False
        start,end = s.get("start"),s.get("end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(body):
            return False
        if "text_span" in s and s["text_span"] != body[start:end]:
            return False
    return spans == references(body,rid,report.get("_method") or "docx")


def category_outcome(report, image, result, spans=()):
    """Only compare explicit categories with corroborated identity and acquisition context."""
    shared = False
    if any(unusable(s.get(k)) for s in (report,image) for k in ("patient_id","study_uid","accession","study_id")):
        return "unable_to_compare", "Unusable identifier"
    for key in ("study_uid","accession","study_id"):
        a,b = report.get(key), image.get(key)
        if a and b:
            if a != b:
                return "unable_to_compare", "Study identifiers disagree"
            shared = True
    if not shared or report.get("conflicts") or image.get("conflicts"):
        return "unable_to_compare", "Association requires review"
    if not report.get("patient_id") or report["patient_id"] != image.get("patient_id"):
        return "insufficient_evidence", "Patient identity not corroborated"
    try:
        if date.fromisoformat(report.get("study_date","")) != date.fromisoformat(image.get("study_date","")):
            return "unable_to_compare", "Study dates differ"
    except (TypeError,ValueError):
        return "insufficient_evidence", "Missing or invalid study date"
    if any((s.get("modality") or "").upper() not in ("MR","MRI") for s in (report,image)):
        return "unable_to_compare", "MRI modality not corroborated"
    text = (report.get("classification") or "").strip()
    if (result or {}).get("predicted_class") not in LABELS.values():
        return "unable_to_compare", "No supported model output"
    if not isinstance(spans,(list,tuple)) or len(spans)>=512 or any(not isinstance(s,dict) for s in spans):
        return "insufficient_evidence", "Incomplete source attribution"
    if report.get("ocr_review") or any(s.get("extraction_method")=="rules/ocr" for s in spans):
        return "insufficient_evidence", "OCR evidence requires verification"
    if HEDGE.search(text) or any(s.get("certainty")=="uncertain" for s in spans):
        return "insufficient_evidence", "Uncertain report wording requires review"
    if not text:
        if any(s.get("polarity")=="negative" for s in spans):
            return "explicit_negative", "Negative statement present. Its scope needs review."
        if any(s.get("section") in CLINICAL for s in spans):
            return "report_only", "Narrative findings cannot be mapped to a model category"
        return "model_only", "No explicit report category. Absence of wording is not a negative finding."
    if text.lower() not in LABELS:
        if NEGATIVE.search(text):
            return "explicit_negative", "Negative wording cannot establish a four-class label"
        return "report_only", "Report wording is outside the classifier vocabulary"
    if not verified_spans(report,spans):
        return "insufficient_evidence", "Missing or unverifiable source spans"
    category = LABELS[text.lower()]
    polarity = "negative" if category=="No Tumor" else "positive"
    if not any(s["section"] in ("classification","impression") and s["category"]==category
               and s["polarity"]==polarity and s["certainty"]=="explicit" for s in spans):
        return "insufficient_evidence", "No explicit supporting category span"
    if any(s.get("category") and s["category"] != category for s in spans):
        return "insufficient_evidence", "Conflicting explicit categories require review"
    if any(s["section"] in CLINICAL and s["polarity"]=="negative" and s["category"]!=category for s in spans):
        return "insufficient_evidence", "Review the scope of negative observations before comparing"
    if LABELS[text.lower()] == result["predicted_class"]:
        return "agreement", "Explicit categories agree. Other findings were not evaluated."
    return "potential_discrepancy", "Report and classifier differ. Neither source is automatically preferred."


def compare(report, image, result, spans=(), *, decision=None):
    for key in ("study_date","modality","patient_id"):
        a,b = report.get(key),image.get(key)
        if not a or not b:
            yield key, a,b,"Missing comparison value"
        elif key=="study_date" and a.replace("-","")!=b.replace("-",""):
            yield key,a,b,"Study dates differ"
        elif key=="modality" and (a.upper() not in ("MR","MRI") or b.upper() not in ("MR","MRI")):
            yield key,a,b,"Modality requires review"
        elif key=="patient_id" and a!=b:
            yield key,a,b,"Patient identifiers disagree"
    outcome, reason = decision or category_outcome(report,image,result,spans)
    if outcome != "agreement":
        yield "classification",report.get("classification"),(result or {}).get("predicted_class"),reason


def synchronize(c, org, study, item):
    if not study:
        return
    rows = c.execute("""select a.id aid,b.id bid,a.metadata report,b.metadata image,m.result,
            m.id prediction_id,r.id report_id,r.method,r.body,e.fields->'source_spans' spans
            from batch_items a join reports r on r.item=a.id
            left join extraction_results e on e.report=r.id
            join batch_jobs ja on a.job=ja.id
            join batch_items b on b.study=a.study join batch_jobs jb on jb.id=b.job join mri_images i on i.item=b.id
            join mri_analyses m on m.image=i.id where a.study=%s and ja.org=%s and jb.org=%s
            and (b.id=%s or exists(select 1 from reports incoming where incoming.item=%s))""",
            (study,org,org,item,item)).fetchall()
    # Revisit earlier pairs on report arrival so a later conflict supersedes prior agreement.
    bodies = {}
    pairs = []
    decisions = {}
    for row in rows:
        rid = row["report_id"]
        if rid not in bodies:
            bodies[rid] = decrypt(row["body"]).decode() if row.get("body") else None
        report = dict(row["report"],ocr_review="OCR" in (row.get("method") or ""),
                      _report_id=rid,_body=bodies[rid],_method=row.get("method"))
        args = report,row["image"],row["result"],row["spans"]
        pair, pair_reason = category_outcome(*args)
        pairs.append((row,args,pair,pair_reason))
        decisions.setdefault(row["prediction_id"],{})[rid] = (
            LABELS[report["classification"].lower()] if pair in ("agreement","potential_discrepancy") else None)
    for row,args,pair,pair_reason in pairs:
        rid = row["report_id"]
        spans = row["spans"] if isinstance(row["spans"],list) else []
        linked = decisions[row["prediction_id"]]
        competing = len(linked)>1 and (None in linked.values() or len(set(linked.values()))>1)
        outcome, reason = pair, pair_reason
        if competing:
            outcome, reason = "insufficient_evidence", "Competing study reports require adjudication"
            detail = dict(pair_outcome=pair,pair_reason=pair_reason,study_status="adjudication_required",
                          prediction_id=str(row["prediction_id"]),study_id=str(study))
            c.execute("""update extraction_results set fields=jsonb_set(
                         fields #- array['agreements',%s]::text[], '{adjudications}',
                         coalesce(fields->'adjudications','{}'::jsonb) || %s) where report=%s""",
                      (str(row["prediction_id"]),Jsonb({str(row["prediction_id"]):detail}),rid))
        if outcome == "agreement":
            # Keep agreement out of the discrepancy queue. Key by analysis for idempotent replay.
            c.execute("""update extraction_results set fields=jsonb_set(fields,'{agreements}',
                         coalesce(fields->'agreements','{}'::jsonb) || %s) where report=%s""",
                      (Jsonb({str(row["prediction_id"]):dict(study_id=str(study),method="rules",reason=reason,
                             report_id=str(rid),span_indices=[i for i,s in enumerate(spans) if s["section"] in CLINICAL])}),
                       row["report_id"]))
        for key,a,b,reason in compare(*args,decision=(outcome,reason)):
            evidence = dict(report=a,image=b,study_id=str(study),report_id=str(row["report_id"]),
                            prediction_id=str(row["prediction_id"]),method="rules",
                            outcome=outcome if key=="classification" else
                            ("insufficient_evidence" if not a or not b else "context_conflict"),
                            span_indices=[n for n,s in enumerate(spans) if key=="classification" or
                                          (isinstance(s,dict) and s.get("section")==key)])
            if competing and key=="classification":
                evidence.update(detail)
            record = c.execute("""insert into cross_validations(source_a,source_b,comparison,evidence,explanation)
                     values(%s,%s,%s,%s,%s) on conflict do nothing returning id""",
                     (row["aid"],row["bid"],key,Jsonb(evidence),reason)).fetchone()
            if record:
                task(c,org,row["aid"],key+" / "+reason+" / "+str(row["bid"]),record["id"])
            elif competing and key=="classification" and not c.execute(
                    """select 1 from cross_validations where source_a=%s and source_b=%s
                       and comparison='classification' and evidence->>'study_status'='adjudication_required'""",
                    (row["aid"], row["bid"])).fetchone():
                # A previously reviewed pair is immutable. Open a distinct study-level task.
                task(c,org,row["aid"],reason+" / "+str(row["bid"]))

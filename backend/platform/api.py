import json
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import redis
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from . import conversations, ingest, jobs, queries, sync
from .review_flagging import aggregate_review_flags
from .store import audit, connect, decrypt, digest, migrate, password, save_file


@asynccontextmanager
async def lifespan(_):
    migrate()
    yield


app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
prefix="/api/platform"
cache=redis.Redis(host="redis",socket_timeout=3)


@app.middleware("http")
async def private(request,call_next):
    response=await call_next(request)
    response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    return response


class Login(BaseModel):
    login: str = Field(min_length=1,max_length=80)
    password: str = Field(min_length=12,max_length=256)


class Account(Login):
    role: Literal["admin","reviewer","viewer"]


class Review(BaseModel):
    status: Literal["resolved","deferred","open"]
    comment: str = Field(min_length=1,max_length=2000)
    study: UUID|None=None


def user(authorization:str=Header("")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401,"Sign in required")
    token=digest(authorization[7:].encode())
    with connect() as c:
        identity=c.execute("""select s.org,s.user_id,m.role,u.login,o.name organization
                from sessions s join memberships m using(org,user_id)
                join users u on u.id=s.user_id join organizations o on o.id=s.org
                where s.token=%s and s.expires>now()""",(token,)).fetchone()
    if not identity:
        raise HTTPException(401,"Session expired")
    return identity


app.include_router(conversations.router(user))


def permit(u,*roles):
    if u["role"] not in roles:
        raise HTTPException(403,"Insufficient role")


@app.post(prefix+"/login")
def login(body:Login):
    key="login:"+digest(body.login.encode())
    if cache.incr(key)==1:
        cache.expire(key,300)
    if int(cache.get(key) or 0)>15:
        raise HTTPException(429,"Retry later")
    with connect() as c:
        row=c.execute("""select u.password,u.id user_id,m.org from users u
                        join memberships m on u.id=m.user_id where login=%s""",(body.login,)).fetchone()
        if not row or not secrets.compare_digest(row["password"],password(body.password,row["password"].split(":")[0])):
            raise HTTPException(401,"Invalid credentials")
        token=secrets.token_urlsafe(40)
        c.execute("insert into sessions values(%s,%s,%s,now()+interval '8 hours')",
                  (digest(token.encode()),row["org"],row["user_id"]))
        audit(c,row,"login",row["user_id"])
        cache.delete(key)
        return {"token":token}


@app.post(prefix+"/logout")
def logout(authorization:str=Header(""),u=Depends(user)):
    with connect() as c:
        c.execute("delete from sessions where token=%s",(digest(authorization[7:].encode()),))
        audit(c,u,"logout",u["user_id"])
    return {"ok":True}


@app.post(prefix+"/users")
def provision(account:Account,u=Depends(user)):
    permit(u,"admin")
    try:
        with connect() as c:
            uid=c.execute("insert into users(login,password) values(%s,%s) returning id",
                          (account.login,password(account.password))).fetchone()["id"]
            c.execute("insert into memberships values(%s,%s,%s)",(u["org"],uid,account.role))
            audit(c,u,"user.created",uid)
            return {"id":uid}
    except UniqueViolation:
        raise HTTPException(409,"Login unavailable")


@app.get(prefix+"/overview")
def overview(u=Depends(user)):
    with connect() as c:
        org=u["org"]
        review_flagging=aggregate_review_flags(c,org)
        totals=c.execute("""select count(*) filter(where j.kind='mri' and i.state='done') images,
            count(*) filter(where j.kind='reports' and i.state='done') reports,
            count(distinct i.study) studies,count(distinct s.patient) patients,
            count(*) filter(where i.state='duplicate') duplicates,
            count(*) filter(where i.state='failed') failed,
            count(*) filter(where i.state in ('running','queued')) pending
            from batch_items i join batch_jobs j on i.job=j.id left join studies s on s.id=i.study
            where j.org=%s""",(org,)).fetchone()
        # Count tasks once, independently of image/report joins or queue pagination.
        totals.update(c.execute("""select
            count(*) filter(where status!='resolved') reviews,
            count(*) filter(where status='resolved') completed_reviews,
            count(*) filter(where status='deferred') deferred_reviews
            from review_tasks where org=%s""",(org,)).fetchone())
        distribution=c.execute("""select coalesce(m.result->>'predicted_class','Unknown') label,count(*) n
            from mri_analyses m join mri_images im on im.id=m.image join batch_items i on i.id=im.item
            join batch_jobs j on j.id=i.job where j.org=%s group by 1""",(org,)).fetchall()
        missing=c.execute("""select k,count(*) n from extraction_results e join reports r on r.id=e.report
            join batch_items i on i.id=r.item join batch_jobs j on j.id=i.job,
            lateral jsonb_array_elements_text(e.missing) k where j.org=%s group by k""",(org,)).fetchall()
        return dict(user=u,totals=totals,distribution=distribution,missing=missing,
                    batches=queries.batches(c,org),local_llm=os.getenv("PLATFORM_LOCAL_LLM")=="1",
                    review_flagging=review_flagging)


@app.get(prefix+"/metrics")
def metrics(u=Depends(user)):
    path=Path("reports/classification_metrics.json")
    if not path.is_file():
        return None
    data=json.loads(path.read_text())
    data.pop("misclassified_cases",None)
    for key in ("false_positive_cases","false_negative_cases"):
        data["binary_abnormality"].pop(key,None)
    return data


@app.post(prefix+"/batches/{kind}",status_code=202)
def submit(kind:Literal["reports","mri","export"], files:list[UploadFile]=File(default=[]),
           manifest:UploadFile|None=File(None), idempotency_key:UUID|None=Header(None),u=Depends(user)):
    permit(u,"admin") if kind=="export" else permit(u,"admin","reviewer")
    if kind!="export" and not 1<=len(files)<=999:
        raise HTTPException(422,"Choose 1 to 999 files or use a ZIP or table")
    key=str(idempotency_key or uuid4())
    with connect() as c:
        job=c.execute("""insert into batch_jobs(org,creator,kind,request_key) values(%s,%s,%s,%s)
                       on conflict do nothing returning id""",(u["org"],u["user_id"],kind,key)).fetchone()
        if not job:
            old=c.execute("select id,kind,creator from batch_jobs where org=%s and request_key=%s",(u["org"],key)).fetchone()
            if old["kind"]!=kind or old["creator"]!=u["user_id"]:
                raise HTTPException(409,"Request key already used")
            return {"id":old["id"]}
        jid=job["id"]
        audit(c,u,"batch."+kind,jid)
        if kind=="export":
            jobs.add(c,jid,None,"export","reports",{})
            return job
        manifest_rows={}
        if manifest:
            ext=Path(manifest.filename or "").suffix.lower()
            raw=manifest.file.read(ingest.MAX+1)
            if ext not in (".csv",".xlsx") or len(raw)>ingest.MAX:
                raise HTTPException(422,"Use a CSV or XLSX manifest under 10 MB")
            try:
                for _,rec in ingest.rows(raw,ext):
                    name=rec["file"]
                    if name in manifest_rows:
                        raise ValueError()
                    manifest_rows[name]={k:v for k,v in rec.items() if k in ingest.KEYS}
            except Exception:
                raise HTTPException(422,"Manifest requires unique file values and valid rows")
            mid=save_file(c,u["org"],manifest.filename,raw)
            c.execute("update batch_jobs set manifest=%s where id=%s",(mid,jid))
        size=0
        for n,f in enumerate(files):
            name=Path(f.filename or "unnamed").name[:300]
            ext=Path(name).suffix.lower()
            limit=100*1024**2 if ext==".zip" else ingest.MAX
            data=f.file.read(limit+1)
            size+=len(data)
            if size>200*1024**2 or len(data)>limit:
                raise HTTPException(413,"Individual file or batch too large")
            ok=ext in (ingest.DOCUMENTS if kind=="reports" else ingest.IMAGES|{".zip"})
            src=save_file(c,u["org"],name,data)
            meta={"ext":ext,**manifest_rows.get(name,{})}
            if ext==".zip":
                meta["manifest"]=manifest_rows
            stage="mri" if kind=="mri" and ext!=".zip" else "ocr"
            jobs.add(c,jid,src,str(n)+":"+name,stage,meta,error=None if ok and data else "Unsupported or empty file")
        return job


@app.get(prefix+"/jobs/{jid}")
def progress(jid:UUID,u=Depends(user),offset:int=Query(0,ge=0)):
    with connect() as c:
        audit(c,u,"batch.read",jid)
        return c.execute("""select i.id,i.locator,i.stage,i.state,i.error,i.tries,i.study,
            (select jsonb_agg(to_jsonb(a) order by started) from processing_attempts a where a.item=i.id) attempts
            from batch_items i join batch_jobs j on i.job=j.id where j.org=%s and j.id=%s
            order by i.created,i.id limit 100 offset %s""",(u["org"],jid,offset)).fetchall()


@app.post(prefix+"/jobs/{jid}/{action}")
def control(jid:UUID,action:Literal["cancel","retry"],u=Depends(user)):
    permit(u,"admin","reviewer")
    with connect() as c:
        row=c.execute("select * from batch_jobs where id=%s and org=%s for update",(jid,u["org"])).fetchone()
        if not row:
            raise HTTPException(404,"Unknown batch")
        if row["kind"]=="export":
            permit(u,"admin")
        c.execute("update batch_jobs set cancelled=%s where id=%s",(action=="cancel",jid))
        if action=="cancel":
            c.execute("update batch_items set state='cancelled' where job=%s and state in ('queued','running')",(jid,))
        else:
            c.execute("""update batch_items set state='queued',tries=0,lease=null,error=null where job=%s
                         and state in ('failed','cancelled') and coalesce(error,'') not in ('Unsupported or empty file','Unsupported or oversized member',
                             'Corrupt archive member','Column count mismatch')""",(jid,))
        audit(c,u,action,jid)
        return {"ok":True}


@app.get(prefix+"/records")
def records(u=Depends(user),query:str="",study:UUID|None=None,offset:int=Query(0,ge=0)):
    with connect() as c:
        audit(c,u,"records.read",study)
        return queries.records(c,u["org"],50,offset,query,study)


@app.get(prefix+"/items/{item}/{part}")
def read_item(item:UUID,part:Literal["source","text","preview","overlay","export"],u=Depends(user)):
    if part in ("export","source"):
        permit(u,"admin")
    with connect() as c:
        field={"source":"f.content","text":"r.body","preview":"im.preview","overlay":"g.content","export":"ef.content"}[part]
        row=c.execute(f"""select {field} content from batch_items i join batch_jobs j on j.id=i.job
            left join files f on f.id=i.source left join reports r on r.item=i.id
            left join mri_images im on im.item=i.id left join mri_analyses m on m.image=im.id
            left join gradcam_artifacts g on g.analysis=m.id left join export_jobs x on x.item=i.id
            left join files ef on ef.id=x.artifact where i.id=%s and j.org=%s""",(item,u["org"])).fetchone()
        if not row or not row["content"]:
            raise HTTPException(404,"Unavailable")
        audit(c,u,"read."+part,item)
        return Response(decrypt(row["content"]),media_type={"source":"application/octet-stream","text":"text/plain",
                        "export":"application/json"}.get(part,"image/jpeg"))


@app.get(prefix+"/reviews")
def reviews(u=Depends(user),offset:int=Query(0,ge=0),cross:bool=False):
    with connect() as c:
        audit(c,u,"reviews.read",None)
        return c.execute("""select t.*,i.study,i.locator,i.metadata,x.source_a,x.source_b,x.comparison,x.evidence,x.explanation,x.llm_explanation
            from review_tasks t join batch_items i on t.item=i.id left join cross_validations x on x.id=t.discrepancy
            where t.org=%s and (not %s or t.discrepancy is not null)
            order by (status='resolved'),t.id limit 50 offset %s""",(u["org"],cross,offset)).fetchall()


@app.post(prefix+"/reviews/{tid}")
def decide(tid:UUID,body:Review,u=Depends(user)):
    permit(u,"admin","reviewer")
    with connect() as c:
        sync_id=None
        jobs.lock_org(c,u["org"])
        task=c.execute("select * from review_tasks where id=%s and org=%s for update",(tid,u["org"])).fetchone()
        if not task:
            raise HTTPException(404,"Unknown task")
        if body.study:
            if not c.execute("select id from studies where id=%s and org=%s",(body.study,u["org"])).fetchone():
                raise HTTPException(404,"Unknown study")
            if not c.execute("update batch_items set study=%s where id=%s and study is null returning id",
                             (body.study,task["item"])).fetchone():
                raise HTTPException(409,"Already linked")
            sync_id=body.study
        c.execute("update review_tasks set status=%s,comment=%s,reviewer=%s where id=%s",
                  (body.status,body.comment,u["user_id"],tid))
        sync.synchronize(c,u["org"],sync_id,task["item"])
        audit(c,u,"review."+body.status,tid)
        return {"ok":True}

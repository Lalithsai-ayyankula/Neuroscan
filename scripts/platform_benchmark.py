"""Run inside the backend container. Creates an isolated synthetic organization."""
import csv
import io
import json
import secrets
import time
import uuid
import requests
from backend.platform.store import connect,password


def client():
    name="synthetic-"+uuid.uuid4().hex
    pwd=secrets.token_urlsafe(32)
    with connect() as c:
        org=c.execute("insert into organizations(name) values(%s) returning id",(name,)).fetchone()["id"]
        uid=c.execute("insert into users(login,password) values(%s,%s) returning id",(name,password(pwd))).fetchone()["id"]
        c.execute("insert into memberships values(%s,%s,'admin')",(org,uid))
    api=requests.Session()
    url="http://localhost:8000/api/platform"
    login=api.post(url+"/login",json={"login":name,"password":pwd},timeout=15)
    login.raise_for_status()
    api.headers["Authorization"]="Bearer "+login.json()["token"]
    return api,url


def wait(api,url,jid,timeout=300):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        result=api.get(url+"/overview",timeout=10)
        result.raise_for_status()
        job=next(j for j in result.json()["batches"] if j["id"]==jid)
        if not job["pending"]:
            return job
        time.sleep(.4)
    raise TimeoutError(jid)


def benchmark(api,url,n):
    out=io.StringIO()
    writer=csv.writer(out)
    keys=["patient_id","study_id","modality","study_date","classification"]
    writer.writerow(keys)
    expected={}
    for i in range(n):
        row=[f"SYN-{n}-{i}",f"TEST-{n}-{i}","MR","2026-01-01",
             ("Glioma","Meningioma","Pituitary","No Tumor")[i%4]]
        expected[f"0:synthetic.csv#row{i+2}"]=dict(zip(keys,row))
        writer.writerow(row)
    start=time.monotonic()
    r=api.post(url+"/batches/reports",files={"files":("synthetic.csv",out.getvalue())},timeout=20)
    r.raise_for_status()
    jid=r.json()["id"]
    job=wait(api,url,jid)
    elapsed=time.monotonic()-start
    with connect() as c:
        data=c.execute("""select i.locator,e.fields from batch_items i join reports r on r.item=i.id
                 join extraction_results e on e.report=r.id where i.job=%s""",(jid,)).fetchall()
        metrics=c.execute("""select percentile_cont(.95) within group(order by extract(epoch from i.finished-j.created)) p95_seconds,
            (select max(peak_kib) from processing_attempts a join batch_items b on b.id=a.item where b.job=%s) peak_worker_kib
            from batch_items i join batch_jobs j on j.id=i.job where i.job=%s and state='done'""",(jid,jid)).fetchone()
    hits=sum(row["fields"].get(k)==v for row in data for k,v in expected[row["locator"]].items())
    print(json.dumps(dict(records=n,completed=job["completed"],elapsed_s=round(elapsed,3),
                          records_s=round(job["completed"]/elapsed,2),failure_rate=job["failed"]/n,
                          exact_field_accuracy=hits/(n*len(keys)),**metrics)),flush=True)


if __name__=="__main__":
    api,url=client()
    for n in (100,500,1000):
        benchmark(api,url,n)

"""Opt-in isolated platform tests. Each run uses generated organization IDs."""
import io
import json
import os
import time
import uuid
import zipfile

import pytest

if os.getenv("RUN_PLATFORM_TESTS") != "1":
    pytest.skip("Run in the platform Compose stack", allow_module_level=True)

from PIL import Image,ImageDraw,ImageFont
from backend.platform import ingest, jobs, sync
from backend.platform.dispatch import recover
from backend.platform.store import connect,encrypt,decrypt
from scripts.platform_benchmark import client,wait


@pytest.fixture(scope="module")
def workspace():
    return client()


def submit(workspace,kind,inputs,**kwargs):
    api,url=workspace
    response=api.post(url+"/batches/"+kind,files=inputs,timeout=20,**kwargs)
    assert response.status_code==202,response.text
    return wait(api,url,response.json()["id"])


def table():
    return b"patient_id,study_id,accession,modality,study_date,classification\nSYN-1,A1,C1,MR,2026-01-01,Glioma\n"


def test_formats():
    from openpyxl import Workbook
    x=io.BytesIO()
    book=Workbook()
    book.active.append(["patient_id","study_id"])
    book.active.append(["SYN","TEST"])
    book.save(x)
    assert list(ingest.rows(x.getvalue(),".xlsx"))[0][1]["study_id"]=="TEST"
    doc=io.BytesIO()
    with zipfile.ZipFile(doc,"w") as z:
        z.writestr("word/document.xml","<doc><p><t>Patient ID: EXAMPLE</t></p></doc>")
    text,_=ingest.document(doc.getvalue(),".docx")
    assert ingest.extract(text)[0]=={"patient_id":"EXAMPLE"}
    assert ingest.extract("Study ID: A\nStudy ID: B")==({},["study_id"])
    with pytest.raises(ValueError):
        with zipfile.ZipFile(doc,"a") as z:
            z.writestr("../bad","x")
        ingest.archive(doc.getvalue())


def test_scanned_pdf():
    page=Image.new("RGB",(1250,400),"white")
    ImageDraw.Draw(page).text((40,60),"STUDY REPORT TEST",font=ImageFont.load_default(size=76),fill="black")
    pdf=io.BytesIO()
    page.save(pdf,format="PDF")
    scores=[]
    text,method=ingest.document(pdf.getvalue(),".pdf",scores)
    assert scores and 0<=sum(scores)/len(scores)<=100
    assert "OCR" in method and "REPORT" in text.upper()


def test_matching_and_storage():
    data=encrypt(b"EXAMPLE")
    assert b"EXAMPLE" not in data and decrypt(data)==b"EXAMPLE"
    with connect() as c:
        org=c.execute("insert into organizations(name) values(%s) returning id",(str(uuid.uuid4()),)).fetchone()["id"]
        fields=dict(study_id="study",accession="accession",patient_id="patient",study_uid="1.2.3")
        study=sync.match(c,org,None,fields)
        for k in ("study_id","accession","study_uid"):
            assert sync.match(c,org,None,{k:fields[k],"patient_id":"patient"})==study
        assert sync.match(c,org,None,dict(fields,patient_id="someone-else")) is None
        assert sync.match(c,org,None,{"name":"patient"}) is None
        assert sync.match(c,org,None,{"study_id":"UNKNOWN"}) is None
        c.rollback()


def test_compare():
    differences=list(sync.compare(dict(classification="Glioma",study_date="20260101",modality="CT"),
                    dict(modality="MR",study_date="20260102"),dict(predicted_class="Pituitary")))
    assert {x[0] for x in differences}=={"patient_id","study_date","modality","classification"}


def test_auth_batch_duplicate(workspace):
    import requests
    api,url=workspace
    assert requests.get(url+"/overview").status_code==401
    key={"Idempotency-Key":str(uuid.uuid4())}
    files={"files":("reports.csv",table())}
    first=submit(workspace,"reports",files,headers=key)
    assert first["completed"]==1
    assert submit(workspace,"reports",files,headers=key)["id"]==first["id"]
    assert submit(workspace,"reports",files)["duplicates"]==1
    item=next(r for r in api.get(url+"/records").json() if r["fields"])
    assert item["fields"]["classification"]=="Glioma"
    assert api.get(url+"/items/"+item["id"]+"/source").content==table()
    other,_=client()
    assert other.get(url+"/items/"+item["id"]+"/source").status_code==404
    assert other.get(url+"/records").json()==[]
    other_flags=other.get(url+"/overview").json()["review_flagging"]
    assert other_flags["total_images"]==0
    assert other_flags["flagged"]==other_flags["unflagged"]==other_flags["unavailable"]==0
    assert other.post(url+"/jobs/"+first["id"]+"/cancel").status_code==404
    credentials=dict(login=str(uuid.uuid4()),password=str(uuid.uuid4()))
    assert api.post(url+"/users",json=dict(**credentials,role="viewer")).ok
    token=requests.post(url+"/login",json=credentials).json()["token"]
    assert requests.post(url+"/batches/export",headers={"Authorization":"Bearer "+token}).status_code==403


def test_zip_and_inference(workspace):
    api,url=workspace
    data=io.BytesIO()
    img=Image.linear_gradient("L").convert("RGB")
    img.save(data,"PNG")
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("example.png",data.getvalue())
        z.writestr("invalid.jpg",b"invalid")
    manifest="file,patient_id,study_id,modality,study_date\nexample.png,SYN-1,A1,MR,2026-01-02"
    job=submit(workspace,"mri",{"files":("images.zip",buf.getvalue()),"manifest":("meta.csv",manifest)})
    assert job["completed"]==1 and job["failed"]==1,job
    record=next(r for r in api.get(url+"/records").json() if r["result"])
    assert record["study_id"]=="A1"
    assert sum(record["result"]["probabilities"].values())==pytest.approx(1)
    assert len(record["model_version"])==64
    assert record["result"]["summary"]
    flag=record["result"]
    overview=api.get(url+"/overview").json()
    assert flag["review_flag_rule_version"]=="low-confidence-review-v1"
    assert flag["review_flag_threshold"]==overview["review_flagging"]["threshold"]
    assert flag["review_flag_probability"]==max(flag["probabilities"].values())
    assert flag["review_flag"] in ("flagged","unflagged","unavailable")
    if flag["review_flag"]!="unavailable":
        assert flag["review_flag"]==(
            "flagged" if flag["review_flag_probability"]<flag["review_flag_threshold"] else "unflagged"
        )
    review_tasks=api.get(url+"/reviews?cross=false").json()
    model_review=next(t for t in review_tasks if t["item"]==record["id"] and t["reason"]=="Review MRI output")
    assert model_review["status"]=="open"
    before_duplicate=overview["review_flagging"]
    duplicate=submit(workspace,"mri",{"files":("same-image.png",data.getvalue())})
    assert duplicate["duplicates"]==1
    after_duplicate=api.get(url+"/overview").json()["review_flagging"]
    for key in ("total_images","flagged","unflagged","total_valid","unavailable"):
        assert after_duplicate[key]==before_duplicate[key]
    for path in ("preview","overlay"):
        img=Image.open(io.BytesIO(api.get(url+"/items/"+record["id"]+"/"+path).content))
        assert img.size==(256,256)
    jobs_list=api.get(url+"/jobs/"+job["id"]).json()
    failure=next(i for i in jobs_list if i["state"]=="failed")
    assert len(failure["attempts"])==3
    tasks=api.get(url+"/reviews?cross=true").json()
    assert any(t["comparison"]=="study_date" for t in tasks)
    assert api.post(url+"/reviews/"+tasks[0]["id"],json=dict(comment="Synthetic review",status="resolved")).ok


def test_review_flag_persistence_aggregate_and_isolation(workspace):
    api,url=workspace
    image=Image.linear_gradient("L").convert("RGB")
    data=io.BytesIO()
    image.save(data,"PNG")
    content=data.getvalue()
    job=submit(workspace,"mri",{"files":("flag-check.png",content)})
    assert job["completed"]==1

    record=next(r for r in api.get(url+"/records").json() if r["result"])
    result=record["result"]
    summary=api.get(url+"/overview").json()["review_flagging"]
    assert result["review_flag_rule_version"]=="low-confidence-review-v1"
    assert result["review_flag_threshold"]==summary["threshold"]
    assert result["review_flag_probability"]==max(result["probabilities"].values())
    assert result["review_flag"]==(
        "flagged" if result["review_flag_probability"]<result["review_flag_threshold"] else "unflagged"
    )
    assert summary["total_images"]==summary["total_valid"]==1
    assert summary["flagged"]+summary["unflagged"]==1
    assert summary["unavailable"]==0

    review=next(
        task for task in api.get(url+"/reviews?cross=false").json()
        if task["item"]==record["id"] and task["reason"]=="Review MRI output"
    )
    assert review["status"]=="open"

    duplicate=submit(workspace,"mri",{"files":("same-image.png",content)})
    assert duplicate["duplicates"]==1
    after_duplicate=api.get(url+"/overview").json()["review_flagging"]
    assert after_duplicate==summary

    isolated,_=client()
    other_summary=isolated.get(url+"/overview").json()["review_flagging"]
    assert other_summary["total_images"]==0
    assert other_summary["flagged"]==other_summary["unflagged"]==other_summary["unavailable"]==0


def test_export(workspace):
    api,url=workspace
    job=submit(workspace,"export",None)
    item=api.get(url+"/jobs/"+job["id"]).json()[0]
    assert job["artifact"]
    assert api.get(url+"/items/"+item["id"]+"/export").json()


def test_recovery():
    with connect() as c:
        org=c.execute("insert into organizations(name) values(%s) returning id",(str(uuid.uuid4()),)).fetchone()["id"]
        job=c.execute("insert into batch_jobs(org,kind,request_key) values(%s,'reports','test') returning id",(org,)).fetchone()["id"]
        item=jobs.add(c,job,None,"fixture","reports",{})
        c.execute("update batch_items set state='running',lease=now()-interval '1 minute',tries=1 where id=%s",(item,))
        assert item in [r["id"] for r in recover(c)]
        c.execute("update batch_items set state='running',lease=now()-interval '1 minute',tries=3 where id=%s",(item,))
        recover(c)
        assert c.execute("select state from batch_items where id=%s",(item,)).fetchone()["state"]=="failed"
        c.rollback()

def test_dicom_slice():
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid
    meta=FileMetaDataset()
    meta.TransferSyntaxUID=ExplicitVRLittleEndian
    meta.MediaStorageSOPClassUID=MRImageStorage
    meta.MediaStorageSOPInstanceUID=generate_uid()
    ds=FileDataset(None,{},file_meta=meta,preamble=bytes(128))
    ds.PatientID="SYN"
    ds.Modality="MR"
    ds.StudyInstanceUID=generate_uid()
    ds.SeriesInstanceUID=generate_uid()
    ds.Rows=ds.Columns=16
    ds.BitsAllocated=ds.BitsStored=8
    ds.HighBit=7
    ds.SamplesPerPixel=1
    ds.PixelRepresentation=0
    ds.PhotometricInterpretation="MONOCHROME1"
    ds.PixelData=bytes(range(256))
    buf=io.BytesIO()
    ds.save_as(buf,enforce_file_format=True)
    image,fields=ingest.read_image(buf.getvalue(),".dcm")
    assert fields["study_uid"]==ds.StudyInstanceUID
    assert image.getpixel((0,0))==(255,255,255)
    ds.NumberOfFrames=2
    buf=io.BytesIO()
    ds.save_as(buf,enforce_file_format=True)
    with pytest.raises(ValueError):
        ingest.read_image(buf.getvalue(),".dcm")


def test_cancel_and_resume(workspace):
    api,url=workspace
    files={"files":("cancel.csv",table()+b"SYN-B,A2,C2,MR,2026-02-02,Glioma\n")}
    job=api.post(url+"/batches/reports",files=files).json()["id"]
    assert api.post(url+"/jobs/"+job+"/cancel").ok
    assert wait(api,url,job)["cancelled"]
    assert api.post(url+"/jobs/"+job+"/retry").ok
    assert wait(api,url,job)["completed"]==1


def test_missing_fields_have_separate_review_tasks():
    api,url=client()
    data=b"study_id,classification\nSHARED,Unmapped\n"
    assert submit((api,url),"reports",{"files":("gaps.csv",data)})["completed"]==1
    buf=io.BytesIO()
    Image.new("RGB",(128,128),"white").save(buf,format="PNG")
    job=submit((api,url),"mri",{"files":("sample.png",buf.getvalue()),"manifest":("meta.csv","file,study_id\nsample.png,SHARED")})
    assert job["completed"]==1
    tasks=api.get(url+"/reviews?cross=true").json()
    assert {x["comparison"] for x in tasks}=={"study_date","modality","patient_id","classification"}
    assert len({x["id"] for x in tasks})==4
    assert all(x["source_a"] and x["source_b"] and x["status"]=="open" for x in tasks)

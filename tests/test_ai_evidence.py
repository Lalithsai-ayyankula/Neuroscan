"""Offline contracts. No DB, broker, HTTP or application startup."""
import hashlib
import io
import json
from unittest.mock import Mock

import pytest
from PIL import Image
from backend.platform import ingest, sync, local
from backend.platform.review_flagging import configured_threshold
from backend.app import quality


def png(size=(180,150)):
    buf = io.BytesIO()
    Image.linear_gradient("L").resize(size).save(buf,"PNG")
    return buf.getvalue()


def test_mri_contract():
    import torch
    from torchvision import transforms
    from backend.platform import imaging
    from backend.app.model import CHECKPOINT, CLASSES, preprocess
    torch.set_num_threads(1)
    digest = hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest()
    assert digest == "3ac270d8ea055c9c4f69696def8bcdfdc78adf65c5600cf8c762b51c5fdb2d24"
    assert CLASSES == ["glioma","meningioma","notumor","pituitary"]
    image,_ = ingest.read_image(png(),".png")
    expected = transforms.Compose([transforms.Resize((224,224)),transforms.ToTensor(),
        transforms.Normalize([.485,.456,.406],[.229,.224,.225])])(image)
    assert torch.equal(expected,preprocess(image))
    result,_,_,version,_,overlay = imaging.infer(png(),".png")
    assert version == result["model_version"] == digest
    assert list(result["probabilities"]) == ["Glioma","Meningioma","No Tumor","Pituitary"]
    assert list(result["probabilities"].values()) == pytest.approx(torch.tensor(result["logits"]).softmax(0).tolist())
    assert result["probabilities"][result["predicted_class"]] == result["confidence"] == max(result["probabilities"].values())
    assert result["inference_ms"] > 0 and "uncalibrated" in result["probability_type"]
    assert result["review_flag_probability"] == max(result["probabilities"].values())
    assert result["review_flag_threshold"] == configured_threshold()
    assert result["review_flag_rule_version"] == "low-confidence-review-v1"
    assert result["review_flag"] == (
        "flagged"
        if result["review_flag_probability"] < result["review_flag_threshold"]
        else "unflagged"
    )
    assert Image.open(io.BytesIO(overlay)).size == image.size


def test_image_rejections():
    for data,ext in [(b"not image",".jpg"),(png()[:35],".png"),(png(),".bmp"),(png(),".jpg")]:
        with pytest.raises(ValueError):
            ingest.read_image(data,ext)


def test_spans():
    text = "Indication: headache\r\nRegion: brain\nFindings:\nNo hemorrhage. Possible mass 2.5 x 3 mm.\n\f\nImpression: Glioma"
    spans = ingest.references(text,"doc","PDF OCR pages 2")
    assert [s["section"] for s in spans] == ["indication","region","finding","finding","impression"]
    assert spans[2]["polarity"]=="negative" and spans[3]["certainty"]=="uncertain"
    assert text[slice(*spans[3]["measurements"][0])]=="2.5 x 3 mm"
    assert spans[-1]["page"]==2 and spans[-1]["extraction_method"]=="rules/ocr"
    assert text[spans[-1]["start"]:spans[-1]["end"]]=="Glioma"
    assert all(s["confidence"] is None and s["document_id"]=="doc" for s in spans)
    assert not ingest.references("Study: unavailable","doc","docx")
    assert ingest.extract("Findings: No hemorrhage")[0]=={}


def test_table_spans():
    _,record = next(ingest.rows(b'patient_id,impression,findings\nSYN,Glioma,"No edema.\nPossible cyst."\n',".csv"))
    text = "\n".join(f"{k}: {v}" for k,v in record.items())
    assert ingest.extract(text,record)[0]["classification"]=="Glioma"
    spans = ingest.references(text,"doc","row 2",record)
    assert text[spans[1]["start"]:spans[1]["end"]]=="Glioma"
    assert spans[-1]["page"] is None and spans[-1]["certainty"]=="uncertain"


def test_pdf(monkeypatch):
    # Actual PDFium text layer and image-only page, mocked Tesseract TSV.
    objects = ["<< /Type /Catalog /Pages 2 0 R >>","<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    stream = "BT /F1 12 Tf 10 200 Td (Findings: No edema) Tj ET"
    objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    pdf = "%PDF-1.4\n"
    entries = []
    for n,obj in enumerate(objects,1):
        entries.append(f"{len(pdf):010} 00000 n \n")
        pdf += f"{n} 0 obj\n{obj}\nendobj\n"
    start = len(pdf)
    pdf += "xref\n0 6\n0000000000 65535 f \n"+"".join(entries)+f"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{start}\n%%EOF"
    text,method = ingest.document(pdf.encode(),".pdf")
    assert text=="Findings: No edema" and method=="PDF text"
    buf = io.BytesIO()
    Image.new("RGB",(200,100),"white").save(buf,"PDF")
    proc = Mock(stdout=b"level\tblock_num\tpar_num\tline_num\ttext\tconf\n5\t1\t1\t1\tFindings:\t80\n5\t1\t1\t1\tPossible\t70\n")
    monkeypatch.setattr(ingest.subprocess,"run",Mock(return_value=proc))
    text,method = ingest.document(buf.getvalue(),".pdf")
    assert text=="Findings: Possible" and method=="PDF OCR pages 1"
    proc.stdout=b""
    with pytest.raises(ValueError,match="OCR"):
        ingest.document(buf.getvalue(),".pdf")


@pytest.mark.parametrize("text,outcome",[("Glioma","agreement"),("Pituitary","potential_discrepancy"),
    ("Possible glioma","insufficient_evidence"),("No edema","explicit_negative"),
    ("Hydrocephalus","report_only"),("","model_only")])
def test_comparison(text,outcome):
    shared = dict(patient_id="SYN",study_uid="U",modality="MR",study_date="20260101")
    body = "Classification: "+text
    report = dict(shared, classification=text,_body=body,_report_id="doc")
    result = {"predicted_class":"Glioma"}
    assert sync.category_outcome(report,shared,result,ingest.references(body,"doc","docx"))[0]==outcome
    assert sync.category_outcome(report,dict(shared,study_uid="B"),result)[0]=="unable_to_compare"
    assert sync.category_outcome(report,dict(shared,patient_id=None),result)[0]=="insufficient_evidence"


def test_ambiguous():
    conn=Mock()
    conn.execute.return_value.fetchall.return_value=[dict(study_id="X"),dict(study_id="X")]
    assert sync.match(conn,"org","item",dict(study_id="X")) is None
    assert "Ambiguous" in conn.execute.call_args.args[1][2]


def test_conflicting_context_and_sources():
    shared = dict(patient_id="SYN",study_id="A",modality="MRI",study_date="2026-01-01")
    report = dict(shared,classification="Glioma")
    result = {"predicted_class":"Glioma"}
    for text in ["Findings: No tumor.", "Impression: Possible glioma", "Findings: Pituitary"]:
        refs = ingest.references(text,"doc","docx")
        assert sync.category_outcome(report,shared,result,refs)[0]=="insufficient_evidence"
    assert sync.category_outcome(report,shared,result,None)[0]=="insufficient_evidence"
    assert sync.category_outcome(report,dict(shared,study_id="unknown"),result)[0]=="unable_to_compare"


def test_review_linkage(monkeypatch):
    monkeypatch.setattr(sync,"decrypt",lambda body:body)
    c = Mock()
    shared = dict(patient_id="SYN",study_id="A",modality="MRI",study_date="2026-01-01")
    row = dict(report=dict(shared,classification="Glioma"),image=shared,
               result=dict(predicted_class="Pituitary"),prediction_id="prediction",report_id="doc",
               aid="a",bid="b",body=b"Classification: Glioma",spans=ingest.references("Classification: Glioma","doc","docx"))
    c.execute.return_value.fetchall.return_value=[row]
    c.execute.return_value.fetchone.return_value={"id":"comparison"}
    sync.synchronize(c,"org","study","a")
    evidence=c.execute.call_args_list[1].args[1][3].obj
    assert evidence["outcome"]=="potential_discrepancy" and evidence["span_indices"]==[0]
    assert evidence["prediction_id"]=="prediction" and evidence["report_id"]=="doc"
    assert c.execute.call_args.args[1][-1]=="comparison"
    c.reset_mock()
    row["result"]["predicted_class"]="Glioma"
    sync.synchronize(c,"org","study","a")
    assert "agreements" in c.execute.call_args.args[0] and c.execute.call_count==2


def test_measurements():
    from engineering.ai.evaluate import measures
    empty=measures()
    assert empty["judge"]["human_mae"] is None and empty["sync"]["accuracy"] is None
    assert empty["report"]["precision"] is None
    fields=[dict(present=True,expected=True,correct=v,attributed=True) for v in (True,False)]
    m=measures(fields=fields, comparisons=[("agreement","model_only")], independent_scores=[(2,4)])
    assert m["report"]["precision"]==m["report"]["recall"]==.5
    assert m["sync"]["accuracy"]==0 and m["judge"]["human_mae"]==2


def test_report_stage_and_query(monkeypatch):
    # Windows lacks resource. Import only the stage functions, without a broker.
    import sys
    import runpy
    from pathlib import Path
    from unittest.mock import patch
    from backend.platform import queries
    with patch.dict(sys.modules, {"resource":Mock(),"celery":Mock()}):
        jobs = runpy.run_path(str(Path(ingest.__file__).with_name("jobs.py")),
                              run_name="backend.platform._offline_jobs")
    stage = jobs["report"]
    monkeypatch.setitem(stage.__globals__,"register",Mock(return_value=True))
    monkeypatch.setitem(stage.__globals__,"encrypt",lambda _:b"encrypted")
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","0")
    conn=Mock()
    conn.execute.return_value.fetchone.return_value={"id":"report"}
    conn.execute.return_value.fetchall.return_value=[]
    row=dict(id="item",org="org",metadata={"row":2})
    assert stage(conn,row,b'{"findings":"Possible cyst."}')=="sync"
    rid,fields,missing,confidence,status=conn.execute.call_args_list[1].args[1]
    assert rid=="report" and "classification" in missing.obj
    assert confidence is None and status=="review" and fields.obj["extraction_method"]=="rules"
    assert fields.obj["source_spans"][0]["certainty"]=="uncertain"
    assert "Possible cyst" not in json.dumps(fields.obj)
    queries.records(conn,"org")
    sql,params=conn.execute.call_args.args
    assert "m.id prediction_id" in sql and "r.id report_id" in sql and params[0]=="org"


def test_ollama_extraction(monkeypatch):
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","0")
    assert local.ask(local.Extraction,"extract","example") is None
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","1")
    monkeypatch.setenv("OLLAMA_MODEL","fixture")
    response=Mock()
    response.json.return_value={"done":True,"message":{"content":'{"category":"unsupported"}'}}
    monkeypatch.setattr(local.requests,"post",Mock(return_value=response))
    with pytest.raises(ValueError):
        local.ask(local.Extraction,"extract","example")


def test_judge_trace(monkeypatch):
    monkeypatch.setenv("LLM_JUDGE_PROVIDER","ollama")
    monkeypatch.setenv("OLLAMA_JUDGE_MODEL","fixture")
    monkeypatch.setenv("OLLAMA_JUDGE_TIMEOUT_SECONDS","12")
    monkeypatch.setattr(quality,"_digest",lambda *_: None)
    bad = Mock()
    bad.json.return_value={"done":True,"message":{"content":"invalid"}}
    post=Mock(return_value=bad)
    monkeypatch.setattr(quality.requests,"post",post)
    e=dict(id="output",summary="Example",predicted_class="Glioma",
           probabilities={"Glioma":1.,"Meningioma":0.,"Pituitary":0.,"No Tumor":0.},
           confidence=1.,warnings={})
    before=json.dumps(e)
    r=quality.evaluate(e)
    assert r.judge_status=="invalid_response" and r.final_assessment is None
    assert r.evaluation_id and r.judge_provider=="ollama" and r.output_sha256==hashlib.sha256(b"Example").hexdigest()
    assert json.dumps(e)==before and post.call_args.kwargs["timeout"]==(5,12.)
    assert quality.evaluate(dict(e,probabilities={})).judge_status=="unavailable"

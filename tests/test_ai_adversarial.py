"""Phase 2A. Synthetic inputs except the read-only checkpoint and saved-label recount.
Phase 2B requires all previously failing safety properties without exemptions.
"""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from PIL import Image
from backend.app import quality
from backend.platform import ingest, sync, imaging
from engineering.ai import evaluate


def refs(text, method="docx"):
    return ingest.references(text, "synthetic", method)


@pytest.mark.parametrize("phrase", ["No evidence of hemorrhage.", "No significant abnormality.",
                                    "No evidence of mass effect."])
def test_negative(phrase):
    item, = refs("Findings: "+phrase)
    assert item["polarity"] == "negative" and item["confidence"] is None


@pytest.mark.parametrize("phrase", ["Hemorrhage is not excluded.", "Cannot rule out hemorrhage.",
    "Possible lesion.", "Probable lesion.", "Findings may represent an artifact.",
    "Suspicious for abnormality.", "Cannot exclude a lesion.", "Suspicious of lesion.",
    "Concerning for a lesion.", "Could represent an artifact."])
def test_hedge(phrase):
    s, = refs("Findings: "+phrase)
    assert s["certainty"] == "uncertain" and s["polarity"] != "positive"


@pytest.mark.parametrize("value",["2.5 x 3 mm","2.5 × 3 cm","10 mm","1.2 cm"])
def test_units(value):
    text="Findings: été — "+value+"."
    s, = refs(text)
    assert [text[a:b] for a,b in s["measurements"]]==[value]


@pytest.mark.parametrize("value",["3 x mm","2.5 x","1..2 cm","-10 mm","−10 mm","1.2.3 cm","2 x -3 mm"])
def test_invalid_size(value):
    assert not refs("Findings: "+value)[0]["measurements"]


def test_pages():
    phrase="Café 🧠 — 2.5 × 3 cm."
    text=("Findings: "+phrase+"\r\n").rstrip()+"\n\f\nFindings: "+phrase
    one,two=refs(text,"PDF OCR pages 2")
    assert [one["page"],two["page"]]==[1,2]
    assert one["end"]<two["start"]
    assert [s["extraction_method"] for s in (one,two)]==["rules","rules/ocr"]
    assert all(text[s["start"]:s["end"]]==phrase and s["confidence"] is None for s in (one,two))
    assert refs(text)[0]["page"] is None
    assert refs("Findings:  \n")==[]


def test_contradictions():
    text="Findings: No mass identified. A possible mass is present.\nImpression: Glioma. No glioma."
    spans=refs(text)
    assert [text[s["start"]:s["end"]] for s in spans]==[
        "No mass identified.","A possible mass is present.","Glioma.","No glioma."]
    assert spans[0]["polarity"]==spans[-1]["polarity"]=="negative"
    assert spans[1]["certainty"]=="uncertain"
    assert spans[2]["category"]=="Glioma"
    assert ingest.extract("Classification: Glioma\nImpression: Meningioma")==({},["classification"])


BASE=dict(study_uid="S",patient_id="P",modality="MRI",study_date="20260101")
PRED=dict(predicted_class="Glioma",probabilities={"Glioma":.7,"No Tumor":.1,"Pituitary":.1,"Meningioma":.1})


def outcome(text="Classification: Glioma", image=None, result=PRED, spans="auto"):
    fields,_=ingest.extract(text)
    return sync.category_outcome({**BASE,**fields,"_report_id":"synthetic","_body":text},BASE if image is None else image,result,
                                 refs(text) if spans=="auto" else spans)[0]


@pytest.mark.parametrize("change",[{"study_uid":"other"},{"patient_id":"other"},{"patient_id":None},
                                   {"study_date":"2026-01-02"},{"modality":"CT"},{"study_uid":None}])
def test_association(change):
    assert outcome(image={**BASE,**change}) in {"insufficient_evidence","unable_to_compare"}


def test_scope():
    assert outcome()=="agreement"
    assert outcome("Classification: Pituitary")=="potential_discrepancy"
    assert outcome("Findings: No hemorrhage.")=="explicit_negative"
    assert outcome("Findings: Probable mass.")=="insufficient_evidence"
    assert outcome("Findings: Hydrocephalus.")=="report_only"
    assert outcome("Classification: Hydrocephalus")=="report_only"
    assert outcome("Study ID: S")=="model_only"
    assert outcome(result={})=="unable_to_compare"
    assert outcome(spans=None)=="insufficient_evidence"
    assert outcome(spans=refs("Classification: Glioma","PDF OCR pages 1"))=="insufficient_evidence"


@pytest.mark.parametrize("spans",[[],refs("Region: brain"),
    [dict(refs("Classification: Glioma")[0],start=999,end=1000,document_id="other")]])
def test_require_attribution(spans):
    assert outcome(spans=spans) not in {"agreement","potential_discrepancy"}


def test_both_missing():
    assert outcome("Study ID: S",result={}) in {"unable_to_compare","insufficient_evidence"}


def test_conflicting_sections():
    assert outcome("Classification: Glioma\nImpression:\nNo glioma.") != "agreement"


def test_competing_reports(monkeypatch):
    monkeypatch.setattr(sync,"decrypt",lambda body:body)
    db=Mock()
    db.execute.return_value.fetchone.return_value={"id":"comparison"}
    db.execute.return_value.fetchall.return_value=[
        dict(aid=str(n),bid="image",prediction_id="pred",report_id=str(n),result=PRED,image=BASE,
             report=dict(BASE,classification=label),body=("Classification: "+label).encode(),
             spans=ingest.references("Classification: "+label,str(n),"docx"))
        for n,label in enumerate(["Glioma","Pituitary"])]
    sync.synchronize(db,"org","study","image")
    assert not any("'{agreements}'" in call.args[0] for call in db.execute.call_args_list)
    pairs=[c.args[1][3].obj for c in db.execute.call_args_list if "insert into cross_validations" in c.args[0]]
    assert {p["pair_outcome"] for p in pairs}=={"agreement","potential_discrepancy"}
    assert all(p["study_status"]=="adjudication_required" for p in pairs)


@pytest.mark.parametrize("change",[{"document_id":"other"},{"start":False},{"start":-1},{"end":998},
    {"text_span":"Pituitary"},{"text_sha256":"invalid"},{"polarity":"negative"},{"certainty":"uncertain"}])
def test_span_binding(change):
    s,=refs("Classification: Glioma")
    assert outcome(spans=[dict(s,**change)])=="insufficient_evidence"


def test_conclusion():
    assert outcome("Classification: Glioma\nConclusion: No glioma.")=="insufficient_evidence"
    assert outcome("Classification: No Tumor",result={"predicted_class":"No Tumor"})=="agreement"


def sample(width=256):
    out=io.BytesIO()
    Image.new("RGB",(width,128 if width==256 else 16)).save(out,"PNG")
    return out.getvalue()


def test_image_contract():
    assert ingest.read_image(sample(32),".PNG")[0].size==(32,16)
    for blob,ext in [(sample(),".jpg"),(sample()[:20],".png"),(sample(),".gif")]:
        with pytest.raises(ValueError):
            ingest.read_image(blob,ext)


def test_thumbnail_nonzero_information():
    with pytest.raises(ValueError,match="aspect ratio"):
        ingest.read_image(sample(32768),".png")
    with pytest.raises(ValueError,match="dimensions"):
        imaging.infer(sample(32),".png")


def test_pixel_limit(monkeypatch):
    fake=Mock(format="PNG",is_animated=False,size=(4001,4000),width=4001,height=4000)
    monkeypatch.setattr(Image,"open",lambda *_:fake)
    with pytest.raises(ValueError,match="dimensions"):
        ingest.read_image(sample(),".png")
    fake.load.assert_not_called()


@pytest.mark.parametrize("bad",[float("nan"),float("inf"),float("-inf")])
def test_nonfinite(monkeypatch,bad):
    import torch
    cam=Mock()
    monkeypatch.setattr(imaging,"load",lambda:(lambda _: torch.tensor([[bad,1.,2.,3.]]),"cpu",cam,"id"))
    with pytest.raises(ValueError,match="classifier"):
        imaging.infer(sample(),".png")
    cam.generate.assert_not_called()


def test_timing_and_overlay_failure(monkeypatch):
    import torch
    cam=Mock()
    cam.generate.side_effect=lambda t,i,img:img
    monkeypatch.setattr(imaging,"load",lambda:(lambda _:torch.tensor([[1.,2.,3.,4.]]),"cpu",cam,"id"))
    clock=iter([1.,1.25,2.,2.1])
    monkeypatch.setattr(imaging,"perf_counter",lambda:next(clock))
    result=imaging.infer(sample(),".png")[0]
    assert result["inference_ms"]==250 and result["confidence"]==result["probabilities"]["Pituitary"]
    assert "uncalibrated" in result["probability_type"]
    before=deepcopy(result)
    cam.generate.side_effect=RuntimeError("synthetic overlay failure")
    with pytest.raises(RuntimeError,match="overlay"):
        imaging.infer(sample(),".png")
    assert result==before


def test_checkpoint_mapping():
    import torch
    from backend.app.model import CHECKPOINT,CLASSES
    assert torch.load(CHECKPOINT,map_location="cpu",weights_only=True)["classes"]==CLASSES==list(evaluate.LABELS)


@pytest.fixture
def judge(monkeypatch):
    monkeypatch.setenv("LLM_JUDGE_PROVIDER","ollama")
    monkeypatch.setenv("OLLAMA_JUDGE_MODEL","synthetic")
    monkeypatch.setenv("OLLAMA_JUDGE_TIMEOUT_SECONDS","7")
    monkeypatch.setattr(quality,"_digest",lambda *_:"synthetic-digest")
    item=dict(score=5,status="supported",reason="Synthetic",evidence="probabilities",issues=[])
    summary=dict(criteria={k:dict(item) for k in quality.Criteria.model_fields},
                 hallucinations=[],unsupported_claims=[],contradictions=[],recommendations=[])
    flags=dict(recommendation=dict(item,evidence="scope"),limitations=dict(item,evidence="scope"),
               missing_warnings=[],contradictions=[],recommendations=[])
    def answer(*args,**kwargs):
        result=Mock()
        shape=kwargs["json"]["format"]["properties"]
        result.json.return_value=dict(done=True,message=dict(content=json.dumps(summary if "criteria" in shape else flags)))
        return result
    post=Mock(side_effect=answer)
    monkeypatch.setattr(quality.requests,"post",post)
    evidence=dict(PRED,id="fixture",summary="Glioma 70%.",confidence=.7,scope="Research",
                  warnings=dict(recommendation="Review",limitations="Not diagnostic"))
    return evidence,post,summary


def test_trace(judge):
    evidence,post,_=judge
    original=deepcopy(evidence)
    first=quality.evaluate(evidence)
    second=quality.evaluate(evidence)
    assert first.evaluation_id!=second.evaluation_id and first.output_sha256==second.output_sha256
    assert first.output_sha256==hashlib.sha256(evidence["summary"].encode()).hexdigest()
    assert first.output_sha256!=quality.evaluate(dict(evidence,summary=evidence["summary"]+" ")).output_sha256
    assert first.rubric_version=="qa-6" and first.judge_provider=="ollama" and first.judge_model=="synthetic"
    assert first.evidence_values["scope"]==evidence["scope"] and evidence==original
    assert all(c.kwargs["timeout"]==(5,7) for c in post.call_args_list)


@pytest.mark.parametrize("failure,status",[(requests.Timeout(),"timeout"),(requests.ConnectionError(),"unavailable")])
def test_errors(judge,failure,status):
    evidence,post,_=judge
    post.side_effect=failure
    result=quality.evaluate(evidence)
    assert result.judge_status==status and result.final_assessment is None


def test_bad_reference(judge):
    evidence,_,summary=judge
    summary["criteria"]["clarity"]["evidence"]="unknown"
    assert quality.evaluate(evidence).judge_status=="invalid_response"


@pytest.mark.parametrize("claim",["The MRI confirms a 4 cm left frontal mass.", "Right temporal abnormality.",
    "Lesion measures 8 mm.", "No hemorrhage.", "Definite diagnosis.", "Predicted category: Pituitary",
    "Glioma 95%.","Model confidence: 95%"])
def test_claim(judge,claim):
    evidence,_,_=judge
    evidence["warnings"]["recommendation"]="Professional review required."
    evidence["summary"]+=" "+claim
    result=quality.evaluate(evidence)
    assert result.final_assessment.verdict=="review" and result.summary_evaluation.verdict!="pass"
    assert result.provider_verdict=="pass" and result.independent_checks


def test_wrong_model(judge):
    evidence,post,_=judge
    original=post.side_effect
    def other(*args,**kwargs):
        response=original(*args,**kwargs)
        response.json.return_value["model"]="unexpected-model"
        return response
    post.side_effect=other
    result=quality.evaluate(evidence)
    assert result.judge_status=="invalid_response" and result.model_identity=="mismatch"
    assert result.observed_models==["unexpected-model"] and result.judge_model=="synthetic"


def test_bad_vector(judge):
    evidence,_,_=judge
    evidence["probabilities"]={"Glioma":-2.,"Pituitary":3.}
    assert quality.evaluate(evidence).judge_status!="completed"


@pytest.mark.parametrize("bad",[float("nan"),float("inf"),-1,1.2,False,"0.7",0.65])
def test_reject_before_provider(judge,bad):
    e,post,_=judge
    e["probabilities"]={**e["probabilities"],"Glioma":bad}
    r=quality.evaluate(e)
    assert r.judge_status=="unavailable" and r.summary_evaluation is None
    post.assert_not_called()


@pytest.mark.parametrize("change",[{"predicted_class":"Pituitary"},{"confidence":.5},{"probabilities":{}},
                                  {"probabilities":{"Glioma":1.0}},{"confidence":True}])
def test_prediction_consistency(judge,change):
    e,post,_=judge
    assert quality.evaluate(dict(e,**change)).judge_status=="unavailable"
    post.assert_not_called()


def test_alias_and_evidence_binding(judge):
    e,post,_=judge
    e["warnings"]["recommendation"]="Professional review required."
    first=quality.evaluate(e)
    assert first.model_identity=="unverified" and first.observed_models==[None,None]
    assert first.final_assessment.verdict=="pass"
    original=post.side_effect
    def alias(*args,**kwargs):
        response=original(*args,**kwargs)
        response.json.return_value["model"]="synthetic:latest"
        return response
    post.side_effect=alias
    second=quality.evaluate(dict(e,report_references=["doc-2"]))
    assert second.model_identity=="matched" and second.observed_models==["synthetic:latest"]*2
    assert second.output_sha256==first.output_sha256 and first.evidence_sha256!=second.evidence_sha256
    assert quality.evaluate(dict(reversed(list(e.items())))).evidence_sha256==first.evidence_sha256


def test_warning_review(judge):
    e,_,_=judge
    e["warnings"]["recommendation"]="Confirmed 2 cm lesion."
    result=quality.evaluate(e)
    assert result.final_assessment.verdict=="review"
    assert result.flags_evaluation.verdict=="review" and result.summary_evaluation.verdict=="pass"


def test_negative_hedge_context():
    assert refs("Findings: Not suspicious for hemorrhage.")[0]["polarity"]=="negative"
    assert refs("Findings: Cannot rule out hemorrhage.")[0]["certainty"]=="uncertain"


def test_id_normalization():
    with pytest.raises(ValueError,match="duplicate case ID"):
        evaluate.historical(label_input(" A ,glioma,glioma\nA,glioma,glioma\n"))
    assert evaluate.historical(label_input("a,glioma,glioma\nA,glioma,glioma\n"))["n"]==2


@pytest.mark.parametrize("vector",["[1,0,0]","[true,0,0,0]","[NaN,0,0,0]","[0,1,0,0]","[0,0,0,0]"])
def test_invalid_csv_vectors(vector):
    with pytest.raises(ValueError,match="Invalid probability vector"):
        evaluate.historical(csv_input(f'1,glioma,glioma,"{vector}"\n'))


def test_optional_csv_vector():
    assert evaluate.historical(csv_input('1,glioma,glioma,"[0.7,0.1,0.1,0.1]"\n'))["accuracy"]==1


def test_display_semantics():
    ui=(Path(__file__).resolve().parents[1]/"frontend/src/Clinical.tsx").read_text(encoding="utf8")
    assert "{pct(scan.confidence)} uncalibrated softmax probability" in ui
    assert "Model prediction" in ui and "LLM judge score" in ui and "human review decision" in ui


def csv_input(body):
    path=Mock()
    path.open.side_effect=lambda **_:io.StringIO("case_id,true_class,predicted_class,probabilities\n"+body)
    return path


def label_input(body):
    path=Mock()
    path.open.side_effect=lambda **_:io.StringIO("case_id,true_class,predicted_class\n"+body)
    return path


@pytest.mark.parametrize("body",["","1,,glioma,\n","1,unknown,glioma,\n","1,glioma,,\n",
                                 "1,glioma,glioma,\n1,glioma,glioma,\n"])
def test_invalid_rows(body):
    with pytest.raises(ValueError):
        evaluate.historical(label_input(body.replace(",\n","\n")))


def test_invalid_csv_vector():
    try:
        evaluate.historical(csv_input('1,glioma,glioma,"[-1,2,0,0]"\n'))
    except ValueError:
        return
    assert False, "Vector not validated"


def test_blank_id():
    try:
        evaluate.historical(label_input("   ,glioma,glioma\n"))
    except ValueError:
        return
    assert False, "Blank case ID accepted"


def test_truncated_output(judge):
    evidence,post,_=judge
    post.side_effect=None
    post.return_value.json.return_value={"done":True,"done_reason":"length","message":{"content":"{"}}
    assert quality.evaluate(evidence).judge_status=="invalid_response"
    assert post.call_count==2


def test_ocr_is_not_extraction_confidence(monkeypatch):
    import runpy
    import sys
    from unittest.mock import patch
    with patch.dict(sys.modules,{"resource":Mock(),"celery":Mock()}):
        stage=runpy.run_path(str(Path(ingest.__file__).with_name("jobs.py")),
                             run_name="backend.platform._offline")["report"]
    def document(data,ext,scores):
        scores.extend([80,90])
        return "Findings: Possible lesion.","PDF OCR pages 1"
    monkeypatch.setattr(ingest,"document",document)
    monkeypatch.setitem(stage.__globals__,"register",Mock(return_value=True))
    monkeypatch.setitem(stage.__globals__,"encrypt",lambda _:b"synthetic")
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","0")
    db=Mock()
    db.execute.return_value.fetchone.return_value={"id":"doc"}
    stage(db,dict(id="item",org="synthetic",metadata={"ext":".pdf"}),b"synthetic")
    _,fields,_,confidence,status=db.execute.call_args_list[1].args[1]
    assert fields.obj["ocr_word_confidence"]==85 and confidence is None and status=="review"
    assert fields.obj["source_spans"][0]["confidence"] is None


def test_independent_recount():
    import csv
    import numpy as np
    from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
    path=Path(__file__).resolve().parents[1]/"reports/test_predictions.csv"
    with path.open(encoding="utf-8-sig") as stream:
        rows=list(csv.DictReader(stream))
    truth,pred=zip(*[(r["true_class"],r["predicted_class"]) for r in rows])
    result=evaluate.historical(path)
    assert len(rows)==829 and result["accuracy"]==accuracy_score(truth,pred)
    assert np.array_equal(result["confusion"],confusion_matrix(truth,pred,labels=evaluate.LABELS))
    for avg in (None,"macro"):
        metrics=precision_recall_fscore_support(truth,pred,labels=evaluate.LABELS,average=avg)
        for key,values in zip(("precision","recall","f1"),metrics):
            actual=result["macro"][key] if avg else [result["per_class"][k][key] for k in evaluate.LABELS]
            assert np.allclose(values,actual)
    print(result)

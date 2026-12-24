"""Isolated synthetic evidence and mocked provider/database tests."""
from datetime import datetime,timezone
import json
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet

from backend.platform import conversations as api, intelligence as ai, ingest
from backend.platform.knowledge import LIBRARY, retrieve

ORG,USER,A,B=uuid4(),uuid4(),uuid4(),uuid4()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("STORAGE_KEY",Fernet.generate_key().decode().rstrip("="))
    monkeypatch.setattr(ai,"local_session",Mock(side_effect=AssertionError("no network")))
    monkeypatch.setattr(api,"connect",Mock(side_effect=AssertionError("no database")))


@pytest.fixture
def provider(monkeypatch):
    session=MagicMock()
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","1")
    monkeypatch.setenv("OLLAMA_MODEL","synthetic")
    monkeypatch.setattr(ai,"local_session",lambda:session)
    def reply(url,**kwargs):
        response=Mock(status_code=200)
        if url.endswith("/show"):
            response.json.return_value={"model_info":{"fixture":True}}
        else:
            payload=json.loads(kwargs["json"]["messages"][1]["content"])
            selections=[k+":"+s["relation"] for k,s in payload["sources"].items()]
            plan=dict(context=payload["context"],selections=selections[:8],focus="compare",guide=payload["guides"][0])
            response.json.return_value=dict(done=True,model="synthetic",message=dict(content=json.dumps(plan)))
        return response
    session.__enter__.return_value.post.side_effect=reply
    return session.__enter__.return_value.post


def report(study=A):
    text="Findings: No edema. Possible dural tail.\nImpression: Meningioma."
    doc=uuid4()
    return dict(study=study,org=ORG,id=uuid4(),rid=doc,method="PDF text",body=api.encrypt(text.encode()),
                fields=dict(source_spans=ingest.references(text,doc,"PDF text")),missing=[],prediction=None)


def bundle(row):
    c=Mock()
    c.execute.return_value.fetchall.side_effect=[[row],[]]
    return ai.evidence(c,ORG,A)


def test_boundaries():
    c=Mock()
    assert ai.evidence(c,ORG,None)==[]
    c.execute.assert_not_called()
    with pytest.raises(ValueError,match="Context"):
        bundle(report(B))
    with pytest.raises(ValueError,match="Context"):
        bundle(dict(report(),org=uuid4()))
    with pytest.raises(ValueError,match="Context"):
        ai.answer("Explain",B,bundle(report()),[])
    with pytest.raises(ValueError,match="Context"):
        ai.answer("Explain",None,bundle(report()),[])


@pytest.mark.parametrize("classification,impression,conflict,polarity,certainty",[
    ("Meningioma","Possible Meningioma",False,"unspecified","uncertain"),
    ("Meningioma","No evidence of meningioma",True,"negative","explicit"),
    ("Glioma","Possible meningioma",True,"unspecified","uncertain"),
])
def test_clinical_sections(classification,impression,conflict,polarity,certainty):
    from backend.platform import sync
    text=f"Classification: {classification}\nImpression: {impression}"
    fields,issues=ingest.extract(text)
    assert bool(issues)==conflict
    if not conflict:
        assert fields["classification"]==classification
    spans=ingest.references(text,"report","PDF text")
    assert spans[-1]["section"]=="impression"
    assert (spans[-1]["polarity"],spans[-1]["certainty"])==(polarity,certainty)
    base=dict(study_id="A",patient_id="P",study_date="2026-01-05",modality="MRI")
    result=sync.category_outcome(dict(base,**fields,conflicts=issues),base,dict(predicted_class=classification),spans)
    assert result[0] in {"insufficient_evidence","unable_to_compare"}


@pytest.mark.parametrize("input_text",["Confirm 5 cm tumor","What subtype?","Located in left frontal lobe?"])
def test_unsupported_details(input_text):
    assert ai.answer(input_text,A,bundle(report()),[]).status=="insufficient"


@pytest.mark.parametrize("recover",[True,False])
def test_bounded_retry(provider,recover):
    original=provider.side_effect
    calls=[]
    def broken(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            calls.append(url)
            if not recover or len(calls)==1:
                res.json.return_value["done_reason"]="length"
        return res
    provider.side_effect=broken
    r=ai.answer("What is glioma?",None,[],[])
    assert len(calls)==2
    assert r.status==("grounded" if recover else "invalid")


def test_reference_contract(provider):
    r=ai.answer("What is glioma?",None,[],[])
    assert r.medical_references==["K3","K4"] and not r.patient_evidence
    assert r.sources[1].title.endswith("current management and future directions")
    assert r.sources[1].url.endswith("/PMC12908567/")
    payload=json.loads(provider.call_args.kwargs["json"]["messages"][1]["content"])
    assert payload["sources"]["S2"]["title"]=="Glioblastoma in adults: SNO and EANO consensus review"
    assert r.review_required and r.selected_ids==r.medical_references
    schema=provider.call_args.kwargs["json"]["format"]["properties"]
    assert schema["selections"]["minItems"]==1
    assert all("[S1]" in phrase for phrase in schema["guide"]["enum"])
    with pytest.raises(ValueError):
        ai.Plan(context="general",focus="explain",guide="Review [S1].",selections=[])


def test_unknown_citation_in_source_text(provider):
    sources=bundle(report())
    sources[0].text+=" [777]"
    r=ai.answer("Explain the report",A,sources,[])
    assert r.status=="grounded" and "[777]" not in r.content and "〔777〕" in r.content
    assert "[777]" in r.patient_claims[sources[0].id]


def test_unrelated_is_not_success(provider):
    original=provider.side_effect
    def abstain(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            msg=res.json.return_value["message"]
            msg["content"]=json.dumps(dict(json.loads(msg["content"]),focus="unrelated"))
        return res
    provider.side_effect=abstain
    r=ai.answer("What is glioma?",None,[],[])
    assert r.status=="insufficient" and not r.sources


def test_provenance(provider):
    r=report()
    src=bundle(r)
    result=ai.answer("Explain this report",A,src,[])
    assert result.status=="grounded" and "Negative" not in result.content.split("—")[0]
    assert "Explicit negative wording" in result.content and "Uncertain wording" in result.content
    for s in src:
        assert s.page==1 and s.text==api.decrypt(r["body"]).decode()[s.start:s.end]
    r["fields"]["source_spans"][0]["end"]+=1
    assert ai.answer("Explain this report",A,bundle(r),[]).status=="insufficient"


def test_conflict_retained_when_model_omits_it(provider):
    src=bundle(report())
    row=report()
    text="Findings: Edema is present."
    row["body"]=api.encrypt(text.encode())
    row["fields"]["source_spans"]=ingest.references(text,row["rid"],row["method"])
    original=provider.side_effect
    def omit(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            msg=res.json.return_value["message"]
            plan=json.loads(msg["content"])
            plan["selections"]=plan["selections"][:1]
            msg["content"]=json.dumps(plan)
        return res
    provider.side_effect=omit
    answer=ai.answer("Check this report",A,src+bundle(row),[])
    assert "No edema" in answer.content and "Edema is present" in answer.content
    assert "Other study evidence" in answer.content


def test_evidence_request_recovers_missing_s1(provider):
    src=bundle(report())
    flag=uuid4()
    src.append(ai.Source(id="F"+str(flag),kind="flag",study=str(A),title="NeuroSync",
                         text="insufficient_evidence: contradictory findings require review",
                         related=[src[0].id]))
    original=provider.side_effect
    def omit_lead(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            plan=json.loads(res.json.return_value["message"]["content"])
            plan["selections"]=plan["selections"][1:]
            plan["focus"]="explain"
            res.json.return_value["message"]["content"]=json.dumps(plan)
        return res
    provider.side_effect=omit_lead
    result=ai.answer("What evidence supports this explanation?",A,src,[],flag)
    assert result.status=="grounded"
    assert "inserted required S1 lead evidence" in result.recovery_reason
    assert result.recovery_outcome=="grounded"
    assert result.sources[0].id=="F"+str(flag)


def test_uncertainty_focus_recovers_to_explanation(provider):
    src=bundle(report())
    original=provider.side_effect
    def uncertain(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            plan=json.loads(res.json.return_value["message"]["content"])
            plan["focus"]="unrelated"
            res.json.return_value["message"]["content"]=json.dumps(plan)
        return res
    provider.side_effect=uncertain
    result=ai.answer("Which report language is uncertain?",A,src,[])
    assert result.status=="grounded"
    assert "replaced inappropriate unrelated focus with explain" in result.recovery_reason
    assert result.recovery_outcome=="grounded"
    assert result.uncertainty


def test_flag_focus_recovers_to_comparison(provider):
    src=bundle(report())
    flag=uuid4()
    src.append(ai.Source(id="F"+str(flag),kind="flag",study=str(A),title="NeuroSync",
                         text="insufficient_evidence: contradictory report and model findings",
                         related=[src[0].id]))
    original=provider.side_effect
    def abstain(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            plan=json.loads(res.json.return_value["message"]["content"])
            plan["focus"]="unrelated"
            res.json.return_value["message"]["content"]=json.dumps(plan)
        return res
    provider.side_effect=abstain
    result=ai.answer("Why was this finding flagged?",A,src,[],flag)
    assert result.status=="grounded"
    assert "replaced inappropriate unrelated focus with compare" in result.recovery_reason
    assert result.recovery_outcome=="grounded"
    assert result.sources[0].id=="F"+str(flag)


def test_genuinely_unrelated_patient_question_remains_abstention(provider):
    src=bundle(report())
    original=provider.side_effect
    def abstain(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            plan=json.loads(res.json.return_value["message"]["content"])
            plan["focus"]="unrelated"
            res.json.return_value["message"]["content"]=json.dumps(plan)
        return res
    provider.side_effect=abstain
    result=ai.answer("How should I bake a cake?",A,src,[])
    assert result.status=="insufficient"
    assert not result.sources
    assert result.recovery_attempts==[]


def test_followup(provider):
    r=ai.answer("What are its common imaging characteristics?",None,[],["What is a meningioma?"])
    assert r.status=="grounded" and r.sources[0].id=="K2"
    assert all(s in LIBRARY and s.url.startswith("https://") for s in r.sources)
    both=ai.answer("Does this report mention those features?",A,bundle(report()),["What is a meningioma?"])
    assert "dural tail · wording found" in both.content
    assert "no exact term" in both.content


def test_general_mode(provider):
    ai.answer("What is glioma?",A,bundle(report()),["patient context"])
    sent=provider.call_args.kwargs["json"]["messages"][1]["content"]
    assert "patient context" not in sent and "edema" not in sent
    assert json.loads(sent)["context"]=="general"
    assert ai.answer("Explain this report",None,[],[]).status=="insufficient"


def test_flag(provider):
    src=bundle(report())
    flag=uuid4()
    src.append(ai.Source(id="F"+str(flag),kind="flag",study=str(A),title="NeuroSync",
                         text="Potential discrepancy",related=[src[0].id]))
    result=ai.answer("Why was this flagged?",A,src,[],flag)
    assert result.sources[0].id=="F"+str(flag) and "cannot determine" in result.content
    assert ai.answer("Why flagged?",A,src,[],uuid4()).status=="insufficient"


def test_honest_limits():
    assert not retrieve("What is a retinal tear?")
    assert ai.answer("What is a retinal tear?",None,[],[]).status=="insufficient"
    assert ai.answer("What treatment?",None,[],[]).status=="restricted"
    assert ai.answer("What measurements are documented?",A,[],[]).status=="insufficient"


@pytest.mark.parametrize("bad",["", "not JSON", "{}",'{"context":"wrong","focus":"explain","selections":[]}',
                                '{"answer":"diagnosis: 3 cm"}'])
def test_invalid_output(bad,provider):
    original=provider.side_effect
    def malformed(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            res.json.return_value["message"]["content"]=bad
        return res
    provider.side_effect=malformed
    r=ai.answer("What is glioma?",None,[],[])
    assert r.status=="invalid" and not r.sources and "3 cm" not in r.content


@pytest.mark.parametrize("fault",["reference","polarity","scope","claim","guide","citation"])
def test_untrusted_claims(fault,provider):
    original=provider.side_effect
    def hostile(url,**kwargs):
        res=original(url,**kwargs)
        if url.endswith("/chat"):
            msg=res.json.return_value["message"]
            plan=json.loads(msg["content"])
            if fault=="guide":
                plan["guide"]="Review [S1]. Confirmed mass."
            if fault=="citation":
                plan["guide"]="Review [S99]."
            if fault=="reference":
                plan["selections"][0]="unknown:documented"
            if fault=="polarity":
                plan["selections"][0]="S1:model"
            if fault=="scope":
                plan["context"]="different"
            if fault=="claim":
                plan["location"]="left frontal"
            msg["content"]=json.dumps(plan)
        return res
    provider.side_effect=hostile
    assert ai.answer("Explain report",A,bundle(report()),[]).status=="invalid"


@pytest.mark.parametrize("exc,status",[(requests.Timeout(),"timeout"),(requests.ConnectionError(),"unavailable")])
def test_failures(provider,exc,status):
    provider.side_effect=[Mock(status_code=200,json=lambda:{"model_info":{"a":1}}),exc]
    assert ai.answer("What is glioma?",None,[],[]).status==status


def test_off_and_cloud(monkeypatch):
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","0")
    assert ai.answer("What is glioma?",None,[],[]).status=="unavailable"
    monkeypatch.setenv("PLATFORM_LOCAL_LLM","1")
    monkeypatch.setenv("OLLAMA_MODEL","synthetic-cloud")
    assert not ai.availability().available


@pytest.fixture
def client(monkeypatch):
    identity=dict(user_id=USER,org=ORG)
    app=FastAPI()
    app.include_router(api.router(lambda:identity))
    c=MagicMock()
    monkeypatch.setattr(api,"connect",lambda:c)
    db=c.__enter__.return_value
    return TestClient(app),db,identity


ROOT="/api/platform/intelligence/conversations"


def test_unauthorized(client):
    http,c,_=client
    c.execute.return_value.fetchone.return_value=None
    assert http.post(ROOT,json={"study":str(B)}).status_code==404
    assert http.get(ROOT+"/"+str(uuid4())).status_code==404
    assert c.execute.call_args.args[1][:2]==(ORG,USER)
    assert "t.owner_id=%s" in c.execute.call_args.args[0]


def test_thread_and_revision(client,provider):
    http,c,u=client
    thread=dict(id=uuid4(),study=None,flag=None,updated=datetime.now(timezone.utc))
    path=ROOT+"/"+str(thread["id"])
    state=dict(thread,revision=0,transcript=api.encrypt(b"[]"))
    def execute(sql,args):
        if "select t.id" in sql:
            assert "t.org=%s and t.owner_id=%s" in sql
            return Mock(fetchone=lambda:state if args==(ORG,USER,thread["id"]) else None)
        if "update clinical_threads" in sql:
            assert args[1:]==(thread["id"],ORG,USER,None,0)
            state.update(transcript=args[0],revision=2)
            return Mock(fetchone=lambda:thread)
        if "insert into clinical_threads" in sql:
            return Mock(fetchone=lambda:thread)
        assert "audit_events" in sql and "glioma" not in str(args)
    c.execute.side_effect=execute
    assert http.post(ROOT,json={}).status_code==201
    body=dict(study=None,turn=0,question="What is glioma?")
    assert http.post(path+"/messages",json=dict(body,study=str(A))).status_code==409
    sent=http.post(path+"/messages",json=body)
    assert sent.status_code==200 and len(sent.json()["messages"])==2
    assert b"glioma" not in state["transcript"]
    assert http.get(path).json()==sent.json()
    assert http.post(path+"/messages",json=body).status_code==409
    u["user_id"]=uuid4()
    assert http.get(path).status_code==404

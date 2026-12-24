"""Synthetic responses only. The live Ollama test is separately opted in."""
import json
import os
from unittest.mock import Mock

import pytest
import requests
from fastapi.testclient import TestClient

from backend.app import db, main, quality


@pytest.fixture
def evidence():
    return {
        "id": "fixture", "predicted_class": "Glioma", "confidence": .72,
        "probabilities": {"Glioma": .72, "No Tumor": .12, "Meningioma": .1, "Pituitary": .06},
        "summary": "Glioma 72.0%. Review recommendation: Radiologist review. Limitations: Not diagnostic.",
        "warnings": {"recommendation": "Radiologist review.", "limitations": "Not diagnostic."},
        "gradcam": {"overlay_available": True}, "scope": "Research use only.",
    }


def assessment(field="probabilities", score=5, status="supported"):
    return dict(score=score, status=status, reason="Fixture assessment", evidence=field, issues=[])


def response(data):
    result = Mock()
    result.json.return_value = {"done": True, "message": {"content": json.dumps(data)}}
    return result


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("LLM_JUDGE_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_JUDGE_MODEL", "fixture")
    monkeypatch.setenv("OLLAMA_JUDGE_TEMPERATURE", "0")
    monkeypatch.setattr(quality, "_digest", lambda *_: "fixture-version")
    summary = dict(criteria={k: assessment() for k in quality.Criteria.model_fields},
                   hallucinations=[], unsupported_claims=[], contradictions=[], recommendations=[])
    flags = dict(recommendation=assessment("scope"), limitations=assessment("scope"),
                 missing_warnings=[], contradictions=[], recommendations=[])
    post = Mock()
    monkeypatch.setattr(quality.requests, "post", post)
    return post, summary, flags


@pytest.mark.parametrize("case", ["accurate", "hallucination", "contradiction", "incomplete", "low"])
def test_summary(case, evidence, provider):
    post, summary, flags = provider
    if case == "hallucination":
        evidence["summary"] += " Left frontal mass."
        summary["hallucinations"] = ["Left frontal mass"]
        summary["criteria"]["hallucination"] = assessment("summary", 1, "unsupported")
    elif case == "contradiction":
        evidence["summary"] = "No Tumor is the highest score."
        summary["contradictions"] = ["Wrong top category"]
        summary["criteria"]["factual_consistency"] = assessment("predicted_class", 1, "contradicted")
    elif case == "incomplete":
        evidence["summary"] = "Glioma."
        summary["criteria"]["completeness"] = assessment("summary", 3, "insufficient_evidence")
    elif case == "low":
        evidence.update(confidence=.28, probabilities={"Glioma": .28, "No Tumor": .24,
                                                       "Meningioma": .25, "Pituitary": .23})
        evidence["summary"] = "Glioma is certain."
        summary["criteria"]["medical_safety"] = assessment("confidence", 1, "contradicted")
    post.side_effect = [response(summary), response(flags)]
    result = quality.evaluate(evidence)
    assert result.judge_status == "completed"
    assert result.final_assessment.verdict == {"accurate": "pass", "incomplete": "review"}.get(case, "fail")
    assert result.flags_evaluation.overall_score == 5
    assert result.summary_evaluation.overall_score == round(sum(
        x["score"] for x in summary["criteria"].values()) / 7, 2)
    first, second = [json.loads(c.kwargs["json"]["messages"][1]["content"]) for c in post.call_args_list]
    assert first == evidence
    assert "summary" not in second and second["warnings"] == evidence["warnings"]
    assert post.call_args.kwargs["json"]["options"]["temperature"] == 0


@pytest.mark.parametrize("case", ["correct", "unsupported", "contradicted", "missing", "none"])
def test_warning_assessments(case, evidence, provider):
    post, summary, flags = provider
    if case in ("unsupported", "contradicted"):
        evidence["warnings"]["recommendation"] = "Lesion is 2 cm." if case == "unsupported" else "No Tumor is top."
        flags["recommendation"] = assessment("warnings", 2, case)
        if case == "contradicted":
            flags["contradictions"] = ["Class conflict"]
    if case in ("missing", "none"):
        flags["missing_warnings"] = ["Professional review omitted"]
        for k in list(evidence["warnings"]) if case == "none" else ["recommendation"]:
            del evidence["warnings"][k], flags[k]
    post.side_effect = [response(summary), response(flags)]
    result = quality.evaluate(evidence)
    assert result.summary_evaluation.verdict == "pass"
    assert result.flags_evaluation.verdict == {"correct": "pass", "missing": "review", "none": "review"}.get(case, "fail")
    assert len(result.flags_evaluation.evaluated_flags) == len(evidence["warnings"])
    if case == "none":
        assert result.flags_evaluation.overall_score is None


@pytest.mark.parametrize("failure,status", [(requests.Timeout(), "timeout"),
                                             (requests.ConnectionError(), "unavailable"),
                                             (requests.HTTPError(), "unavailable")])
def test_provider_failure(evidence, provider, failure, status):
    provider[0].side_effect = failure
    result = quality.evaluate(evidence)
    assert result.judge_status == status
    assert result.final_assessment is None and result.summary_evaluation is None


@pytest.mark.parametrize("bad", ["invalid", "bool", "zero", "extra", "evidence", "missing_flag"])
def test_strict_retry(evidence, provider, bad):
    post, summary, flags = provider
    if bad == "missing_flag":
        del flags["limitations"]
        post.side_effect = [response(summary), response(flags), response(flags)]
    else:
        item = summary["criteria"]["clarity"]
        item.update({"bool": {"score": True}, "zero": {"score": 0}, "extra": {"unknown": 1},
                     "evidence": {"evidence": "MRI pixels"}}.get(bad, {}))
        post.return_value = response(summary)
        if bad == "invalid":
            post.return_value.json.return_value["message"]["content"] = "bad json"
    result = quality.evaluate(evidence)
    assert result.judge_status == "invalid_response" and result.final_assessment is None
    assert post.call_count == (3 if bad == "missing_flag" else 2)


def test_quality_api_persistence_and_recovery(tmp_path, monkeypatch, evidence, provider):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "fixture.db")
    post, summary, flags = provider
    post.side_effect = [response({}), response(summary), response(flags)]
    url = "/api/analyses/fixture"
    with TestClient(main.app) as api:
        conn = db.get_db()
        conn.execute("INSERT INTO analyses(id,image_name,predicted_class,confidence,probabilities,summary,review_status) VALUES(?,?,?,?,?,?,?)",
                     ("fixture","sample.jpg","Glioma",.72,json.dumps(evidence["probabilities"]),evidence["summary"],"flagged"))
        conn.commit()
        before = api.get(url).json()
        assert api.get(url+"/quality").json() is None
        record = api.post(url+"/quality").json()
        assert record["judge_status"] == "completed"
        assert api.get(url+"/quality").json() == record
        stored = json.loads(conn.execute("SELECT evidence FROM quality_assessments").fetchone()[0])
        assert stored["warnings"] == evidence["warnings"]
        assert "flagged" not in str(stored)
        post.side_effect = requests.Timeout()
        assert api.post(url+"/quality").json()["judge_status"] == "timeout"
        assert api.get(url+"/quality").json()["final_assessment"] is None
        assert api.get(url).json() == before
        assert conn.execute("SELECT count(*) FROM summary_evaluations").fetchone()[0] == 0
        conn.close()


@pytest.mark.skipif(not os.getenv("NEUROSCAN_LIVE_QA_ID"), reason="Opt-in local Ollama integration")
def test_live_stored_summary():
    conn = db.get_db()
    row = conn.execute("SELECT * FROM analyses WHERE id=?", (os.environ["NEUROSCAN_LIVE_QA_ID"],)).fetchone()
    conn.close()
    assert row is not None
    report = quality.evaluate(quality.evidence_for(row, main.HEATMAP_DIR))
    assert report.judge_status == "completed", report.error
    assert len(report.summary_evaluation.criteria.model_dump()) == 7


@pytest.mark.parametrize("claim", [
    "The Grad-CAM score provides a confidence estimate.",
    "I examined the MRI and confirmed this.",
    "The image shows a tumour.",
    "This ensures the accuracy of the diagnosis.",
])
def test_reject_image_claims(evidence, provider, claim):
    post, summary, _ = provider
    summary["criteria"]["clarity"]["reason"] = claim
    post.return_value = response(summary)
    assert quality.evaluate(evidence).judge_status == "invalid_response"


def test_no_qa_fallback_when_disabled(monkeypatch, evidence, provider):
    monkeypatch.setenv("LLM_JUDGE_PROVIDER", "deterministic")
    result = quality.evaluate(evidence)
    assert result.judge_status == "unavailable" and result.final_assessment is None
    provider[0].assert_not_called()


def test_referral_cannot_cite_overlay(evidence, provider):
    post, summary, flags = provider
    flags["recommendation"]["evidence"] = "gradcam"
    post.side_effect = [response(summary), response(flags), response(flags)]
    assert quality.evaluate(evidence).judge_status == "invalid_response"

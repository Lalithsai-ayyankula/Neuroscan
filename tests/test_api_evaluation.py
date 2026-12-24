import json

import pytest
from fastapi.testclient import TestClient

from backend.app import db
from backend.app import main
from backend.app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("LLM_JUDGE_PROVIDER", "LLM_JUDGE_API_KEY", "LLM_JUDGE_ENDPOINT", "NEUROSCAN_TEST_MODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.sqlite3")
    with TestClient(app) as test_client:
        yield test_client


def seed_evaluated_summary():
    connection = db.get_db()
    connection.execute(
        """INSERT INTO analyses
        (id,image_name,predicted_class,confidence,probabilities,summary)
        VALUES (?,?,?,?,?,?)""",
        ("summary-1", "sample.jpg", "Glioma", 0.8, "{}", "MRI summary"),
    )
    connection.execute(
        """INSERT INTO summary_evaluations
        (summary_id,judge_type,accuracy,completeness,no_invented_findings,clarity,
         cautious_wording,total_score,issues,reasoning,evaluation_failure)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        ("summary-1", "deterministic_fallback", 4, 4, 5, 4, 5, 22, "[]", "Local fallback.", None),
    )
    connection.commit()
    connection.close()


def test_human_validation_is_range_checked_and_compared(client):
    seed_evaluated_summary()
    invalid = client.post(
        "/api/evaluation/human-validation",
        json={
            "summary_id": "summary-1",
            "reviewer_id": "reviewer-a",
            "accuracy": 6,
            "completeness": 4,
            "no_invented_findings": 5,
            "clarity": 4,
            "cautious_wording": 5,
        },
    )
    assert invalid.status_code == 422

    saved = client.post(
        "/api/evaluation/human-validation",
        json={
            "summary_id": "summary-1",
            "reviewer_id": "reviewer-a",
            "accuracy": 2,
            "completeness": 4,
            "no_invented_findings": 5,
            "clarity": 4,
            "cautious_wording": 5,
            "comments": "Accuracy wording was overstated.",
        },
    )
    assert saved.status_code == 200
    result = client.get("/api/evaluation/summary").json()["human_validation"]
    assert result["count"] == 1
    assert result["mean_absolute_error"] == pytest.approx(0.4)
    assert len(result["disagreements"]) == 1
    assert result["disagreements"][0]["criterion"] == "accuracy"


def test_human_validation_requires_an_existing_summary_judgment(client):
    response = client.post(
        "/api/evaluation/human-validation",
        json={
            "summary_id": "missing",
            "reviewer_id": "reviewer",
            "accuracy": 3,
            "completeness": 3,
            "no_invented_findings": 3,
            "clarity": 3,
            "cautious_wording": 3,
        },
    )
    assert response.status_code == 404

    connection = db.get_db()
    connection.execute(
        "INSERT INTO analyses (id,image_name,summary) VALUES (?,?,?)",
        ("summary-2", "unjudged.jpg", "summary"),
    )
    connection.commit()
    connection.close()
    response = client.post(
        "/api/evaluation/human-validation",
        json={
            "summary_id": "summary-2",
            "reviewer_id": "reviewer",
            "accuracy": 3,
            "completeness": 3,
            "no_invented_findings": 3,
            "clarity": 3,
            "cautious_wording": 3,
        },
    )
    assert response.status_code == 409


def test_evaluation_report_is_downloadable_json(client):
    response = client.get("/api/evaluation/report")
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith(
        'filename="neuroscan-evaluation-report.json"'
    )
    payload = json.loads(response.content)
    assert "classification" in payload
    assert "summary_quality" in payload
    assert "human_validation" in payload
    assert "summary_evaluations" in payload
    assert "human_validation_records" in payload


def test_review_rejects_unknown_analysis(client):
    response = client.post(
        "/api/reviews",
        json={
            "analysis_id": "missing",
            "reviewer_id": "reviewer",
            "decision": "flagged",
        },
    )
    assert response.status_code == 404


def test_summary_judge_failure_is_recorded_and_reported(client, monkeypatch):
    connection = db.get_db()
    connection.execute(
        "INSERT INTO analyses (id,image_name,summary) VALUES (?,?,?)",
        ("judge-failure", "failure.jpg", "Generated summary"),
    )
    connection.commit()
    connection.close()

    def failed_judge(_summary):
        return {
            "accuracy": 4,
            "completeness": 3,
            "no_invented_findings": 5,
            "clarity": 4,
            "cautious_wording": 5,
            "total_score": 21,
            "issues": [],
            "reasoning": "Local fallback after provider error.",
            "judge_type": "deterministic_fallback",
            "evaluation_failure": "Provider unavailable",
        }

    monkeypatch.setattr(main, "judge_summary", failed_judge)
    run = client.post("/api/evaluation/run-summary-judge")
    assert run.status_code == 200
    assert run.json() == {"evaluated": 1, "failures": 1}
    summary = client.get("/api/evaluation/summary").json()
    assert summary["summary_quality"]["failures"] == 1
    records = client.get("/api/evaluation/summaries").json()
    assert records[0]["evaluation_failure"] == "Provider unavailable"


def test_held_out_prediction_csv_is_available(client):
    response = client.get("/api/evaluation/predictions.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "case_id,image_file,true_class,predicted_class" in response.text


def test_invalid_uploads_and_missing_checkpoint(client, tmp_path, monkeypatch):
    from backend.app.model import load_model
    from PIL import Image
    from io import BytesIO

    def upload(data, mime):
        return client.post("/api/analyze", files={"file": ("image.jpg", data, mime)})

    assert upload(b"abc", "text/plain").status_code == 415
    assert load_model(tmp_path / "absent.pt") == (None, None)
    if main.model is not None:
        assert upload(b"broken", "image/jpeg").status_code == 415
        buf = BytesIO()
        Image.new("RGB", (10, 10)).save(buf, "BMP")
        assert upload(buf.getvalue(), "image/jpeg").status_code == 415
    monkeypatch.setattr(main, "model", None)
    assert upload(b"abc", "image/jpeg").status_code == 503
    assert client.get("/artifacts/neuroscan.db").status_code == 404


def test_real_analysis_and_judge_versions(client, tmp_path, monkeypatch):
    from PIL import Image
    from backend.app import judge
    from unittest.mock import Mock
    image = next((main.ROOT / "data/prepared/test").glob("*/*.jpg"), None)
    if not image or main.model is None:
        pytest.skip("Requires test data and trained checkpoint")
    for key in ("ROOT", "UPLOAD_DIR", "HEATMAP_DIR"):
        monkeypatch.setattr(main, key, tmp_path)
    # Use separate paths for originals and overlays.
    heatmaps = tmp_path / "artifacts/heatmaps"
    heatmaps.mkdir(parents=True)
    monkeypatch.setattr(main, "HEATMAP_DIR", heatmaps)
    monkeypatch.delenv("LLM_JUDGE_API_KEY", raising=False)
    monkeypatch.setenv("NEUROSCAN_TEST_MODE", "1")
    result = client.post("/api/analyze", files={"file": (image.name, image.read_bytes(), "image/jpeg")}).json()
    probs = result["probabilities"]
    assert len(probs) == 4 and sum(probs.values()) == pytest.approx(1)
    assert probs[result["predicted_class"]] == max(probs.values()) == result["confidence"]
    assert result["predicted_class"] in result["summary"]
    with Image.open(tmp_path / result["heatmap_image"].lstrip("/")) as overlay:
        assert overlay.getextrema()[0][0] < overlay.getextrema()[0][1]
    assert client.post("/api/reviews", json={"analysis_id": result["id"], "decision": "flagged"}).is_success
    assert client.get("/api/analyses").json()[0]["review_status"] == "flagged"
    run = "/api/evaluation/run-summary-judge"
    assert client.post(run).json()["failures"] == 0
    record = client.get("/api/evaluation/summaries").json()[0]
    assert record["probabilities"] == probs
    assert record["accuracy"] == 5 and record["judge_type"] == "deterministic_fallback"
    scores = dict(accuracy=2, completeness=3, clarity=4, cautious_wording=5, no_invented_findings=1)
    entry = dict(summary_id=result["id"], evaluation_id=record["evaluation_id"], **scores)
    url = "/api/evaluation/human-validation"
    assert client.post(url, json=entry | {"accuracy": True}).status_code == 422
    assert client.post(url, json=entry).is_success
    monkeypatch.setenv("LLM_JUDGE_API_KEY", "mock-secret-token")
    monkeypatch.setenv("LLM_JUDGE_ENDPOINT", "https://example.invalid")
    post = Mock()
    monkeypatch.setattr(judge.requests, "post", post)
    for change in ({"accuracy": True}, {"total_score": 16}, {"clarity": 6}, {}):
        answer = dict(**scores, total_score=15, issues=[], reasoning="test") | change
        post.return_value.json.return_value = {"choices": [{"message": {"content": json.dumps(answer)}}]}
        assert client.post(run).json()["failures"] == int(bool(change))
        reference = json.loads(post.call_args.kwargs["json"]["messages"][1]["content"])["reference"]
        assert reference["probabilities"] == probs
    from scripts import verify_judge
    monkeypatch.setenv("LLM_JUDGE_MODEL", "mock-model")
    monkeypatch.setattr(verify_judge.sys, "argv", ["verify_judge.py", "--summary-id", result["id"]])
    verify_judge.main()
    assert client.post(url, json=entry).status_code == 409
    report = client.get("/api/evaluation/report").json()
    sources = report["summary_quality"]["by_source"]
    assert sources["external_llm"]["average_score"] == 15
    assert sources["external_llm"]["mean_absolute_error"] is None
    assert sources["deterministic_fallback"]["comparison_count"] == 1
    assert report["human_validation"]["comparisons"][0]["evaluation_id"] == record["evaluation_id"]


def test_report_matches_raw_class_pairs(client):
    import csv
    from io import StringIO
    rows = list(csv.DictReader(StringIO(client.get("/api/evaluation/predictions.csv").text)))
    metrics = client.get("/api/evaluation/classification").json()
    binary = metrics["binary_abnormality"]
    pairs = [(r["true_class"], r["predicted_class"]) for r in rows]
    exact = sum(a == b for a, b in pairs)
    assert metrics["test_sample_count"] == len(rows)
    assert metrics["accuracy"] == exact / len(rows)
    for name, truth, prediction in [("tp", True, True), ("tn", False, False),
                                    ("fp", False, True), ("fn", True, False)]:
        assert binary[name] == sum((a != "notumor", b != "notumor") == (truth, prediction)
                                   for a, b in pairs)
    assert binary["correct"] == binary["tp"] + binary["tn"] == exact + binary["subtype_errors"]
    assert binary["accuracy"] == binary["correct"] / len(rows)


def test_reviewer_report_filters_sources(client, monkeypatch):
    seed_evaluated_summary()
    url = "/api/evaluation/human-validation"
    report = "/api/evaluation/reviewer-report"
    entry = dict(summary_id="summary-1", evaluation_id=1, reviewer_id="fixture",
                 accuracy=2, completeness=4, no_invented_findings=5, clarity=4,
                 cautious_wording=5, comments="Fixture")
    assert client.post(url, json=entry).is_success
    entry["independent_review"] = True
    monkeypatch.setenv("NEUROSCAN_TEST_MODE", "1")
    assert client.post(url, json=entry).is_success
    assert client.get(report).json()["reviewer_submissions"] == 0
    monkeypatch.delenv("NEUROSCAN_TEST_MODE")
    assert client.post(url, json=entry).is_success
    result = client.get(report).json()
    assert result["reviewer_submissions"] == 1
    assert result["human_llm_mae"] is None
    connection = db.get_db()
    connection.execute("UPDATE summary_evaluations SET judge_type='external_llm'")
    connection.commit()
    connection.close()
    assert client.get(report).json()["human_llm_mae"] == pytest.approx(0.4)


def test_timeout_does_not_leak_key(monkeypatch):
    from backend.app import judge
    from unittest.mock import Mock
    monkeypatch.setenv("LLM_JUDGE_ENDPOINT", "https://example.invalid")
    monkeypatch.setenv("LLM_JUDGE_API_KEY", "fixture-secret")
    monkeypatch.setattr(judge.requests, "post", Mock(side_effect=judge.requests.Timeout("fixture-secret")))
    result = judge.judge_summary("summary", dict(id="a", probabilities={"Glioma": 1},
                                                confidence=1, predicted_class="Glioma"))
    assert result["judge_type"] == "deterministic_fallback"
    assert "Timeout" in result["evaluation_failure"]
    assert "fixture-secret" not in str(result)


@pytest.fixture
def ollama(client, monkeypatch):
    from unittest.mock import Mock
    from backend.app import judge
    monkeypatch.setenv("LLM_JUDGE_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_ENDPOINT", "http://localhost:11434/api/chat")
    monkeypatch.setenv("OLLAMA_MODEL", "fixture-model")
    monkeypatch.setenv("LLM_JUDGE_API_KEY", "must-never-be-sent")
    seed_evaluated_summary()
    connection = db.get_db()
    connection.execute("UPDATE analyses SET probabilities=?", (json.dumps({"Glioma": 0.8, "No Tumor": 0.2}),))
    connection.commit()
    connection.close()
    post = Mock()
    monkeypatch.setattr(judge.requests, "post", post)
    return post


def test_ollama_judgment_and_comparison(client, ollama):
    from backend.app.judge import RUBRIC
    scores = dict(accuracy=4, completeness=4, no_invented_findings=5, clarity=4, cautious_wording=5)
    answer = dict(**scores, total_score=22, issues=[], reasoning="Fixture")
    ollama.return_value.json.return_value = {"done": True, "message": {"content": json.dumps(answer)}}
    assert client.get("/api/health").json()["judge_provider"] == "ollama"
    assert client.post("/api/evaluation/run-summary-judge").json()["failures"] == 0
    assert ollama.call_args.args == ("http://localhost:11434/api/chat",)
    args = ollama.call_args.kwargs
    payload = args["json"]
    assert "Authorization" not in args["headers"] and args["timeout"] == (5, 120)
    assert payload["model"] == "fixture-model" and payload["stream"] is False
    assert set(payload["format"]["required"]) == set(answer)
    assert RUBRIC in payload["messages"][0]["content"]
    assert json.loads(payload["messages"][1]["content"])["reference"]["confidence"] == 0.8
    row = client.get("/api/evaluation/summaries").json()[0]
    assert row["judge_type"] == "ollama" and row["total_score"] == 22
    entry = dict(**scores, independent_review=True, reviewer_id="fixture", summary_id=row["id"],
                 evaluation_id=row["evaluation_id"])
    assert client.post("/api/evaluation/human-validation", json=entry).is_success
    report = client.get("/api/evaluation/reviewer-report").json()
    assert report["human_ollama_mae"] == 0 and report["human_llm_mae"] is None


@pytest.mark.parametrize("failure", ["timeout", "connection", "http", "invalid", "incomplete", "total", "boolean"])
def test_ollama_failure_is_only_fallback(client, ollama, failure):
    import requests
    if failure in ("timeout", "connection"):
        ollama.side_effect = requests.Timeout() if failure == "timeout" else requests.ConnectionError()
    elif failure == "http":
        ollama.return_value.raise_for_status.side_effect = requests.HTTPError()
    else:
        result = dict(accuracy=True if failure == "boolean" else 1, completeness=1,
                      no_invented_findings=1, clarity=1, cautious_wording=1,
                      total_score=25 if failure == "total" else 5, issues=[], reasoning="Fixture")
        ollama.return_value.json.return_value = {
            "done": failure != "incomplete",
            "message": {"content": "bad" if failure == "invalid" else json.dumps(result)},
        }
    assert client.post("/api/evaluation/run-summary-judge").json()["failures"] == 1
    row = client.get("/api/evaluation/summaries").json()[0]
    assert row["judge_type"] == "deterministic_fallback" and "ollama" in row["evaluation_failure"]
    sources = client.get("/api/evaluation/summary").json()["summary_quality"]["by_source"]
    assert sources["ollama"]["average_score"] is None and sources["external_llm"]["count"] == 0
    assert sources["deterministic_fallback"]["count"] == 1

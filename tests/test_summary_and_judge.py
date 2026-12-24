from backend.app.summary import generate_summary
from backend.app.judge import local_fallback


def test_summary_contains_model_outputs():
    summary = generate_summary(
        "test-id",
        "glioma",
        0.72,
        {"Glioma": 0.72, "Meningioma": 0.10, "No Tumor": 0.12, "Pituitary": 0.06},
    )
    assert "test-id" in summary
    assert "72.0%" in summary
    assert "Glioma" in summary
    assert "not a medical diagnosis" in summary.lower()


def test_deterministic_fallback_is_structured():
    result = local_fallback("Predicted category: No Tumor\nModel confidence: 80%\n"
                            "Other class probabilities: Glioma 5%\nAI observation:\n"
                            "Review recommendation:\nLimitations:")
    assert 0 <= result["total_score"] <= 25
    assert result["judge_type"] == "deterministic_fallback"



def test_ai_summary_and_safe_fallback(monkeypatch):
    import json
    from unittest.mock import Mock
    from backend.app import summary

    monkeypatch.delenv("NEUROSCAN_TEST_MODE", raising=False)
    monkeypatch.setenv("OLLAMA_SUMMARY_MODEL", "fixture")
    post = Mock()
    monkeypatch.setattr(summary.requests, "post", post)
    args = ("case", "glioma", 0.72, {"Glioma": 0.72, "No Tumor": 0.28})
    response = dict(observation="Glioma ranked first at 72.0%.",
                    recommendation="Ask a radiologist to review.",
                    limitations="This is not a diagnosis. Grad-CAM shows influence.")
    post.return_value.json.return_value = {"done": True, "message": {"content": json.dumps(response)}}
    report, source = summary.create_review(*args)
    assert source == "Ollama / fixture" and response["observation"] in report
    assert "No Tumor: 28.0%" in report
    assert post.call_args.kwargs["json"]["model"] == "fixture"
    for content in ("invalid", json.dumps(response).replace("72.0%", "99.0%"),
                    json.dumps(response).replace("Glioma", "No Tumor")):
        post.return_value.json.return_value["message"]["content"] = content
        assert summary.create_review(*args)[1] == "Template fallback"
    post.side_effect = summary.requests.Timeout()
    assert summary.create_review(*args)[1] == "Template fallback"

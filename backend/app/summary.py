import json
import os
import re

import requests

from typing import Dict


def generate_summary(image_id: str, predicted: str, confidence: float, probabilities: Dict[str, float]) -> str:
    display = {k: v for k, v in probabilities.items()}
    ordered = ", ".join(
        f"{name}: {value:.1%}" for name, value in sorted(display.items(), key=lambda item: item[1], reverse=True)
    )
    predicted_name = predicted.replace("_", " ").title()
    if predicted_name == "Notumor":
        predicted_name = "No Tumor"
    return _facts(image_id, predicted_name, confidence, ordered) + (
        "AI observation:\n"
        f"The 2D classification model assigned the highest probability to the {predicted_name} category.\n\n"
        "Review recommendation:\n"
        "Further interpretation by a qualified radiologist is required. This result is for research and human review only.\n\n"
        "Limitations:\n"
        "This is not a medical diagnosis and does not replace a radiologist. Grad-CAM highlights regions that influenced "
        "the model, but does not identify verified tumour boundaries or anatomical findings."
    )


def _facts(image_id, predicted_name, confidence, ordered):
    return (
        "MRI AI Review Summary\n\n"
        f"Image identifier: {image_id}\n"
        f"Predicted category: {predicted_name}\n"
        f"Model confidence: {confidence:.1%}\n"
        f"Other class probabilities: {ordered}\n\n"
        "Review status at generation: pending\n"
    )


def _narrative(category, confidence, probabilities, model):
    fields = ("observation", "recommendation", "limitations")
    schema = {
        "type": "object", "required": list(fields), "additionalProperties": False,
        "properties": {field: {"type": "string"} for field in fields},
    }
    prompt = (
        "Write a brief English research summary of a 2D classifier output. You did not see the image. "
        "Write one sentence per field. In observation report the highest model class by exact name "
        "and its exact percentage once. Mention only that category. In recommendation request review "
        "by a qualified radiologist. In limitations explain that this is not a diagnosis and that "
        "Grad-CAM only illustrates model influence. Do not state any patient findings, anatomy, "
        "location, size, symptoms, treatment or other numbers. Use plain text without headings."
    )
    evidence = {"top_class": category, "confidence": confidence,
                "probabilities": {k: f"{v:.1%}" for k, v in probabilities.items()}}
    response = requests.post(
        os.getenv("OLLAMA_ENDPOINT", "http://127.0.0.1:11434/api/chat"),
        json={"model": model, "stream": False, "format": schema,
              "options": {"temperature": 0, "num_predict": 300},
              "messages": [{"role": "system", "content": prompt},
                           {"role": "user", "content": json.dumps(evidence)}]},
        timeout=(3, 90), allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if body.get("done") is not True or body.get("error") or body.get("done_reason") == "length":
        raise ValueError("Incomplete generation")
    result = json.loads(body["message"]["content"])
    if not isinstance(result, dict) or set(result) != set(fields) or not all(
        isinstance(v, str) and 0 < len(v.strip()) <= 500 for v in result.values()
    ):
        raise ValueError("Invalid narrative")
    observation, review, limits = (result[k].strip() for k in fields)
    text = " ".join((observation, review, limits)).lower()
    if (category.lower() not in observation.lower() or confidence not in observation
            or re.search(r"\d", text.replace(confidence, "", 1).replace("2d", ""))
            or any(k.lower() in text for k in probabilities if k != category)
            or "radiologist" not in review.lower() or "grad-cam" not in limits.lower()
            or not re.search(r"not (?:a |a medical |a clinical )?diagnos", limits.lower())
            or re.search(r"\b(patient|lesion|mass|symptoms?|surgery|treatment|confirmed|definitely|located|left|right|lobe)\b", text)):
        raise ValueError("Unsupported or incomplete narrative")
    return f"AI observation:\n{observation}\n\nReview recommendation:\n{review}\n\nLimitations:\n{limits}"


def create_review(image_id, predicted, confidence, probabilities):
    model = os.getenv("OLLAMA_SUMMARY_MODEL") or os.getenv("OLLAMA_MODEL") or "qwen2.5:1.5b"
    if os.getenv("NEUROSCAN_TEST_MODE") != "1":
        category = max(probabilities, key=probabilities.get)
        ordered = ", ".join(f"{k}: {v:.1%}" for k, v in sorted(probabilities.items(), key=lambda x: -x[1]))
        try:
            narrative = _narrative(category, f"{confidence:.1%}", probabilities, model)
            return _facts(image_id, category, confidence, ordered) + narrative, f"Ollama / {model}"
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
            pass
    return generate_summary(image_id, predicted, confidence, probabilities), "Template fallback"

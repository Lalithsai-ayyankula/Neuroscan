from __future__ import annotations

import json
import sys
import csv
from pathlib import Path

import torch
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,

    precision_recall_fscore_support,
)
from torch.utils.data import DataLoader
from torchvision import datasets, transforms


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.model import build_model


def main():
    checkpoint_path = ROOT / "artifacts" / "model.pt"
    if not checkpoint_path.exists():
        raise SystemExit("No checkpoint. Run python scripts/train.py first.")
    payload = torch.load(checkpoint_path, map_location="cpu")
    classes = payload["classes"]
    model = build_model(len(classes))
    model.load_state_dict(payload["model_state"])
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device).eval()

    transform = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    test_data = datasets.ImageFolder(ROOT / "data" / "prepared" / "test", transform)
    if classes != test_data.classes:
        raise ValueError("Checkpoint and test class orders differ")
    loader = DataLoader(test_data, batch_size=32, shuffle=False, num_workers=0)
    y_true, y_pred = [], []
    with torch.no_grad():
        for images, labels in loader:
            logits = model(images.to(device))
            y_pred.extend(logits.argmax(1).cpu().tolist())
            y_true.extend(labels.tolist())

    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=list(range(len(test_data.classes))), zero_division=0
    )
    per_class = {
        test_data.classes[i]: {
            "precision": float(precision[i]),
            "recall": float(recall[i]),
            "f1": float(f1[i]),
            "support": int(support[i]),
        }
        for i in range(len(test_data.classes))
    }
    macro_precision, macro_recall, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )
    weighted_precision, weighted_recall, weighted_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )
    negative_index = test_data.class_to_idx["notumor"]
    binary_true = [0 if value == negative_index else 1 for value in y_true]
    binary_pred = [0 if value == negative_index else 1 for value in y_pred]
    tn = sum(1 for t, p in zip(binary_true, binary_pred) if t == 0 and p == 0)
    fp = sum(1 for t, p in zip(binary_true, binary_pred) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(binary_true, binary_pred) if t == 1 and p == 0)
    tp = sum(1 for t, p in zip(binary_true, binary_pred) if t == 1 and p == 1)
    test_cases = []
    for index, (true_index, predicted_index) in enumerate(zip(y_true, y_pred), start=1):
        image_path = test_data.samples[index - 1][0]
        test_cases.append({
            "case_id": f"test-{index:04d}",
            "image_file": Path(image_path).name,
            "true_class": test_data.classes[true_index],
            "predicted_class": test_data.classes[predicted_index],
            "correct": true_index == predicted_index,
            "binary_true": "abnormal" if true_index != negative_index else "no_tumor",
            "binary_predicted": "abnormal" if predicted_index != negative_index else "no_tumor",
        })
    false_positive_cases = [
        {key: item[key] for key in ("case_id", "image_file", "true_class", "predicted_class")}
        for item in test_cases
        if item["binary_true"] == "no_tumor" and item["binary_predicted"] == "abnormal"
    ]
    false_negative_cases = [
        {key: item[key] for key in ("case_id", "image_file", "true_class", "predicted_class")}
        for item in test_cases
        if item["binary_true"] == "abnormal" and item["binary_predicted"] == "no_tumor"
    ]

    metrics = {
        "status": "evaluated",
        "test_sample_count": len(test_data),
        "classes": test_data.classes,
        "four_class_correct": sum(t == p for t, p in zip(y_true, y_pred)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision_macro": float(macro_precision),
        "recall_macro": float(macro_recall),
        "f1_macro": float(macro_f1),
        "precision_weighted": float(weighted_precision),
        "recall_weighted": float(weighted_recall),
        "f1_weighted": float(weighted_f1),
        "per_class": per_class,
        "confusion_matrix": confusion_matrix(
            y_true, y_pred, labels=list(range(len(test_data.classes)))
        ).tolist(),
        "binary_abnormality": {
            "accuracy": float(accuracy_score(binary_true, binary_pred)),
            "correct": tp + tn,
            "negative_class": "notumor",
            "positive_classes": [c for c in classes if c != "notumor"],
            "subtype_errors": sum(t != p and negative_index not in (t, p)
                                  for t, p in zip(y_true, y_pred)),
            "tp": tp,
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "sensitivity": tp / (tp + fn) if tp + fn else 0.0,
            "specificity": tn / (tn + fp) if tn + fp else 0.0,
            "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
            "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0,
            "false_positive_cases": false_positive_cases,
            "false_negative_cases": false_negative_cases,
        },
        "misclassified_cases": [item for item in test_cases if not item["correct"]],
    }
    report_path = ROOT / "reports" / "classification_metrics.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    predictions_path = ROOT / "reports" / "test_predictions.csv"
    with predictions_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=test_cases[0].keys())
        writer.writeheader()
        writer.writerows(test_cases)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()

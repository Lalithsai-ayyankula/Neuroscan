from __future__ import annotations

import json
import uuid
import os
import sys
from pathlib import Path
import subprocess
from statistics import mean
from contextlib import asynccontextmanager

import torch
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from typing import Literal

from .db import get_db, init_db
from . import quality
from contextlib import closing
from .gradcam import GradCAM
from .model import CLASSES, CHECKPOINT, DISPLAY_CLASSES, load_model, preprocess
from starlette.concurrency import run_in_threadpool
from .summary import create_review
from .judge import configured_provider, judge_summary


ROOT = Path(__file__).resolve().parents[2]
UPLOAD_DIR = ROOT / "data" / "uploads"
HEATMAP_DIR = ROOT / "artifacts" / "heatmaps"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
HEATMAP_DIR.mkdir(parents=True, exist_ok=True)

@asynccontextmanager
async def lifespan(application: FastAPI):
    init_db()
    yield


app = FastAPI(title="NeuroScan AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/artifacts/heatmaps", StaticFiles(directory=str(HEATMAP_DIR)), name="artifacts")
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

model, device = load_model()
gradcam = GradCAM(model) if model is not None else None


class ReviewInput(BaseModel):
    analysis_id: str
    reviewer_id: str = Field(default="anonymous", min_length=1, max_length=100)
    decision: Literal["approved for further review", "flagged", "additional review requested"]
    comments: str = Field(default="", max_length=4000)


class HumanValidationInput(BaseModel):
    summary_id: str
    evaluation_id: int | None = None
    independent_review: bool = Field(False, strict=True)
    reviewer_id: str = Field(default="anonymous", min_length=1, max_length=100)
    accuracy: int = Field(strict=True, ge=0, le=5)
    completeness: int = Field(strict=True, ge=0, le=5)
    no_invented_findings: int = Field(strict=True, ge=0, le=5)
    clarity: int = Field(strict=True, ge=0, le=5)
    cautious_wording: int = Field(strict=True, ge=0, le=5)
    comments: str = Field(default="", max_length=4000)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "test_mode": os.getenv("NEUROSCAN_TEST_MODE") == "1",
        "judge_provider": configured_provider(),
        "model_available": model is not None,
        "device": str(device) if device else "none",
        "warning": "Research prototype, not a medical diagnosis.",
    }


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...)):
    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(415, "Upload a JPEG, PNG, or WebP MRI image.")
    content = await file.read(10 * 1024 * 1024 + 1)
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "Image exceeds 10 MB.")
    if model is None:
        raise HTTPException(503, "No trained model checkpoint found. Train it with python scripts/train.py.")

    analysis_id = str(uuid.uuid4())
    upload_path = UPLOAD_DIR / f"{analysis_id}.jpg"
    try:
        image = Image.open(__import__("io").BytesIO(content))
        if image.format not in {"JPEG", "PNG", "WEBP"} or getattr(image, "is_animated", False):
            raise HTTPException(415, "Expected a single JPEG, PNG or WebP image.")
        image = image.convert("RGB")
        image.thumbnail((1024, 1024))
        image.save(upload_path, format="JPEG", quality=92)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(415, "The uploaded file is not a valid image.")

    tensor = preprocess(image).to(device)
    with torch.enable_grad():
        tensor.requires_grad_(True)
        logits = model(tensor.unsqueeze(0))
        probabilities = torch.softmax(logits, dim=1)[0].detach().cpu()
    class_index = int(probabilities.argmax().item())
    predicted = CLASSES[class_index]
    probability_map = {DISPLAY_CLASSES[c]: float(probabilities[i]) for i, c in enumerate(CLASSES)}

    heatmap = gradcam.generate(tensor, class_index, image)
    heatmap_path = HEATMAP_DIR / f"{analysis_id}.jpg"
    heatmap.save(heatmap_path, format="JPEG", quality=92)
    summary, summary_source = await run_in_threadpool(
        create_review,
        analysis_id,
        predicted,
        float(probabilities[class_index]),
        probability_map,
    )

    db = get_db()
    db.execute(
        "INSERT INTO analyses (id,image_name,image_path,heatmap_path,predicted_class,confidence,probabilities,summary,summary_source) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            analysis_id,
            file.filename,
            str(upload_path.relative_to(ROOT)).replace("\\", "/"),
            str(heatmap_path.relative_to(ROOT)).replace("\\", "/"),
            DISPLAY_CLASSES[predicted],
            float(probabilities[class_index]),
            json.dumps(probability_map),
            summary, summary_source,
        ),
    )
    db.commit()
    db.close()
    return {
        "id": analysis_id,
        "predicted_class": DISPLAY_CLASSES[predicted],
        "confidence": float(probabilities[class_index]),
        "probabilities": probability_map,
        "summary": summary,
        "summary_source": summary_source,
        "original_image": f"/uploads/{upload_path.name}",
        "heatmap_image": f"/artifacts/{heatmap_path.relative_to(ROOT / 'artifacts').as_posix()}",
        "review_status": "pending",
        "model_status": "trained checkpoint",
    }


@app.get("/api/analyses")
def analyses():
    db = get_db()
    rows = db.execute("SELECT * FROM analyses ORDER BY created_at DESC").fetchall()
    db.close()
    return [dict(row) | {"probabilities": json.loads(row["probabilities"] or "{}")} for row in rows]


@app.get("/api/analyses/{analysis_id}")
def analysis_detail(analysis_id: str):
    db = get_db()
    row = db.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,)).fetchone()
    db.close()
    if row is None:
        raise HTTPException(404, "Analysis not found.")
    item = dict(row)
    item["probabilities"] = json.loads(item["probabilities"] or "{}")
    item["original_image"] = f"/uploads/{Path(item['image_path']).name}" if item["image_path"] else None
    item["heatmap_image"] = f"/artifacts/{item['heatmap_path'].removeprefix('artifacts/')}" if item["heatmap_path"] else None
    return item


@app.post("/api/reviews")
def save_review(review: ReviewInput):
    db = get_db()
    if not db.execute("SELECT 1 FROM analyses WHERE id=?", (review.analysis_id,)).fetchone():
        db.close()
        raise HTTPException(404, "Analysis not found.")
    db.execute(
        "INSERT INTO human_reviews (analysis_id,reviewer_id,decision,comments) VALUES (?,?,?,?)",
        (review.analysis_id, review.reviewer_id, review.decision, review.comments),
    )
    db.execute(
        "UPDATE analyses SET review_status=? WHERE id=?",
        (review.decision, review.analysis_id),
    )
    db.commit()
    db.close()
    return {"status": "saved"}


@app.post("/api/evaluation/human-validation")
def save_human_validation(item: HumanValidationInput):
    db = get_db()
    origin = "unverified"
    if os.getenv("NEUROSCAN_TEST_MODE") == "1":
        origin = "test"
    elif item.independent_review:
        if not item.evaluation_id or item.reviewer_id.strip().lower() in {"", "anonymous", "demo-reviewer"}:
            db.close()
            raise HTTPException(422, "Provide a reviewer pseudonym and judgment ID.")
        origin = "reviewer"
    analysis = db.execute("SELECT 1 FROM analyses WHERE id=?", (item.summary_id,)).fetchone()
    judge = db.execute(
        "SELECT id FROM summary_evaluations WHERE summary_id=? ORDER BY id DESC LIMIT 1",
        (item.summary_id,),
    ).fetchone()
    if not analysis:
        db.close()
        raise HTTPException(404, "Summary not found.")
    if judge and item.evaluation_id is not None and judge["id"] != item.evaluation_id:
        db.close()
        raise HTTPException(409, "Judge changed. Refresh before scoring.")
    if not judge:
        db.close()
        raise HTTPException(409, "Run the summary judge before submitting human validation.")
    db.execute(
        """INSERT INTO human_validation
        (origin,evaluation_id,summary_id,reviewer_id,accuracy,completeness,no_invented_finding,clarity,cautious_wording,comments)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            origin, judge["id"], item.summary_id,
            item.reviewer_id,
            item.accuracy,
            item.completeness,
            item.no_invented_findings,
            item.clarity,
            item.cautious_wording,
            item.comments,
        ),
    )
    db.commit()
    validation_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.close()
    return {"status": "saved", "id": validation_id}


@app.get("/api/evaluation/summaries")
def evaluated_summaries():
    db = get_db()
    rows = db.execute(
        """
        SELECT a.id, a.image_name, a.predicted_class, a.confidence, a.probabilities, a.summary, a.summary_source,
               se.id AS evaluation_id, se.judge_type, se.accuracy, se.completeness,
               se.no_invented_findings, se.clarity, se.cautious_wording,
               se.total_score, se.issues, se.reasoning, se.evaluation_failure
        FROM analyses a
        JOIN summary_evaluations se ON se.id=(
            SELECT MAX(latest.id) FROM summary_evaluations latest WHERE latest.summary_id=a.id
        )
        ORDER BY a.created_at DESC
        """
    ).fetchall()
    db.close()
    results = []
    for row in rows:
        item = dict(row)
        item["probabilities"] = json.loads(item["probabilities"] or "{}")
        item["issues"] = json.loads(item["issues"] or "[]")
        results.append(item)
    return results


@app.get("/api/evaluation/human-validation")
def human_validation_records():
    db = get_db()
    rows = db.execute(
        """
        SELECT hv.id, hv.origin, hv.evaluation_id, hv.summary_id, hv.reviewer_id, hv.accuracy, hv.completeness,
               hv.no_invented_finding AS no_invented_findings, hv.clarity,
               hv.cautious_wording, hv.comments, hv.created_at, a.image_name,
               a.predicted_class
        FROM human_validation hv
        LEFT JOIN analyses a ON a.id=hv.summary_id
        ORDER BY hv.created_at DESC, hv.id DESC
        """
    ).fetchall()
    db.close()
    return [dict(row) for row in rows]


@app.get("/api/evaluation/summary")
def evaluation_summary():
    db = get_db()
    classification_row = db.execute(
        "SELECT payload FROM evaluation_runs WHERE run_type='classification' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    latest_judges = db.execute(
        """
        SELECT se.* FROM summary_evaluations se
        JOIN (SELECT summary_id, MAX(id) AS latest_id FROM summary_evaluations GROUP BY summary_id) latest
        ON latest.latest_id=se.id
        """
    ).fetchall()
    pinned = {r["id"]: dict(r) for r in db.execute(
        "SELECT * FROM summary_evaluations WHERE id IN (SELECT evaluation_id FROM human_validation)"
    )}
    human_rows = db.execute(
        """
        SELECT hv.*, a.image_name FROM human_validation hv
        LEFT JOIN analyses a ON a.id=hv.summary_id
        ORDER BY hv.created_at, hv.id
        """
    ).fetchall()
    db.close()
    report_path = ROOT / "reports" / "classification_metrics.json"
    if report_path.exists():
        classification = json.loads(report_path.read_text(encoding="utf-8"))
    else:
        classification = json.loads(classification_row["payload"]) if classification_row else None
    criteria = [
        "accuracy", "completeness", "no_invented_findings", "clarity", "cautious_wording"
    ]
    judge_counts = {}
    judge_scores = {key: [] for key in criteria}
    judge_failures = 0
    judges_by_summary = {}
    for row in latest_judges:
        judge = dict(row)
        judge_counts[judge["judge_type"] or "unknown"] = judge_counts.get(judge["judge_type"] or "unknown", 0) + 1
        judge_failures += bool(judge["evaluation_failure"])
        judges_by_summary[judge["summary_id"]] = judge
        for key in criteria:
            if judge[key] is not None:
                judge_scores[key].append(float(judge[key]))
    judge_totals = [float(row["total_score"]) for row in latest_judges if row["total_score"] is not None]
    human_totals = []
    comparisons = []
    absolute_errors = []
    disagreements = []
    for row in human_rows:
        human = dict(row)
        scores = {
            "accuracy": human["accuracy"],
            "completeness": human["completeness"],
            "no_invented_findings": human["no_invented_finding"],
            "clarity": human["clarity"],
            "cautious_wording": human["cautious_wording"],
        }
        human_totals.append(sum(scores.values()))
        judge = pinned.get(human["evaluation_id"]) if human["evaluation_id"] else judges_by_summary.get(human["summary_id"])
        if not judge:
            continue
        criterion_errors = {
            key: abs(scores[key] - float(judge[key])) for key in criteria
        }
        mae = mean(criterion_errors.values())
        absolute_errors.extend(criterion_errors.values())
        comparison = {
            "summary_id": human["summary_id"],
            "reviewer_id": human["reviewer_id"],
            "image_name": human["image_name"] if "image_name" in human.keys() else None,
            "origin": human["origin"],
            "evaluation_id": human["evaluation_id"],
            "judge_type": judge["judge_type"],
            "judge_total": judge["total_score"],
            "human_total": sum(scores.values()),
            "judge_scores": {key: judge[key] for key in criteria},
            "human_scores": scores,
            "criterion_errors": criterion_errors,
            "mean_absolute_error": mae,
            "comments": human["comments"],
            "created_at": human["created_at"],
        }
        comparisons.append(comparison)
        for key, error in criterion_errors.items():
            if error >= 2:
                disagreements.append({
                    "summary_id": human["summary_id"],
                    "reviewer_id": human["reviewer_id"],
                    "criterion": key,
                    "judge_score": judge[key],
                    "human_score": scores[key],
                    "absolute_difference": error,
                    "comments": human["comments"],
                })

    by_source = {}
    for source in ("ollama", "external_llm", "deterministic_fallback"):
        rows = [r for r in latest_judges if r["judge_type"] == source]
        errors = [c["mean_absolute_error"] for c in comparisons if c["judge_type"] == source]
        by_source[source] = {
            "count": len(rows),
            "average_score": mean(r["total_score"] for r in rows) if rows else None,
            "criterion_averages": {k: mean(r[k] for r in rows) if rows else None for k in criteria},
            "mean_absolute_error": mean(errors) if errors else None,
            "comparison_count": len(errors),
        }
    reviewers = [c for c in comparisons if c["origin"] == "reviewer"]
    return {
        "classification": classification,
        "summary_quality": {
            "by_source": by_source,
            "count": len(latest_judges),
            "average_score": mean(judge_totals) if judge_totals else None,
            "criterion_averages": {
                key: mean(scores) if scores else None for key, scores in judge_scores.items()
            },
            "failures": judge_failures,
            "judge_types": judge_counts,
        },
        "human_validation": {
            "reviewer_count": len(reviewers),
            "reviewer_average": mean(c["human_total"] for c in reviewers) if reviewers else None,
            "count": len(human_rows),
            "average_score": mean(human_totals) if human_totals else None,
            "mean_absolute_error": mean(absolute_errors) if absolute_errors else None,
            "comparisons": comparisons,
            "disagreements": disagreements,
            "disagreement_threshold": 2,
        },
    }


@app.get("/api/evaluation/reviewer-report")
def reviewer_report():
    comparisons = evaluation_summary()["human_validation"]["comparisons"]
    records = [c for c in comparisons if c["origin"] == "reviewer" and c["evaluation_id"]]
    local = [c for c in records if c["judge_type"] == "ollama"]
    external = [c for c in records if c["judge_type"] == "external_llm"]
    return {
        "status": "evaluated" if records else "Not evaluated",
        "reviewer_submissions": len(records),
        "ollama_pairs": len(local),
        "human_ollama_mae": mean(c["mean_absolute_error"] for c in local) if local else None,
        "external_llm_pairs": len(external),
        "human_llm_mae": mean(c["mean_absolute_error"] for c in external) if external else None,
        "records": records,
    }


@app.get("/api/evaluation/classification")
def classification_report():
    db = get_db()
    row = db.execute(
        "SELECT payload FROM evaluation_runs WHERE run_type='classification' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    db.close()
    report_path = ROOT / "reports" / "classification_metrics.json"
    if report_path.exists():
        return json.loads(report_path.read_text(encoding="utf-8"))
    if row:
        return json.loads(row["payload"])
    raise HTTPException(404, "Classification evaluation has not been run.")


@app.get("/api/evaluation/report")
def download_evaluation_report():
    summary = evaluation_summary()
    payload = {
        **summary,
        "summary_evaluations": evaluated_summaries(),
        "human_validation_records": human_validation_records(),
    }
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="neuroscan-evaluation-report.json"'},
    )


@app.get("/api/evaluation/predictions.csv")
def download_test_predictions():
    predictions_path = ROOT / "reports" / "test_predictions.csv"
    if not predictions_path.exists():
        raise HTTPException(404, "Held-out prediction details are not available. Run classification evaluation.")
    return FileResponse(
        predictions_path,
        media_type="text/csv",
        filename="neuroscan-test-predictions.csv",
    )


@app.post("/api/evaluation/run-classification")
def run_classification():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evaluate.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=600,
    )
    if completed.returncode != 0:
        raise HTTPException(500, completed.stderr[-4000:])
    report_path = ROOT / "reports" / "classification_metrics.json"
    if not report_path.exists():
        raise HTTPException(500, "Classification evaluation did not create a report.")
    metrics = json.loads(report_path.read_text(encoding="utf-8"))
    db = get_db()
    db.execute(
        "INSERT INTO evaluation_runs (run_type,payload) VALUES ('classification',?)",
        (json.dumps(metrics),),
    )
    db.commit()
    db.close()
    return metrics


@app.post("/api/evaluation/run-summary-judge")
def run_summary_judge(summary_id: str | None = None):
    db = get_db()
    rows = db.execute("SELECT id,summary,predicted_class,confidence,probabilities FROM analyses WHERE summary IS NOT NULL AND (? IS NULL OR id=?) ORDER BY id", (summary_id, summary_id)).fetchall()
    if summary_id and not rows:
        db.close()
        raise HTTPException(404, "Summary not found.")
    failures = 0
    evaluated = 0
    for row in rows:
        reference = dict(row)
        summary = reference.pop("summary")
        reference["probabilities"] = json.loads(reference["probabilities"] or "{}")
        if reference["confidence"] is None or not reference["predicted_class"] or not reference["probabilities"]:
            result = judge_summary(summary)
        else:
            result = judge_summary(summary, reference)
        failure = result.pop("evaluation_failure", None)
        judge_type = result.pop("judge_type", "deterministic_fallback")
        if failure:
            failures += 1
        db.execute(
            """INSERT INTO summary_evaluations
            (summary_id,judge_type,accuracy,completeness,no_invented_findings,clarity,cautious_wording,total_score,issues,reasoning,evaluation_failure)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["id"], judge_type,
                result["accuracy"], result["completeness"], result["no_invented_findings"],
                result["clarity"], result["cautious_wording"], result["total_score"],
                json.dumps(result["issues"]), result["reasoning"], failure,
            ),
        )
        db.commit()
        evaluated += 1
    db.commit()
    db.close()
    return {"evaluated": evaluated, "failures": failures}



@app.post("/api/analyses/{analysis_id}/quality", response_model=quality.Report)
def assess_quality(analysis_id: str):
    with closing(get_db()) as db:
        row = db.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Analysis not found.")
        evidence = quality.evidence_for(row, HEATMAP_DIR)
        report = quality.evaluate(evidence)
        db.execute("INSERT INTO quality_assessments(analysis_id,evidence,report) VALUES (?,?,?)",
                   (analysis_id, json.dumps(evidence, sort_keys=True), report.model_dump_json()))
        db.commit()
        return report


@app.get("/api/analyses/{analysis_id}/quality", response_model=quality.Report | None)
def latest_quality(analysis_id: str):
    with closing(get_db()) as db:
        row = db.execute("SELECT report FROM quality_assessments WHERE analysis_id=? ORDER BY id DESC LIMIT 1",
                         (analysis_id,)).fetchone()
        return quality.Report.model_validate_json(row["report"]) if row else None

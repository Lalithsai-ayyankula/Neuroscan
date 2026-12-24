"""Verify one stored summary through the application's real judge and SQLite path."""
import argparse
import json
import os
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.db import get_db, init_db


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary-id", required=True)
    args = parser.parse_args()
    required = ("LLM_JUDGE_ENDPOINT", "LLM_JUDGE_API_KEY", "LLM_JUDGE_MODEL")
    ollama = os.getenv("LLM_JUDGE_PROVIDER", "").strip().lower() == "ollama"
    if ollama:
        required = ("OLLAMA_MODEL",)
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise SystemExit("Live judge unavailable. Missing " + ", ".join(missing))
    if not ollama and not os.environ["LLM_JUDGE_ENDPOINT"].startswith("https://"):
        raise SystemExit("Use an HTTPS chat completions endpoint.")

    from backend.app.main import run_summary_judge
    from backend.app.model import DISPLAY_CLASSES

    init_db()
    with closing(get_db()) as db:
        row = db.execute("SELECT * FROM analyses WHERE id=?", (args.summary_id,)).fetchone()
        if not row or not row["summary"]:
            raise SystemExit("No generated summary for that ID.")
        probs = json.loads(row["probabilities"] or "{}")
        if (set(probs) != set(DISPLAY_CLASSES.values())
                or max(probs, key=probs.get) != row["predicted_class"]
                or max(probs.values()) != row["confidence"]
                or abs(sum(probs.values()) - 1) > 1e-5):
            raise SystemExit("Incomplete or inconsistent model evidence.")
        previous = db.execute("SELECT coalesce(max(id),0) FROM summary_evaluations").fetchone()[0]
        run_summary_judge(args.summary_id)
        rows = db.execute("SELECT * FROM summary_evaluations WHERE summary_id=? AND id>?",
                          (args.summary_id, previous)).fetchall()
        if len(rows) != 1:
            raise SystemExit("Could not isolate a single new judgment.")
        result = rows[0]
        if result["judge_type"] != ("ollama" if ollama else "external_llm") or result["evaluation_failure"]:
            raise SystemExit("Live verification failed. Review the saved fallback record.")
        fields = ("id", "summary_id", "judge_type", "accuracy", "completeness",
                  "no_invented_findings", "clarity", "cautious_wording", "total_score")
        print(json.dumps({key: result[key] for key in fields}))


if __name__ == "__main__":
    main()

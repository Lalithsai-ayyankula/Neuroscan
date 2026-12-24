import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).resolve().parents[2] / "artifacts" / "neuroscan.db"


def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS quality_assessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id TEXT NOT NULL,
            evidence TEXT NOT NULL,
            report TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS qa_by_analysis ON quality_assessments(analysis_id, id);
        CREATE TABLE IF NOT EXISTS analyses (
            id TEXT PRIMARY KEY,
            image_name TEXT NOT NULL,
            image_path TEXT,
            heatmap_path TEXT,
            predicted_class TEXT,
            confidence REAL,
            probabilities TEXT,
            summary TEXT,
            review_status TEXT DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS human_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id TEXT NOT NULL,
            reviewer_id TEXT,
            decision TEXT,
            comments TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS summary_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            summary_id TEXT,
            judge_type TEXT,
            accuracy REAL,
            completeness REAL,
            no_invented_findings REAL,
            clarity REAL,
            cautious_wording REAL,
            total_score REAL,
            issues TEXT,
            reasoning TEXT,
            evaluation_failure TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS human_validation (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            summary_id TEXT,
            reviewer_id TEXT,
            accuracy REAL,
            completeness REAL,
            no_invented_finding REAL,
            clarity REAL,
            cautious_wording REAL,
            comments TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS evaluation_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_type TEXT,
            payload TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS model_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            checkpoint_path TEXT,
            metrics TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    if "evaluation_id" not in {row["name"] for row in db.execute("PRAGMA table_info(human_validation)")}:
        db.execute("ALTER TABLE human_validation ADD COLUMN evaluation_id INTEGER")
    if "origin" not in {row["name"] for row in db.execute("PRAGMA table_info(human_validation)")}:
        db.execute("ALTER TABLE human_validation ADD COLUMN origin TEXT DEFAULT 'unverified'")
    if "summary_source" not in {row["name"] for row in db.execute("PRAGMA table_info(analyses)")}:
        db.execute("ALTER TABLE analyses ADD COLUMN summary_source TEXT DEFAULT 'Original template'")
    db.commit()
    db.close()

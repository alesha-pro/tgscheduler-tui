import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

DB_PATH = Path("scheduler.db")


@dataclass
class Job:
    name: str
    template: str
    target_id: int
    cron_expr: str
    vars: dict = field(default_factory=dict)
    topic_id: Optional[int] = None
    end_date: Optional[str] = None   # ISO date: "YYYY-MM-DD" or None
    enabled: bool = True
    id: Optional[int] = None


@dataclass
class SendLog:
    sent_at: str       # ISO datetime
    job_name: str
    target_id: int
    topic_id: Optional[int]
    message: str
    id: Optional[int] = None


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    NOT NULL,
                template   TEXT    NOT NULL,
                target_id  INTEGER NOT NULL,
                topic_id   INTEGER,
                cron_expr  TEXT    NOT NULL,
                vars       TEXT    NOT NULL DEFAULT '{}',
                end_date   TEXT,
                enabled    INTEGER NOT NULL DEFAULT 1
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS send_log (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                sent_at    TEXT    NOT NULL,
                job_name   TEXT    NOT NULL,
                target_id  INTEGER NOT NULL,
                topic_id   INTEGER,
                message    TEXT    NOT NULL
            )
        """)
        # migrations
        try:
            conn.execute("ALTER TABLE jobs ADD COLUMN end_date TEXT")
        except sqlite3.OperationalError:
            pass


def log_send(job_name: str, target_id: int, topic_id: Optional[int], message: str) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO send_log (sent_at, job_name, target_id, topic_id, message) VALUES (?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), job_name, target_id, topic_id, message),
        )


def get_send_log(limit: int = 100) -> list[SendLog]:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM send_log ORDER BY sent_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            SendLog(
                id=r["id"], sent_at=r["sent_at"], job_name=r["job_name"],
                target_id=r["target_id"], topic_id=r["topic_id"], message=r["message"],
            )
            for r in rows
        ]


def _row_to_job(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        name=row["name"],
        template=row["template"],
        target_id=row["target_id"],
        topic_id=row["topic_id"],
        cron_expr=row["cron_expr"],
        vars=json.loads(row["vars"]),
        end_date=row["end_date"],
        enabled=bool(row["enabled"]),
    )


def get_jobs() -> list[Job]:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return [_row_to_job(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id")]


def get_job(job_id: int) -> Optional[Job]:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return _row_to_job(row) if row else None


def save_job(job: Job) -> int:
    with sqlite3.connect(DB_PATH) as conn:
        params = (
            job.name, job.template, job.target_id, job.topic_id,
            job.cron_expr, json.dumps(job.vars, ensure_ascii=False),
            job.end_date or None, int(job.enabled),
        )
        if job.id is None:
            cur = conn.execute(
                "INSERT INTO jobs (name, template, target_id, topic_id, cron_expr, vars, end_date, enabled)"
                " VALUES (?,?,?,?,?,?,?,?)",
                params,
            )
            return cur.lastrowid
        else:
            conn.execute(
                "UPDATE jobs SET name=?, template=?, target_id=?, topic_id=?,"
                " cron_expr=?, vars=?, end_date=?, enabled=? WHERE id=?",
                (*params, job.id),
            )
            return job.id


def delete_job(job_id: int) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))

"""One local SQLite file backs separate API and worker processes."""

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from briefing.contracts import Brief, RegistryResult, RunStage, RunView

LEASE_SECONDS = 180
MAX_ATTEMPTS = 2


def state_dir() -> Path:
    return Path(os.getenv("BRIEFING_STATE_DIR", ".briefing-state")).resolve()


class RunLimitReached(Exception):
    pass


@dataclass(frozen=True)
class Claim:
    id: str
    token: str
    checkpoint: str | None
    county_fips: str | None


class RunQueue:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, created REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    token TEXT, lease REAL, checkpoint TEXT, brief TEXT, county_fips TEXT, stage TEXT
                )
            """)

            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(runs)")}
            if "county_fips" not in columns:
                db.execute("ALTER TABLE runs ADD COLUMN county_fips TEXT")
            if "stage" not in columns:
                db.execute("ALTER TABLE runs ADD COLUMN stage TEXT")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, county_fips: str | None = None, request_id: str | None = None,
                *, hourly_limit: int | None = None) -> RunView | None:
        run_id = request_id or str(uuid4())
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT id, status, brief, stage, lease, county_fips FROM runs WHERE id = ?
            """, (run_id,)).fetchone()
            if row is not None:
                return self._view(row) if row["county_fips"] == county_fips else None
            now = time.time()
            if hourly_limit is not None:
                recent = db.execute("SELECT COUNT(*) FROM runs WHERE created > ?", (now - 3600,)).fetchone()[0]
                if recent >= hourly_limit:
                    raise RunLimitReached
            db.execute("INSERT INTO runs (id, created, county_fips) VALUES (?, ?, ?)", (run_id, now, county_fips))
        return RunView(id=run_id, status="queued")

    def read(self, run_id: str) -> RunView | None:
        with self.connection() as db:
            row = db.execute("SELECT id, status, brief, stage, lease FROM runs WHERE id = ?", (run_id,)).fetchone()
        return self._view(row)

    @staticmethod
    def _view(row: sqlite3.Row | None) -> RunView | None:
        if row is None:
            return None
        brief = Brief.model_validate_json(row["brief"]) if row["brief"] else None
        stage = row["stage"] if row["status"] == "running" and row["lease"] > time.time() else None
        return RunView(id=row["id"], status=row["status"], brief=brief, stage=stage)

    def claim(self) -> Claim | None:
        now = time.time()
        token = str(uuid4())
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                UPDATE runs SET status = 'failed', stage = NULL, token = NULL, lease = NULL
                WHERE status = 'running' AND lease <= ? AND attempts >= ?
            """, (now, MAX_ATTEMPTS))
            row = db.execute("""
                UPDATE runs
                SET status = 'running', stage = NULL, attempts = attempts + 1, token = ?, lease = ?
                WHERE id = (
                    SELECT id FROM runs WHERE status = 'queued'
                        OR (status = 'running' AND lease <= ?)
                    ORDER BY created LIMIT 1
                )
                RETURNING id, checkpoint, county_fips
            """, (token, now + LEASE_SECONDS, now)).fetchone()
        return Claim(row["id"], token, row["checkpoint"], row["county_fips"]) if row else None

    def record_stage(self, claim: Claim, stage: RunStage) -> bool:
        with self.connection() as db:
            cursor = db.execute("""
                UPDATE runs SET stage = ?
                WHERE id = ? AND token = ? AND status = 'running' AND lease > ?
            """, (stage, claim.id, claim.token, time.time()))
            return cursor.rowcount == 1

    def save_checkpoint(self, claim: Claim, value: str) -> bool:
        with self.connection() as db:
            cursor = db.execute("""
                UPDATE runs SET checkpoint = ?
                WHERE id = ? AND token = ? AND status = 'running' AND lease > ?
            """, (value, claim.id, claim.token, time.time()))
            return cursor.rowcount == 1

    def finish(self, claim: Claim, brief: Brief | None) -> bool:
        with self.connection() as db:
            cursor = db.execute("""
                UPDATE runs SET status = ?, brief = ?, stage = NULL, token = NULL, lease = NULL
                WHERE id = ? AND token = ? AND status = 'running' AND lease > ?
            """, (
                "completed" if brief else "failed", brief.model_dump_json(exclude={"sections"}) if brief else None,
                claim.id, claim.token, time.time(),
            ))
            return cursor.rowcount == 1

    def latest_live_registry(self) -> RegistryResult | None:
        with self.connection() as db:
            rows = db.execute("""
                SELECT checkpoint FROM runs WHERE status = 'completed'
                AND json_extract(checkpoint, '$.registry.mode') = 'live'
                AND json_array_length(checkpoint, '$.registry.trials') > 0
                ORDER BY json_extract(checkpoint, '$.registry.retrievedAt') DESC LIMIT 1
            """).fetchone()
        if rows is None:
            return None
        return RegistryResult.model_validate(json.loads(rows["checkpoint"])["registry"])

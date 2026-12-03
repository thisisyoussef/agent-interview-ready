"""One local SQLite file backs separate API and worker processes."""

import json
import os
import sqlite3
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from uuid import uuid4

from briefing.contracts import ASTHMA_SCOPE, Brief, ConditionScope, RegistryResult, RunStage, RunView

LEASE_SECONDS = 180
MAX_ATTEMPTS = 2

# Approximate generation budgets in workflow order. Provider retries can exceed them.
STAGE_ESTIMATES: dict[RunStage, int] = {
    "guidelines": 10,
    "prepare_trial_search": 20,
    "trial_search": 10,
    "community_burden": 5,
    "validate_brief": 5,
}


def estimate_seconds(stage: RunStage | None, elapsed: float, county_fips: str | None) -> int:
    remaining = 0
    for name, seconds in reversed(STAGE_ESTIMATES.items()):
        if name == "community_burden" and not county_fips:
            continue
        remaining += seconds
        if name == stage:
            return ceil(remaining - elapsed) if elapsed < seconds else 0
    return remaining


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
    scope: ConditionScope
    attempt: int
    age_seconds: float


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
                    token TEXT, lease REAL, checkpoint TEXT, brief TEXT, county_fips TEXT, scope TEXT, registry_key TEXT,
                    stage TEXT, stage_started REAL
                )
            """)

            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(runs)")}
            for column in ("county_fips", "scope", "registry_key", "stage"):
                if column not in columns:
                    db.execute(f"ALTER TABLE runs ADD COLUMN {column} TEXT")
            if "stage_started" not in columns:
                db.execute("ALTER TABLE runs ADD COLUMN stage_started REAL")
            db.execute("CREATE INDEX IF NOT EXISTS runs_registry_key ON runs(registry_key, status)")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, county_fips: str | None = None, scope: ConditionScope = ASTHMA_SCOPE, *,
                request_id: str | None = None, hourly_limit: int | None = None) -> RunView | None:
        run_id = request_id or str(uuid4())
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT id, status, brief, stage, lease, county_fips, stage_started, scope
                FROM runs WHERE id = ?
            """, (run_id,)).fetchone()
            if row is not None:
                if row["county_fips"] != county_fips or self._scope(row) != scope:
                    return None
                return self._view(row)
            now = time.time()
            if hourly_limit is not None:
                recent = db.execute("SELECT COUNT(*) FROM runs WHERE created > ?", (now - 3600,)).fetchone()[0]
                if recent >= hourly_limit:
                    raise RunLimitReached
            db.execute("""
                INSERT INTO runs (id, created, county_fips, scope, registry_key) VALUES (?, ?, ?, ?, ?)
            """, (run_id, now, county_fips, scope.model_dump_json(), scope.registry_key))
        return RunView(
            id=run_id, status="queued", estimatedSecondsRemaining=estimate_seconds(None, 0, county_fips),
        )

    def read(self, run_id: str, *, scope_visible: Callable[[ConditionScope], bool] | None = None) -> RunView | None:
        with self.connection() as db:
            row = db.execute("""
                SELECT id, status, brief, stage, lease, county_fips, stage_started, scope
                FROM runs WHERE id = ?
            """, (run_id,)).fetchone()
        if row is None or (scope_visible is not None and not scope_visible(self._scope(row))):
            return None
        run = self._view(row)
        if run.brief is not None and run.brief.scope != self._scope(row):
            return None
        return run

    @staticmethod
    def _scope(row: sqlite3.Row) -> ConditionScope:
        return ConditionScope.model_validate_json(row["scope"]) if row["scope"] else ASTHMA_SCOPE

    @staticmethod
    def _view(row: sqlite3.Row) -> RunView:
        brief = Brief.model_validate_json(row["brief"]) if row["brief"] else None
        now = time.time()
        stage = row["stage"] if row["status"] == "running" and row["lease"] > now else None
        estimate = None
        if row["status"] == "queued":
            estimate = estimate_seconds(None, 0, row["county_fips"])
        elif stage and row["stage_started"] is not None:
            estimate = estimate_seconds(stage, max(0, now - row["stage_started"]), row["county_fips"])
        return RunView(
            id=row["id"], status=row["status"], brief=brief, stage=stage, estimatedSecondsRemaining=estimate,
        )

    def claim(self) -> Claim | None:
        now = time.time()
        token = str(uuid4())
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                UPDATE runs SET status = 'failed', stage = NULL, stage_started = NULL, token = NULL, lease = NULL
                WHERE status = 'running' AND lease <= ? AND attempts >= ?
            """, (now, MAX_ATTEMPTS))
            row = db.execute("""
                UPDATE runs
                SET status = 'running', stage = NULL, stage_started = NULL, attempts = attempts + 1, token = ?, lease = ?
                WHERE id = (
                    SELECT id FROM runs WHERE status = 'queued'
                        OR (status = 'running' AND lease <= ?)
                    ORDER BY created LIMIT 1
                )
                RETURNING id, checkpoint, county_fips, scope, attempts, created
            """, (token, now + LEASE_SECONDS, now)).fetchone()
        if row is None:
            return None
        scope = self._scope(row)
        return Claim(
            row["id"], token, row["checkpoint"], row["county_fips"], scope, row["attempts"],
            max(0, now - row["created"]),
        )

    def record_stage(self, claim: Claim, stage: RunStage) -> bool:
        now = time.time()
        with self.connection() as db:
            cursor = db.execute("""
                UPDATE runs SET stage = ?, stage_started = ?
                WHERE id = ? AND token = ? AND status = 'running' AND lease > ?
            """, (stage, now, claim.id, claim.token, now))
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
                UPDATE runs SET status = ?, brief = ?, stage = NULL, stage_started = NULL, token = NULL, lease = NULL
                WHERE id = ? AND token = ? AND status = 'running' AND lease > ?
            """, (
                "completed" if brief else "failed", brief.model_dump_json(exclude={"sections"}) if brief else None,
                claim.id, claim.token, time.time(),
            ))
            return cursor.rowcount == 1

    def latest_live_registry(self, scope: ConditionScope = ASTHMA_SCOPE) -> RegistryResult | None:
        with self.connection() as db:
            rows = db.execute("""
                SELECT checkpoint FROM runs WHERE status = 'completed'
                AND (registry_key = ? OR (registry_key IS NULL AND ?))
                AND json_extract(checkpoint, '$.registry.mode') = 'live'
                AND json_array_length(checkpoint, '$.registry.trials') > 0
                ORDER BY json_extract(checkpoint, '$.registry.retrievedAt') DESC LIMIT 1
            """, (scope.registry_key, scope == ASTHMA_SCOPE)).fetchone()
        if rows is None:
            return None
        return RegistryResult.model_validate(json.loads(rows["checkpoint"])["registry"])

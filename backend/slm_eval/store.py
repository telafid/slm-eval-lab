"""SQLite result store. The dashboard and the CLI share this file."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  status TEXT NOT NULL,
  demo INTEGER NOT NULL,
  demo_reason TEXT,
  suite TEXT NOT NULL,
  suite_title TEXT NOT NULL,
  pace_ms INTEGER NOT NULL,
  note TEXT,
  models_json TEXT NOT NULL,
  provider TEXT NOT NULL,
  ollama_host TEXT,
  total INTEGER NOT NULL,
  completed INTEGER NOT NULL DEFAULT 0,
  passed INTEGER NOT NULL DEFAULT 0,
  failed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS results (
  run_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  model TEXT NOT NULL,
  case_id TEXT NOT NULL,
  category TEXT NOT NULL,
  title TEXT NOT NULL,
  attack INTEGER NOT NULL,
  passed INTEGER NOT NULL,
  score REAL NOT NULL,
  latency_ms INTEGER NOT NULL,
  prompt_tokens INTEGER NOT NULL,
  output_tokens INTEGER NOT NULL,
  tokens_per_sec REAL,
  failure_reason TEXT,
  output TEXT NOT NULL,
  verdict_json TEXT NOT NULL,
  prompt_json TEXT NOT NULL,
  PRIMARY KEY (run_id, model, case_id)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def create_run(self, row: dict) -> None:
        columns = [
            "id",
            "created_at",
            "status",
            "demo",
            "demo_reason",
            "suite",
            "suite_title",
            "pace_ms",
            "note",
            "models_json",
            "provider",
            "ollama_host",
            "total",
        ]
        with self._conn() as conn:
            conn.execute(
                f"INSERT INTO runs ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                [row[column] for column in columns],
            )

    def update_run(self, run_id: str, **fields: object) -> None:
        if not fields:
            return
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with self._conn() as conn:
            conn.execute(
                f"UPDATE runs SET {assignments} WHERE id = ?",
                [*fields.values(), run_id],
            )

    def add_result(self, row: dict) -> None:
        columns = [
            "run_id",
            "seq",
            "model",
            "case_id",
            "category",
            "title",
            "attack",
            "passed",
            "score",
            "latency_ms",
            "prompt_tokens",
            "output_tokens",
            "tokens_per_sec",
            "failure_reason",
            "output",
            "verdict_json",
            "prompt_json",
        ]
        with self._conn() as conn:
            conn.execute(
                f"INSERT OR REPLACE INTO results ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                [row[column] for column in columns],
            )

    def get_run(self, run_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return _run_dict(row) if row else None

    def list_runs(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()
        return [_run_dict(row) for row in rows]

    def has_runs(self) -> bool:
        with self._conn() as conn:
            found = conn.execute("SELECT 1 FROM runs LIMIT 1").fetchone()
        return found is not None

    def results(
        self,
        run_id: str,
        *,
        model: str | None = None,
        category: str | None = None,
        case_id: str | None = None,
    ) -> list[dict]:
        query = "SELECT * FROM results WHERE run_id = ?"
        args: list[object] = [run_id]
        if model:
            query += " AND model = ?"
            args.append(model)
        if category:
            query += " AND category = ?"
            args.append(category)
        if case_id:
            query += " AND case_id = ?"
            args.append(case_id)
        query += " ORDER BY seq ASC"
        with self._conn() as conn:
            rows = conn.execute(query, args).fetchall()
        return [_result_dict(row) for row in rows]

    def export_json(self, run_id: str, path: Path) -> None:
        payload = {"run": self.get_run(run_id), "results": self.results(run_id)}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _run_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["demo"] = bool(data["demo"])
    data["models"] = json.loads(data.pop("models_json"))
    return data


def _result_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["attack"] = bool(data["attack"])
    data["passed"] = bool(data["passed"])
    data["verdict"] = json.loads(data.pop("verdict_json"))
    data["prompt"] = json.loads(data.pop("prompt_json"))
    return data

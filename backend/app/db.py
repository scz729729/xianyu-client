"""SQLite operation log store under ~/.xianyu-client/."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

DATA_DIR = Path.home() / ".xianyu-client"
DB_PATH = DATA_DIR / "logs.db"

_lock = threading.Lock()


def ensure_data_dir() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def _connect() -> sqlite3.Connection:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS operation_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    action TEXT NOT NULL,
                    params_summary TEXT,
                    success INTEGER NOT NULL DEFAULT 0,
                    error TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_logs_created ON operation_logs(created_at DESC)"
            )
            conn.commit()
        finally:
            conn.close()


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def add_log(
    action: str,
    *,
    params_summary: str = "",
    success: bool = True,
    error: Optional[str] = None,
) -> int:
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO operation_logs (created_at, action, params_summary, success, error)
            VALUES (?, ?, ?, ?, ?)
            """,
            (now, action, params_summary, 1 if success else 0, error),
        )
        return int(cur.lastrowid)


def list_logs(
    *,
    page: int = 1,
    page_size: int = 50,
    action: Optional[str] = None,
) -> dict[str, Any]:
    page = max(1, page)
    page_size = min(200, max(1, page_size))
    offset = (page - 1) * page_size
    where = ""
    args: list[Any] = []
    if action:
        where = "WHERE action = ?"
        args.append(action)

    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM operation_logs {where}", args
        ).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT id, created_at, action, params_summary, success, error
            FROM operation_logs
            {where}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            [*args, page_size, offset],
        ).fetchall()

    items = [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "action": r["action"],
            "params_summary": r["params_summary"],
            "success": bool(r["success"]),
            "error": r["error"],
        }
        for r in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def summarize_params(params: dict[str, Any], *, max_len: int = 200) -> str:
    """Build a short, cookie-safe summary for the log table."""
    safe = {k: v for k, v in params.items() if "cookie" not in k.lower() and "token" not in k.lower()}
    text = json.dumps(safe, ensure_ascii=False, default=str)
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text

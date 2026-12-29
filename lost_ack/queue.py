"""A local tool that enqueues a build and remembers the receipt atomically."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Optional, Tuple


IDENTITIES = ("key", "operation")


def initialize(db: Path, *, identity: str = "key") -> None:
    """Choose the invariant at queue creation, never on a client request."""
    if identity not in IDENTITIES:
        raise ValueError("identity must be key or operation")
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript("""
            CREATE TABLE builds (
                id INTEGER PRIMARY KEY,
                operation TEXT NOT NULL,
                target TEXT NOT NULL
            );
            CREATE TABLE dedup (
                request_key TEXT PRIMARY KEY NOT NULL,
                build_id INTEGER NOT NULL REFERENCES builds(id)
            );
        """)
        if identity == "operation":
            conn.execute("CREATE UNIQUE INDEX one_build ON builds(operation)")


def enqueue(db: Path, operation: str, target: str, key: str,
            before_commit=None) -> str:
    """Return the same receipt on replay. The hook is for fault injection only."""
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("PRAGMA foreign_keys = ON")
        # Serialize the lookup with the write, including concurrent first calls.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""
            SELECT id, operation, target FROM dedup
            JOIN builds ON id = build_id WHERE request_key = ?
        """, (key,)).fetchone()
        if row:
            if row[1:] != (operation, target):
                raise ValueError("request key reused for a different intent")
            return f"r{row[0]}"
        cursor = conn.execute(
            "INSERT INTO builds(operation, target) VALUES (?, ?) ON CONFLICT DO NOTHING",
            (operation, target),
        )
        if cursor.rowcount:
            build_id = cursor.lastrowid
        else:
            # Only operation mode can conflict here. Reusing an operation ID
            # with a different target must never acknowledge a different build.
            build_id, original = conn.execute(
                "SELECT id, target FROM builds WHERE operation = ?", (operation,)
            ).fetchone()
            if original != target:
                raise ValueError("operation reused for a different target")
        # A fresh key is bound even if the build already existed.
        conn.execute("INSERT INTO dedup VALUES (?, ?)", (key, build_id))
        if before_commit is not None:
            before_commit()
        return f"r{build_id}"


def expire(db: Path, key: str) -> None:
    """Model a service dropping its replay record while preserving the build."""
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("DELETE FROM dedup WHERE request_key = ?", (key,))


def snapshot(db: Path, operation: str) -> Tuple[Tuple[str, str], ...]:
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute(
            "SELECT id, target FROM builds WHERE operation = ? ORDER BY id",
            (operation,),
        )
        return tuple((f"r{num}", target) for num, target in rows)


def lookup(db: Path, operation: str, target: str) -> Optional[str]:
    rows = snapshot(db, operation)
    if not rows:
        return None
    if len(rows) != 1 or rows[0][1] != target:
        raise ValueError("ambiguous or mismatched operation history")
    return rows[0][0]

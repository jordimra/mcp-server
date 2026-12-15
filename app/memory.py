from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


from . import BASE_DIR


def db_path() -> Path:
    raw = os.environ.get("MCP_DB_PATH", "").strip()
    if raw:
        return Path(raw)
    return BASE_DIR / "data" / "memory.db"


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS entities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            entity_type TEXT NOT NULL DEFAULT 'concept',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS relations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
            target_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
            relation_type TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(source_id, target_id, relation_type)
        );
        CREATE INDEX IF NOT EXISTS idx_observations_entity ON observations(entity_id);
        CREATE INDEX IF NOT EXISTS idx_relations_source ON relations(source_id);
        CREATE INDEX IF NOT EXISTS idx_relations_target ON relations(target_id);
        """)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_entity(name: str, entity_type: str = "concept", observations: list[str] | None = None) -> dict[str, Any]:
    name = name.strip()
    if not name:
        raise ValueError("name no puede estar vacío.")
    timestamp = now()
    with connect() as conn:
        conn.execute(
            "INSERT INTO entities(name, entity_type, created_at, updated_at) VALUES(?,?,?,?)",
            (name, entity_type.strip() or "concept", timestamp, timestamp),
        )
        entity_id = conn.execute("SELECT id FROM entities WHERE name = ?", (name,)).fetchone()["id"]
        for item in observations or []:
            item = item.strip()
            if item:
                conn.execute(
                    "INSERT INTO observations(entity_id, content, created_at) VALUES(?,?,?)",
                    (entity_id, item, timestamp),
                )
    return {"id": entity_id, "name": name, "entity_type": entity_type, "observations_added": len(observations or [])}


def add_observations(name: str, observations: list[str]) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute("SELECT id FROM entities WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise ValueError(f"No existe la entidad: {name}")
        timestamp = now()
        added = 0
        for item in observations:
            item = item.strip()
            if item:
                conn.execute(
                    "INSERT INTO observations(entity_id, content, created_at) VALUES(?,?,?)",
                    (row["id"], item, timestamp),
                )
                added += 1
        conn.execute("UPDATE entities SET updated_at=? WHERE id=?", (timestamp, row["id"]))
    return {"entity": name, "observations_added": added}


def create_relation(source: str, target: str, relation_type: str) -> dict[str, str]:
    with connect() as conn:
        src = conn.execute("SELECT id FROM entities WHERE name=?", (source,)).fetchone()
        dst = conn.execute("SELECT id FROM entities WHERE name=?", (target,)).fetchone()
        if src is None or dst is None:
            raise ValueError("Las dos entidades deben existir antes de crear una relación.")
        conn.execute(
            "INSERT OR IGNORE INTO relations(source_id,target_id,relation_type,created_at) VALUES(?,?,?,?)",
            (src["id"], dst["id"], relation_type.strip(), now()),
        )
    return {"source": source, "target": target, "relation_type": relation_type}


def search_memory(query: str, limit: int = 20) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 100))
    needle = f"%{query.strip()}%"
    with connect() as conn:
        rows = conn.execute("""
            SELECT DISTINCT e.id, e.name, e.entity_type, e.updated_at
            FROM entities e
            LEFT JOIN observations o ON o.entity_id=e.id
            WHERE e.name LIKE ? COLLATE NOCASE
               OR e.entity_type LIKE ? COLLATE NOCASE
               OR o.content LIKE ? COLLATE NOCASE
            ORDER BY e.updated_at DESC
            LIMIT ?
        """, (needle, needle, needle, limit)).fetchall()
    return [dict(row) for row in rows]


def open_entity(name: str) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM entities WHERE name=?", (name,)).fetchone()
        if row is None:
            raise ValueError(f"No existe la entidad: {name}")
        observations = conn.execute(
            "SELECT content, created_at FROM observations WHERE entity_id=? ORDER BY id",
            (row["id"],),
        ).fetchall()
        relations = conn.execute("""
            SELECT e.name AS related_entity, r.relation_type, 'outgoing' AS direction
            FROM relations r JOIN entities e ON e.id=r.target_id
            WHERE r.source_id=?
            UNION ALL
            SELECT e.name AS related_entity, r.relation_type, 'incoming' AS direction
            FROM relations r JOIN entities e ON e.id=r.source_id
            WHERE r.target_id=?
        """, (row["id"], row["id"])).fetchall()
    result = dict(row)
    result["observations"] = [dict(item) for item in observations]
    result["relations"] = [dict(item) for item in relations]
    return result


def delete_entity(name: str) -> dict[str, str]:
    with connect() as conn:
        cursor = conn.execute("DELETE FROM entities WHERE name=?", (name,))
        if cursor.rowcount == 0:
            raise ValueError(f"No existe la entidad: {name}")
    return {"deleted": name}

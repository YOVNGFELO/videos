"""Base de datos SQLite: estado único de toda la fábrica."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
PRAGMA journal_mode=WAL;

-- Archivos de entrada (originales propios, catálogo, referencias, recursos)
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY,
    sha256 TEXT UNIQUE NOT NULL,
    path TEXT NOT NULL,
    kind TEXT NOT NULL,              -- own | catalog | reference | asset_music | asset_sfx | asset_image | voice
    media_type TEXT NOT NULL,        -- video | audio | image
    license TEXT NOT NULL,           -- own | catalog | licensed | cc0 | ...
    license_note TEXT,               -- quién autoriza / dónde está la prueba
    artist TEXT,
    title TEXT,
    duration_s REAL, width INTEGER, height INTEGER, fps REAL, has_audio INTEGER,
    proxy_path TEXT, audio_path TEXT,
    status TEXT NOT NULL DEFAULT 'ingested',   -- ingested | analyzed | error
    analysis_json TEXT,
    ingested_at TEXT NOT NULL
);

-- Vídeos del canal (sincronizados desde YouTube)
CREATE TABLE IF NOT EXISTS channel_videos (
    video_id TEXT PRIMARY KEY,
    title TEXT, description TEXT, tags_json TEXT,
    published_at TEXT, duration_s REAL, is_short INTEGER,
    views INTEGER, likes INTEGER, comments INTEGER,
    format TEXT, topics_json TEXT,
    synced_at TEXT
);

-- Instantáneas de estadísticas (aprendizaje)
CREATE TABLE IF NOT EXISTS video_stats (
    id INTEGER PRIMARY KEY,
    video_id TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    age_hours REAL,
    views INTEGER, likes INTEGER, comments INTEGER,
    avg_view_duration_s REAL, avg_view_pct REAL, subs_gained INTEGER,
    UNIQUE(video_id, taken_at)
);

-- Elementos encontrados por la investigación diaria (siempre con URL de fuente)
CREATE TABLE IF NOT EXISTS research_items (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    source TEXT NOT NULL,            -- rss | youtube_search | competitor | vidiq
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    published_at TEXT,
    entities_json TEXT,
    metrics_json TEXT,
    relevance REAL,
    UNIQUE(url)
);

-- Ideas (20/día) y selección (10/día)
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    format TEXT NOT NULL,
    topic TEXT NOT NULL,
    angle TEXT,
    hook TEXT,
    entities_json TEXT,
    source_urls_json TEXT,
    material_json TEXT,
    score REAL,
    score_detail_json TEXT,
    selected INTEGER DEFAULT 0,
    fingerprint TEXT UNIQUE,         -- evita repetir la misma idea
    status TEXT DEFAULT 'proposed',  -- proposed | selected | scripted | produced | discarded
    created_at TEXT
);

-- Producciones (un Short por fila)
CREATE TABLE IF NOT EXISTS productions (
    id INTEGER PRIMARY KEY,
    idea_id INTEGER REFERENCES ideas(id),
    day TEXT NOT NULL,
    format TEXT NOT NULL,
    script_json TEXT,
    plan_json TEXT,
    source_ids_json TEXT,
    status TEXT NOT NULL DEFAULT 'planned',
      -- planned | rendering | rendered | in_review | approved | rejected | scheduled | published | error
    output_path TEXT,
    thumbnail_path TEXT,
    duration_s REAL,
    phash TEXT,
    title TEXT, description TEXT, tags_json TEXT, hashtags_json TEXT,
    checks_json TEXT,
    review_note TEXT,
    error TEXT,
    attempts INTEGER DEFAULT 0,
    created_at TEXT, updated_at TEXT
);

-- Publicaciones
CREATE TABLE IF NOT EXISTS publications (
    id INTEGER PRIMARY KEY,
    production_id INTEGER UNIQUE REFERENCES productions(id),
    video_id TEXT UNIQUE,
    privacy TEXT, publish_at TEXT,
    title_norm TEXT,
    uploaded_at TEXT,
    quota_units INTEGER,
    response_json TEXT
);

-- Registro de eventos y errores
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    level TEXT NOT NULL,
    module TEXT NOT NULL,
    ref TEXT,
    message TEXT NOT NULL,
    detail TEXT
);

-- Pesos aprendidos por dimensión (formato, entidad, duración, gancho, hora)
CREATE TABLE IF NOT EXISTS learned_weights (
    dimension TEXT NOT NULL,
    value TEXT NOT NULL,
    n INTEGER, mean REAL, score REAL, updated_at TEXT,
    PRIMARY KEY (dimension, value)
);

-- Uso de cuota de API por día
CREATE TABLE IF NOT EXISTS api_usage (
    day TEXT NOT NULL, api TEXT NOT NULL, units INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, api)
);

CREATE INDEX IF NOT EXISTS idx_prod_status ON productions(status);
CREATE INDEX IF NOT EXISTS idx_ideas_day ON ideas(day);
CREATE INDEX IF NOT EXISTS idx_events_at ON events(at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def q(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def exec(self, sql: str, params: tuple | dict = ()) -> int:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur.lastrowid

    def insert(self, table: str, row: dict[str, Any], or_ignore: bool = False) -> int:
        cols = ", ".join(row)
        ph = ", ".join("?" for _ in row)
        verb = "INSERT OR IGNORE" if or_ignore else "INSERT"
        vals = tuple(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                     for v in row.values())
        return self.exec(f"{verb} INTO {table} ({cols}) VALUES ({ph})", vals)

    def update(self, table: str, key: str, key_val: Any, fields: dict[str, Any]) -> None:
        if table == "productions":
            fields = {**fields, "updated_at": now_iso()}
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = tuple(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                     for v in fields.values())
        self.exec(f"UPDATE {table} SET {sets} WHERE {key}=?", vals + (key_val,))

    # ---- eventos ----
    def event(self, level: str, module: str, message: str, ref: str | None = None,
              detail: str | None = None) -> None:
        self.insert("events", {"at": now_iso(), "level": level, "module": module,
                               "ref": ref, "message": message, "detail": detail})

    def add_usage(self, day: str, api: str, units: int) -> None:
        self.exec("INSERT INTO api_usage(day, api, units) VALUES (?,?,?) "
                  "ON CONFLICT(day, api) DO UPDATE SET units = units + excluded.units",
                  (day, api, units))

    def usage(self, day: str, api: str) -> int:
        r = self.one("SELECT units FROM api_usage WHERE day=? AND api=?", (day, api))
        return int(r["units"]) if r else 0


def loads(v: str | None, default: Any = None) -> Any:
    if v is None:
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default

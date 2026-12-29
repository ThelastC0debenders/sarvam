import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from config import settings
from models import AudioResult, ExtractedLandmark, SessionCreate
from services.light import period, period_at

CACHE_TABLE = """
CREATE TABLE IF NOT EXISTS landmark_cache (
    building_name TEXT NOT NULL,
    pin_code TEXT NOT NULL,
    provider TEXT NOT NULL,
    light TEXT NOT NULL,
    cues TEXT NOT NULL,
    original_language TEXT NOT NULL,
    confidence REAL NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 0,
    cached_at TEXT NOT NULL,
    PRIMARY KEY (building_name, pin_code, provider, light)
);
"""
SCHEMA = CACHE_TABLE + """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    call_consent INTEGER NOT NULL DEFAULT 0,
    customer_language TEXT NOT NULL,
    rider_name TEXT NOT NULL,
    rider_language TEXT NOT NULL,
    raw_address TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'CREATED',
    pipeline_stage TEXT,
    transcript TEXT,
    trace TEXT NOT NULL DEFAULT '{}',
    confidence REAL,
    fallback_needed INTEGER NOT NULL DEFAULT 0,
    fallback_reason TEXT,
    current_cue_index INTEGER NOT NULL DEFAULT 0,
    repeat_count INTEGER NOT NULL DEFAULT 0,
    clarify_count INTEGER NOT NULL DEFAULT 0,
    call_duration_seconds INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS drivers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    language TEXT NOT NULL,
    online INTEGER NOT NULL DEFAULT 1
);
INSERT OR IGNORE INTO drivers (id,name,language,online) VALUES
    ('r1','Arun Kumar','ta-IN',1), ('r2','Meera S','en-IN',1),
    ('r3','Imran Ali','hi-IN',0), ('r4','Nila Raj','te-IN',1);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    state TEXT NOT NULL DEFAULT 'placed',
    rider TEXT REFERENCES drivers(id),
    session TEXT UNIQUE REFERENCES sessions(id),
    payload TEXT NOT NULL
);
DROP INDEX IF EXISTS one_job;
CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON deliveries(rider)
    WHERE state NOT IN ('delivered', 'failed', 'cancelled');
CREATE TABLE IF NOT EXISTS landmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    name TEXT NOT NULL,
    action TEXT NOT NULL,
    is_placeholder INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    english_text TEXT NOT NULL,
    text TEXT NOT NULL,
    language TEXT NOT NULL,
    audio TEXT NOT NULL,
    clarified INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audio_clips (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_landmarks_session ON landmarks(session_id);
CREATE INDEX IF NOT EXISTS idx_cues_session ON cues(session_id);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
"""

# Added after the first release. init_db adds any that an existing database lacks.
SESSION_COLUMNS = {
    "call_consent": "INTEGER NOT NULL DEFAULT 0",
    "building_name": "TEXT",
    "pin_code": "TEXT",
    "follow_up_question": "TEXT",
    "pushback_count": "INTEGER NOT NULL DEFAULT 0",
    "cache_hit": "INTEGER NOT NULL DEFAULT 0",
    "help_requested": "INTEGER NOT NULL DEFAULT 0",
    "noisy_recordings": "INTEGER NOT NULL DEFAULT 0",
    "light": "TEXT NOT NULL DEFAULT 'day'",
    "directions_started_at": "TEXT",
    "cues_ready_at": "TEXT",
}


def now() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(settings.database_file)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:  # commit on success, roll back on error
            yield connection
    finally:
        connection.close()


def tag_cached_routes(connection: sqlite3.Connection) -> None:
    """Rebuild a cache from before day and night were kept apart, using each saved time."""
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(landmark_cache)")}
    if "light" in columns:
        return
    rows = [dict(row) for row in connection.execute("SELECT * FROM landmark_cache")]
    connection.execute("DROP TABLE landmark_cache")
    connection.execute(CACHE_TABLE)
    for row in rows:
        row["light"] = period_at(datetime.fromisoformat(row["cached_at"]))
        connection.execute(
            f"INSERT INTO landmark_cache ({', '.join(row)}) "
            f"VALUES ({', '.join(f':{column}' for column in row)})",
            row,
        )


def init_db() -> None:
    with connect() as connection:
        connection.executescript(SCHEMA)
        # Python's sqlite3 does not open a transaction for DROP or CREATE by itself.
        connection.execute("BEGIN")
        tag_cached_routes(connection)
        existing = {row["name"] for row in connection.execute("PRAGMA table_info(sessions)")}
        for column, definition in SESSION_COLUMNS.items():
            if column not in existing:
                connection.execute(f"ALTER TABLE sessions ADD COLUMN {column} {definition}")
        # A pipeline cannot survive a server restart, so release sessions stuck mid-run.
        connection.execute(
            """
            UPDATE sessions SET revision = revision + 1, pipeline_stage = NULL,
                help_requested = 0,
                cache_hit = cache_hit AND EXISTS
                    (SELECT 1 FROM cues WHERE cues.session_id = sessions.id),
                status =
                CASE WHEN EXISTS (SELECT 1 FROM cues WHERE cues.session_id = sessions.id)
                THEN 'READY_FOR_RIDER' ELSE 'CREATED' END
            WHERE status IN ('CALLING_CUSTOMER', 'EXTRACTING_LANDMARKS', 'TRANSLATING_CUES')
            """
        )


def create_session(data: SessionCreate) -> str:
    with connect() as connection:
        return insert_session(connection, data)


def insert_session(connection: sqlite3.Connection, data: SessionCreate) -> str:
    session_id = str(uuid4())
    timestamp = now()
    row = data.model_dump(mode="json") | {
        "id": session_id,
        "light": period(),
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    columns = ", ".join(row)
    placeholders = ", ".join(f":{column}" for column in row)
    connection.execute(f"INSERT INTO sessions ({columns}) VALUES ({placeholders})", row)
    connection.execute(
        "INSERT INTO events (session_id,event_type,detail,created_at) VALUES (?,?,?,?)",
        (session_id, "SESSION_CREATED", json.dumps({"order_id": data.order_id}), timestamp),
    )
    return session_id


def update_session(session_id: str, **fields: Any) -> None:
    """Update columns by name. Callers pass literal keyword names, never user input."""
    if "trace" in fields:
        fields["trace"] = json.dumps(fields["trace"], ensure_ascii=False)
    assignments = "".join(f"{column} = :{column}, " for column in fields)
    with connect() as connection:
        connection.execute(
            f"UPDATE sessions SET {assignments} updated_at = :updated_at, "
            "revision = revision + 1 WHERE id = :id",
            fields | {"updated_at": now(), "id": session_id},
        )


def replace_cues(
    session_id: str,
    landmarks: list[ExtractedLandmark],
    translated_cues: list[str],
    audio: list[AudioResult],
) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM audio_clips WHERE session_id = ?", (session_id,))
        connection.execute("DELETE FROM landmarks WHERE session_id = ?", (session_id,))
        connection.execute("DELETE FROM cues WHERE session_id = ?", (session_id,))
        for position, (landmark, text, clip) in enumerate(
            zip(landmarks, translated_cues, audio, strict=True), start=1
        ):
            if clip.content:
                connection.execute(
                    "INSERT INTO audio_clips VALUES (?, ?, ?)",
                    (clip.audio_id, session_id, clip.content),
                )
            connection.execute(
                "INSERT INTO landmarks (session_id, position, name, action, is_placeholder) "
                "VALUES (?, ?, ?, ?, ?)",
                (session_id, position, landmark.name, landmark.action, landmark.is_placeholder),
            )
            connection.execute(
                "INSERT INTO cues (session_id, position, english_text, text, language, audio) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, position, landmark.cue, text, clip.language, clip.model_dump_json()),
            )


def save_audio(session_id: str, clip: AudioResult) -> None:
    with connect() as connection:
        connection.execute(
            "INSERT INTO audio_clips VALUES (?, ?, ?)", (clip.audio_id, session_id, clip.content)
        )


def get_audio(audio_id: str) -> bytes | None:
    with connect() as connection:
        row = connection.execute("SELECT content FROM audio_clips WHERE id = ?", (audio_id,)).fetchone()
        return row["content"] if row else None


def update_cue(cue_id: int, english_text: str, text: str, audio: AudioResult) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE cues SET english_text = ?, text = ?, audio = ?, clarified = 1 WHERE id = ?",
            (english_text, text, audio.model_dump_json(), cue_id),
        )


def log_event(session_id: str, event_type: str, detail: dict[str, Any] | None = None) -> None:
    with connect() as connection:
        connection.execute(
            "INSERT INTO events (session_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
            (session_id, event_type, json.dumps(detail or {}, ensure_ascii=False), now()),
        )


def get_cached_route(
    building_name: str, pin_code: str, provider: str, light: str
) -> dict[str, Any] | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM landmark_cache "
            "WHERE building_name = ? AND pin_code = ? AND provider = ? AND light = ?",
            (building_name, pin_code, provider, light),
        ).fetchone()
    return dict(row) | {"cues": json.loads(row["cues"])} if row else None


def save_cached_route(
    building_name: str,
    pin_code: str,
    provider: str,
    light: str,
    cues: list[dict[str, Any]],
    original_language: str,
    confidence: float,
) -> None:
    """Store a verified route. Newer directions replace the cues and keep the hit count."""
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO landmark_cache
                (building_name, pin_code, provider, light, cues, original_language, confidence,
                 cached_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (building_name, pin_code, provider, light) DO UPDATE SET
                cues = excluded.cues, original_language = excluded.original_language,
                confidence = excluded.confidence, cached_at = excluded.cached_at
            """,
            (
                building_name,
                pin_code,
                provider,
                light,
                json.dumps(cues, ensure_ascii=False),
                original_language,
                confidence,
                now(),
            ),
        )


def count_cache_hit(building_name: str, pin_code: str, provider: str, light: str) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE landmark_cache SET hit_count = hit_count + 1 "
            "WHERE building_name = ? AND pin_code = ? AND provider = ? AND light = ?",
            (building_name, pin_code, provider, light),
        )


def delete_cached_routes(building_name: str, pin_code: str, provider: str) -> None:
    """Delete the day and the night route."""
    with connect() as connection:
        connection.execute(
            "DELETE FROM landmark_cache "
            "WHERE building_name = ? AND pin_code = ? AND provider = ?",
            (building_name, pin_code, provider),
        )


def get_session(session_id: str) -> dict[str, Any] | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            return None

        def children(table: str, order: str) -> list[dict[str, Any]]:
            query = f"SELECT * FROM {table} WHERE session_id = ? ORDER BY {order}"
            return [dict(child) for child in connection.execute(query, (session_id,))]

        delivery = connection.execute(
            "SELECT id, json_extract(payload,'$.reuse') AS reuse, "
            "json_extract(payload,'$.pin') AS pin FROM deliveries WHERE session=?",
            (session_id,),
        ).fetchone()
        landmarks = children("landmarks", "position")
        cues = children("cues", "position")
        events = children("events", "id")

    for cue in cues:
        cue["audio"] = json.loads(cue["audio"])
    for event in events:
        event["detail"] = json.loads(event["detail"])
    return dict(row) | {
        "delivery_id": delivery["id"] if delivery else None,
        "reuse": bool(delivery["reuse"]) if delivery else True,
        "drop_pin": json.loads(delivery["pin"]) if delivery and delivery["pin"] else None,
        "trace": json.loads(row["trace"]),
        "landmarks": landmarks,
        "cues": cues,
        "events": events,
    }


def list_sessions() -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute("SELECT * FROM sessions ORDER BY created_at DESC")
        return [dict(row) for row in rows]


def get_metrics() -> dict[str, Any]:
    with connect() as connection:
        totals = connection.execute(
            """
            SELECT COUNT(*) AS total_sessions,
                   COALESCE(SUM(status = 'COMPLETED' AND EXISTS (
                       SELECT 1 FROM events e WHERE e.session_id=sessions.id
                       AND e.event_type='NAVIGATION_STARTED'
                   )), 0) AS deliveries_navigated,
                   COALESCE(SUM(repeat_count), 0) AS cue_repeat_count,
                   COALESCE(SUM(clarify_count), 0) AS clarify_count,
                   AVG(CASE WHEN status = 'COMPLETED' AND call_duration_seconds > 0
                       THEN MAX(0, ? - call_duration_seconds) END) AS avg_seconds_saved
            FROM sessions
            """,
            (settings.baseline_call_seconds,),
        ).fetchone()
        cues_played = connection.execute(
            "SELECT COUNT(*) FROM events WHERE event_type IN ('NAVIGATION_STARTED', 'CUE_ADVANCED')"
        ).fetchone()[0]
        pairs = connection.execute(
            """
            SELECT customer_language, rider_language, COUNT(*) AS count FROM sessions
            GROUP BY customer_language, rider_language ORDER BY count DESC
            """
        ).fetchall()

    language_pairs = [dict(pair) for pair in pairs]
    languages = {pair["customer_language"] for pair in language_pairs} | {
        pair["rider_language"] for pair in language_pairs
    }
    repeats = totals["cue_repeat_count"]
    return {
        "total_sessions": totals["total_sessions"],
        "deliveries_navigated": totals["deliveries_navigated"],
        "avg_minutes_saved": round((totals["avg_seconds_saved"] or 0) / 60, 1),
        "cue_repeat_count": repeats,
        "cue_repeat_rate": round(repeats / cues_played, 2) if cues_played else 0,
        "clarify_count": totals["clarify_count"],
        "languages_covered": sorted(languages),
        "language_pairs": language_pairs,
    }

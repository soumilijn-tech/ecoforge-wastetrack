"""SQLite data layer for ECOFORGE – WasteTrack."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, Iterator

import pandas as pd
from PIL import Image, UnidentifiedImageError

from config import (
    COLLECTION_STATUSES,
    DEPARTMENTS,
    DESTINATION_ALIASES,
    FINDING_SEVERITIES,
    MAX_SINGLE_WEIGHT_KG,
    RECOVERY_STREAMS,
    SUS_STATEMENTS,
    TASK_COMPLETION_OPTIONS,
    TASK_DIFFICULTY_OPTIONS,
    USABILITY_TASKS,
    V2_PRIORITIES,
    V2_STATUSES,
    WASTE_CATEGORIES,
    get_category_meta,
    get_db_path,
    get_high_batch_alert_kg,
    get_supervisor_pin,
    get_uploads_dir,
    normalize_department,
    normalize_storage_destination,
    normalize_waste_category,
)


def _resolve_db_path(db_path: Path | str | None = None) -> Path:
    path = Path(db_path) if db_path is not None else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Open a configured SQLite connection and commit or rollback safely."""
    resolved = _resolve_db_path(db_path)
    conn = sqlite3.connect(str(resolved), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
        except sqlite3.OperationalError:
            pass
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Create application tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS collection_points (
                qr_id TEXT PRIMARY KEY,
                mill_name TEXT NOT NULL,
                city TEXT NOT NULL,
                collection_point_name TEXT NOT NULL,
                department TEXT NOT NULL,
                production_stage TEXT NOT NULL,
                default_waste_category TEXT NOT NULL,
                default_storage_destination TEXT NOT NULL,
                is_demo INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS waste_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_code TEXT UNIQUE NOT NULL,
                client_tx_id TEXT UNIQUE NOT NULL,
                qr_id TEXT NOT NULL,
                mill_name TEXT NOT NULL,
                city TEXT NOT NULL,
                collection_point_name TEXT NOT NULL,
                department TEXT NOT NULL,
                production_stage TEXT NOT NULL,
                waste_category TEXT NOT NULL,
                recovery_stream TEXT NOT NULL DEFAULT '',
                measured_weight_kg REAL NOT NULL CHECK(measured_weight_kg > 0),
                collected_at TEXT NOT NULL,
                storage_destination TEXT NOT NULL,
                collection_status TEXT NOT NULL DEFAULT 'Collected',
                photo_path TEXT NOT NULL DEFAULT '',
                operator_name TEXT NOT NULL,
                shift TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                record_source TEXT NOT NULL DEFAULT 'LIVE_ENTRY',
                is_corrected INTEGER NOT NULL DEFAULT 0,
                is_deleted INTEGER NOT NULL DEFAULT 0,
                deleted_at TEXT NOT NULL DEFAULT '',
                deleted_by TEXT NOT NULL DEFAULT '',
                delete_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_waste_records_collected_at
                ON waste_records(collected_at DESC);
            CREATE INDEX IF NOT EXISTS idx_waste_records_department
                ON waste_records(department);
            CREATE INDEX IF NOT EXISTS idx_waste_records_category
                ON waste_records(waste_category);

            CREATE TABLE IF NOT EXISTS pending_sync_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_tx_id TEXT UNIQUE NOT NULL,
                payload_json TEXT NOT NULL,
                queued_at TEXT NOT NULL,
                sync_status TEXT NOT NULL DEFAULT 'PENDING',
                synced_at TEXT
            );

            CREATE TABLE IF NOT EXISTS audit_corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id INTEGER NOT NULL,
                record_code TEXT NOT NULL,
                action_type TEXT NOT NULL DEFAULT 'EDIT',
                supervisor_name TEXT NOT NULL,
                reason TEXT NOT NULL,
                old_category TEXT NOT NULL,
                new_category TEXT NOT NULL,
                old_weight_kg REAL NOT NULL,
                new_weight_kg REAL NOT NULL,
                old_storage_destination TEXT NOT NULL,
                new_storage_destination TEXT NOT NULL,
                old_recovery_stream TEXT NOT NULL DEFAULT '',
                new_recovery_stream TEXT NOT NULL DEFAULT '',
                old_collection_status TEXT NOT NULL DEFAULT '',
                new_collection_status TEXT NOT NULL DEFAULT '',
                corrected_at TEXT NOT NULL,
                FOREIGN KEY (record_id) REFERENCES waste_records(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS usability_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feedback_code TEXT UNIQUE NOT NULL,
                participant_id TEXT NOT NULL,
                participant_name TEXT NOT NULL DEFAULT '',
                testing_date TEXT NOT NULL,
                device_type TEXT NOT NULL DEFAULT 'Desktop',
                tasks_json TEXT NOT NULL,
                tasks_completed_count INTEGER NOT NULL DEFAULT 0,
                overall_experience INTEGER NOT NULL CHECK(overall_experience BETWEEN 1 AND 5),
                ease_of_navigation INTEGER NOT NULL CHECK(ease_of_navigation BETWEEN 1 AND 5),
                design_readability INTEGER NOT NULL CHECK(design_readability BETWEEN 1 AND 5),
                mobile_usability INTEGER NOT NULL CHECK(mobile_usability BETWEEN 1 AND 5),
                problems_encountered TEXT NOT NULL DEFAULT '',
                improvement_suggestions TEXT NOT NULL DEFAULT '',
                sus_answers_json TEXT NOT NULL,
                sus_score REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_usability_feedback_created_at
                ON usability_feedback(created_at DESC);

            CREATE TABLE IF NOT EXISTS usability_findings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                finding_code TEXT UNIQUE NOT NULL,
                workflow_section TEXT NOT NULL,
                severity TEXT NOT NULL CHECK(severity IN ('Critical', 'Major', 'Minor')),
                affected_count INTEGER NOT NULL CHECK(affected_count >= 1),
                linked_participants TEXT NOT NULL DEFAULT '',
                issue_description TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_improvement_plan (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_code TEXT UNIQUE NOT NULL,
                finding_code TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL CHECK(priority IN ('P1 - High', 'P2 - Medium', 'P3 - Low')),
                target_section TEXT NOT NULL,
                improvement_action TEXT NOT NULL,
                verification_metric TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Planned' CHECK(status IN ('Planned', 'In Progress', 'Verified')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        _ensure_schema_migrations(conn)


def _ensure_schema_migrations(conn: sqlite3.Connection) -> None:
    """Safely upgrade existing SQLite schemas without losing stored records."""
    wr_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(waste_records)").fetchall()
    }
    if "recovery_stream" not in wr_cols:
        conn.execute(
            "ALTER TABLE waste_records ADD COLUMN recovery_stream TEXT NOT NULL DEFAULT ''"
        )
    if "collection_status" not in wr_cols:
        conn.execute(
            "ALTER TABLE waste_records ADD COLUMN collection_status TEXT NOT NULL DEFAULT 'Collected'"
        )
    if "photo_path" not in wr_cols:
        conn.execute(
            "ALTER TABLE waste_records ADD COLUMN photo_path TEXT NOT NULL DEFAULT ''"
        )
    if "is_deleted" not in wr_cols:
        conn.execute(
            "ALTER TABLE waste_records ADD COLUMN is_deleted INTEGER NOT NULL DEFAULT 0"
        )
    for col in ["deleted_at", "deleted_by", "delete_reason"]:
        if col not in wr_cols:
            conn.execute(
                f"ALTER TABLE waste_records ADD COLUMN {col} TEXT NOT NULL DEFAULT ''"
            )

    ac_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(audit_corrections)").fetchall()
    }
    if "action_type" not in ac_cols:
        conn.execute(
            "ALTER TABLE audit_corrections ADD COLUMN action_type TEXT NOT NULL DEFAULT 'EDIT'"
        )
    for col in [
        "old_recovery_stream",
        "new_recovery_stream",
        "old_collection_status",
        "new_collection_status",
    ]:
        if col not in ac_cols:
            conn.execute(
                f"ALTER TABLE audit_corrections ADD COLUMN {col} TEXT NOT NULL DEFAULT ''"
            )

    # Normalize legacy category, department, and storage destination labels cleanly.
    for old_cat, new_cat in [
        ("Short Fibres", "Short Jute Fibres"),
        ("Fabric Cuttings", "Gunny Cuttings"),
        ("Rejected Products", "Dust and Fine Waste"),
    ]:
        conn.execute(
            "UPDATE waste_records SET waste_category = ? WHERE waste_category = ?",
            (new_cat, old_cat),
        )
    for old_dept, new_dept in [
        ("Preparing & Carding", "Fibre Preparation"),
        ("Batching & Selection", "Fibre Preparation"),
        ("Beaming & Winding", "Spinning"),
        ("Finishing & Inspection", "Cutting"),
    ]:
        conn.execute(
            "UPDATE waste_records SET department = ? WHERE department = ?",
            (new_dept, old_dept),
        )
    for old_dest, new_dest in DESTINATION_ALIASES.items():
        conn.execute(
            "UPDATE waste_records SET storage_destination = ? WHERE storage_destination = ?",
            (new_dest, old_dest),
        )
    conn.execute(
        "UPDATE waste_records SET notes = '[SAMPLE DEMONSTRATION DATA] Synthetic sample entry for system demonstration.' "
        "WHERE record_source = 'SAMPLE_DEMO' AND notes LIKE '%Assignment%'"
    )

    rows = conn.execute(
        "SELECT id, waste_category FROM waste_records WHERE recovery_stream IS NULL OR recovery_stream = ''"
    ).fetchall()
    for row in rows:
        stream = get_category_meta(row["waste_category"])["recovery_stream"]
        conn.execute(
            "UPDATE waste_records SET recovery_stream = ? WHERE id = ?",
            (stream, row["id"]),
        )


def upsert_collection_points(
    points: list[dict[str, Any]], db_path: Path | str | None = None
) -> None:
    """Insert or update collection point definitions."""
    with get_connection(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO collection_points (
                qr_id, mill_name, city, collection_point_name, department,
                production_stage, default_waste_category, default_storage_destination, is_demo
            ) VALUES (
                :qr_id, :mill_name, :city, :collection_point_name, :department,
                :production_stage, :default_waste_category, :default_storage_destination, :is_demo
            )
            ON CONFLICT(qr_id) DO UPDATE SET
                mill_name = excluded.mill_name,
                city = excluded.city,
                collection_point_name = excluded.collection_point_name,
                department = excluded.department,
                production_stage = excluded.production_stage,
                default_waste_category = excluded.default_waste_category,
                default_storage_destination = excluded.default_storage_destination,
                is_demo = excluded.is_demo;
            """,
            points,
        )


def list_collection_points(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return all registered collection points ordered by city and QR ID."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM collection_points ORDER BY city ASC, qr_id ASC"
        ).fetchall()
        return [dict(row) for row in rows]


def get_collection_point(
    qr_id: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Fetch a single collection point by its QR identifier."""
    cleaned = qr_id.strip().upper()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM collection_points WHERE UPPER(qr_id) = ?",
            (cleaned,),
        ).fetchone()
        return dict(row) if row else None


def save_photo_evidence(
    photo_bytes: bytes,
    original_filename: str = "evidence.jpg",
    uploads_dir: Path | str | None = None,
) -> tuple[bool, str]:
    """Validate and save an uploaded waste photo locally without storing machine-specific paths."""
    if not photo_bytes:
        return False, "Uploaded photo file is empty."
    try:
        with Image.open(BytesIO(photo_bytes)) as img:
            img.verify()
        with Image.open(BytesIO(photo_bytes)) as img2:
            fmt = (img2.format or "PNG").lower()
    except (UnidentifiedImageError, OSError, ValueError):
        return False, "Uploaded file is not a valid image (PNG/JPG/JPEG)."

    ext = "jpg" if fmt in ("jpeg", "jpg") else ("png" if fmt == "png" else Path(original_filename).suffix.lstrip(".").lower() or "png")
    target_dir = Path(uploads_dir) if uploads_dir is not None else get_uploads_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"photo_{uuid.uuid4().hex[:12]}.{ext}"
    (target_dir / filename).write_bytes(photo_bytes)
    return True, filename


def load_photo_bytes(
    photo_ref: str, uploads_dir: Path | str | None = None
) -> bytes | None:
    """Load saved waste photo evidence bytes cleanly from filename or relative path."""
    cleaned = (photo_ref or "").strip()
    if not cleaned:
        return None
    target_dir = Path(uploads_dir) if uploads_dir is not None else get_uploads_dir()
    candidate = target_dir / Path(cleaned).name
    if candidate.exists() and candidate.is_file():
        return candidate.read_bytes()
    direct = Path(cleaned)
    if direct.exists() and direct.is_file():
        return direct.read_bytes()
    return None


def validate_record_payload(record_data: dict[str, Any]) -> tuple[bool, str]:
    """Validate incoming waste measurement and metadata before persistence."""
    required = [
        "qr_id",
        "mill_name",
        "city",
        "collection_point_name",
        "department",
        "production_stage",
        "waste_category",
        "measured_weight_kg",
        "collected_at",
        "storage_destination",
        "operator_name",
        "shift",
    ]
    for field in required:
        val = record_data.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            return False, f"Missing required field: {field}"

    normalized_category = normalize_waste_category(str(record_data["waste_category"]))
    if normalized_category not in WASTE_CATEGORIES:
        return False, f"Unsupported waste category: {record_data['waste_category']}"

    stream = str(record_data.get("recovery_stream") or "").strip()
    if stream and stream not in RECOVERY_STREAMS:
        return False, f"Unsupported recovery stream: {stream}"

    status = str(record_data.get("collection_status") or "Collected").strip()
    if status not in COLLECTION_STATUSES:
        return False, f"Unsupported collection status: {status}"

    try:
        weight = float(record_data["measured_weight_kg"])
    except (TypeError, ValueError):
        return False, "Measured weight must be a valid number."

    if weight <= 0:
        return False, "Measured weight must be greater than 0 kg."
    if weight > MAX_SINGLE_WEIGHT_KG:
        return (
            False,
            f"Measured weight exceeds maximum single-entry limit ({MAX_SINGLE_WEIGHT_KG:.0f} kg).",
        )
    return True, "OK"


def _next_record_code(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM waste_records").fetchone()
    next_id = int(row["next_id"]) if row else 1
    suffix = uuid.uuid4().hex[:4].upper()
    return f"WT-{next_id:04d}-{suffix}"


def insert_waste_record(
    record_data: dict[str, Any], db_path: Path | str | None = None
) -> tuple[bool, str, dict[str, Any] | None]:
    """Insert a waste record idempotently using client_tx_id for duplicate prevention."""
    ok, msg = validate_record_payload(record_data)
    if not ok:
        return False, msg, None

    client_tx_id = str(record_data.get("client_tx_id") or uuid.uuid4())
    now_iso = datetime.now().isoformat(timespec="seconds")

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM waste_records WHERE client_tx_id = ?",
            (client_tx_id,),
        ).fetchone()
        if existing:
            return False, "DUPLICATE", dict(existing)

        record_code = record_data.get("record_code") or _next_record_code(conn)
        normalized_cat = normalize_waste_category(str(record_data["waste_category"]))
        normalized_dept = normalize_department(str(record_data["department"]))
        normalized_dest = normalize_storage_destination(str(record_data["storage_destination"]))
        rounded_weight = round(float(record_data["measured_weight_kg"]), 3)
        collected_at = str(record_data["collected_at"]).strip()
        qr_id = str(record_data["qr_id"]).strip()
        record_source = str(record_data.get("record_source") or "LIVE_ENTRY")

        if record_source != "SAMPLE_DEMO":
            content_dup = conn.execute(
                """
                SELECT * FROM waste_records
                WHERE is_deleted = 0
                  AND qr_id = ?
                  AND waste_category = ?
                  AND measured_weight_kg = ?
                  AND collected_at = ?
                """,
                (qr_id, normalized_cat, rounded_weight, collected_at),
            ).fetchone()
            if content_dup:
                return False, "DUPLICATE", dict(content_dup)

        recovery_stream = str(
            record_data.get("recovery_stream")
            or get_category_meta(normalized_cat)["recovery_stream"]
        ).strip()
        collection_status = str(
            record_data.get("collection_status") or "Collected"
        ).strip()
        payload = {
            "record_code": record_code,
            "client_tx_id": client_tx_id,
            "qr_id": qr_id,
            "mill_name": str(record_data["mill_name"]).strip(),
            "city": str(record_data["city"]).strip(),
            "collection_point_name": str(record_data["collection_point_name"]).strip(),
            "department": normalized_dept,
            "production_stage": str(record_data["production_stage"]).strip(),
            "waste_category": normalized_cat,
            "recovery_stream": recovery_stream,
            "measured_weight_kg": rounded_weight,
            "collected_at": collected_at,
            "storage_destination": normalized_dest,
            "collection_status": collection_status,
            "photo_path": str(record_data.get("photo_path") or "").strip(),
            "operator_name": str(record_data["operator_name"]).strip(),
            "shift": str(record_data["shift"]).strip(),
            "notes": str(record_data.get("notes") or "").strip(),
            "record_source": record_source,
            "is_corrected": 0,
            "is_deleted": 0,
            "created_at": now_iso,
            "updated_at": now_iso,
        }

        cur = conn.execute(
            """
            INSERT INTO waste_records (
                record_code, client_tx_id, qr_id, mill_name, city,
                collection_point_name, department, production_stage,
                waste_category, recovery_stream, measured_weight_kg, collected_at,
                storage_destination, collection_status, photo_path,
                operator_name, shift, notes,
                record_source, is_corrected, is_deleted, created_at, updated_at
            ) VALUES (
                :record_code, :client_tx_id, :qr_id, :mill_name, :city,
                :collection_point_name, :department, :production_stage,
                :waste_category, :recovery_stream, :measured_weight_kg, :collected_at,
                :storage_destination, :collection_status, :photo_path,
                :operator_name, :shift, :notes,
                :record_source, :is_corrected, :is_deleted, :created_at, :updated_at
            )
            """,
            payload,
        )
        created = conn.execute(
            "SELECT * FROM waste_records WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return True, "CREATED", dict(created) if created else payload


def enqueue_offline_record(
    record_data: dict[str, Any], db_path: Path | str | None = None
) -> tuple[bool, str]:
    """Queue a record in the simulated offline pending queue with duplicate prevention."""
    ok, msg = validate_record_payload(record_data)
    if not ok:
        return False, msg

    client_tx_id = str(record_data.get("client_tx_id") or uuid.uuid4())
    payload = dict(record_data)
    payload["client_tx_id"] = client_tx_id
    payload["measured_weight_kg"] = round(float(payload["measured_weight_kg"]), 2)
    queued_at = datetime.now().isoformat(timespec="seconds")

    with get_connection(db_path) as conn:
        already_saved = conn.execute(
            "SELECT 1 FROM waste_records WHERE client_tx_id = ?", (client_tx_id,)
        ).fetchone()
        if already_saved:
            return False, "Record with this transaction ID is already stored in SQLite."

        already_queued = conn.execute(
            "SELECT 1 FROM pending_sync_queue WHERE client_tx_id = ?", (client_tx_id,)
        ).fetchone()
        if already_queued:
            return False, "Record is already present in the simulated offline queue."

        conn.execute(
            """
            INSERT INTO pending_sync_queue (client_tx_id, payload_json, queued_at, sync_status)
            VALUES (?, ?, ?, 'PENDING')
            """,
            (client_tx_id, json.dumps(payload), queued_at),
        )
        return True, client_tx_id


def list_pending_sync(
    status_filter: str | None = "PENDING", db_path: Path | str | None = None
) -> list[dict[str, Any]]:
    """List records in the simulated pending sync queue."""
    with get_connection(db_path) as conn:
        if status_filter:
            rows = conn.execute(
                "SELECT * FROM pending_sync_queue WHERE sync_status = ? ORDER BY id ASC",
                (status_filter,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM pending_sync_queue ORDER BY id DESC"
            ).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item["payload_json"])
            results.append(item)
        return results


def sync_pending_records(db_path: Path | str | None = None) -> dict[str, int]:
    """Synchronize all PENDING offline-queued entries into waste_records with duplicate checks."""
    pending_items = list_pending_sync(status_filter="PENDING", db_path=db_path)
    synced = 0
    duplicates_prevented = 0
    failed = 0
    now_iso = datetime.now().isoformat(timespec="seconds")

    for item in pending_items:
        payload = dict(item["payload"])
        payload["record_source"] = "OFFLINE_SYNCED"
        payload["client_tx_id"] = item["client_tx_id"]

        created, status, _ = insert_waste_record(payload, db_path=db_path)
        if created:
            new_status = "SYNCED"
            synced += 1
        elif status == "DUPLICATE":
            new_status = "DUPLICATE_SKIPPED"
            duplicates_prevented += 1
        else:
            failed += 1
            continue

        with get_connection(db_path) as conn:
            conn.execute(
                """
                UPDATE pending_sync_queue
                SET sync_status = ?, synced_at = ?
                WHERE id = ?
                """,
                (new_status, now_iso, item["id"]),
            )

    remaining = len(list_pending_sync(status_filter="PENDING", db_path=db_path))
    return {
        "attempted": len(pending_items),
        "synced": synced,
        "duplicates_prevented": duplicates_prevented,
        "failed": failed,
        "remaining_pending": remaining,
    }


def clear_synced_queue_history(db_path: Path | str | None = None) -> int:
    """Remove completed sync queue log entries while preserving PENDING records."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM pending_sync_queue WHERE sync_status != 'PENDING'"
        )
        return int(cur.rowcount)


_SORT_ORDER_MAP = {
    "Newest First": "collected_at DESC, id DESC",
    "Oldest First": "collected_at ASC, id ASC",
    "Highest Weight (kg)": "measured_weight_kg DESC, id DESC",
    "Lowest Weight (kg)": "measured_weight_kg ASC, id ASC",
}


def fetch_waste_records(
    search_text: str = "",
    city: str = "All",
    department: str = "All",
    category: str = "All",
    source: str = "All",
    recovery_stream: str = "All",
    collection_status: str = "All",
    start_date: str | None = None,
    end_date: str | None = None,
    sort_by: str = "Newest First",
    include_deleted: bool = False,
    only_deleted: bool = False,
    db_path: Path | str | None = None,
) -> pd.DataFrame:
    """Query waste_records with optional search, multi-facet filters, and sorting."""
    clauses = ["1=1"]
    params: list[Any] = []

    if only_deleted:
        clauses.append("is_deleted = 1")
    elif not include_deleted:
        clauses.append("is_deleted = 0")

    if city and city != "All":
        clauses.append("city = ?")
        params.append(city)
    if department and department != "All":
        clauses.append("department = ?")
        params.append(normalize_department(department))
    if category and category != "All":
        clauses.append("waste_category = ?")
        params.append(normalize_waste_category(category))
    if source and source != "All":
        clauses.append("record_source = ?")
        params.append(source)
    if recovery_stream and recovery_stream != "All":
        clauses.append("recovery_stream = ?")
        params.append(recovery_stream)
    if collection_status and collection_status != "All":
        clauses.append("collection_status = ?")
        params.append(collection_status)
    if start_date:
        clauses.append("substr(collected_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("substr(collected_at, 1, 10) <= ?")
        params.append(end_date)
    if search_text and search_text.strip():
        like = f"%{search_text.strip()}%"
        clauses.append(
            "("
            "record_code LIKE ? OR qr_id LIKE ? OR mill_name LIKE ? OR "
            "collection_point_name LIKE ? OR department LIKE ? OR "
            "waste_category LIKE ? OR operator_name LIKE ? OR storage_destination LIKE ? OR "
            "recovery_stream LIKE ? OR collection_status LIKE ?"
            ")"
        )
        params.extend([like] * 10)

    order_sql = _SORT_ORDER_MAP.get(sort_by, _SORT_ORDER_MAP["Newest First"])
    query = f"SELECT * FROM waste_records WHERE {' AND '.join(clauses)} ORDER BY {order_sql}"
    with get_connection(db_path) as conn:
        return pd.read_sql_query(query, conn, params=params)


def get_record_by_id(
    record_id: int, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Fetch a single waste record by primary key ID."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM waste_records WHERE id = ?", (int(record_id),)
        ).fetchone()
        return dict(row) if row else None


def update_record_photo(
    record_id: int, photo_path: str, db_path: Path | str | None = None
) -> tuple[bool, str]:
    """Attach or update photo evidence path on an existing waste record."""
    cleaned = (photo_path or "").strip()
    if not cleaned:
        return False, "No photo file provided."
    now_iso = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE waste_records SET photo_path = ?, updated_at = ? WHERE id = ?",
            (cleaned, now_iso, int(record_id)),
        )
        if cur.rowcount == 0:
            return False, "Selected record was not found."
    return True, "Photo evidence attached to record."


def apply_authorised_correction(
    record_id: int,
    new_category: str,
    new_weight_kg: float,
    new_storage_destination: str,
    supervisor_name: str,
    reason: str,
    pin: str,
    new_recovery_stream: str | None = None,
    new_collection_status: str | None = None,
    db_path: Path | str | None = None,
) -> tuple[bool, str]:
    """Apply an authorised supervisor correction and record an audit trail entry."""
    expected_pin = get_supervisor_pin()
    if not expected_pin:
        return (
            False,
            "Supervisor PIN is not configured. Set ECOFORGE_SUPERVISOR_PIN in Streamlit Secrets or environment variables.",
        )
    if pin.strip() != expected_pin:
        return False, "Invalid supervisor authorisation PIN."
    if not supervisor_name.strip():
        return False, "Supervisor name is required."
    if len(reason.strip()) < 5:
        return False, "Please provide a brief reason (at least 5 characters) for the correction."

    normalized_category = normalize_waste_category(new_category)
    if normalized_category not in WASTE_CATEGORIES:
        return False, f"Invalid waste category: {new_category}"

    if new_recovery_stream and new_recovery_stream not in RECOVERY_STREAMS:
        return False, f"Invalid recovery stream: {new_recovery_stream}"
    if new_collection_status and new_collection_status not in COLLECTION_STATUSES:
        return False, f"Invalid collection status: {new_collection_status}"

    try:
        weight = round(float(new_weight_kg), 2)
    except (TypeError, ValueError):
        return False, "New weight must be a valid number."
    if weight <= 0 or weight > MAX_SINGLE_WEIGHT_KG:
        return False, f"Weight must be between 0.01 kg and {MAX_SINGLE_WEIGHT_KG:.0f} kg."

    now_iso = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM waste_records WHERE id = ?", (int(record_id),)
        ).fetchone()
        if not existing:
            return False, "Selected record was not found."

        resolved_stream = (
            new_recovery_stream
            or (
                get_category_meta(normalized_category)["recovery_stream"]
                if normalized_category != existing["waste_category"]
                else (existing["recovery_stream"] or get_category_meta(normalized_category)["recovery_stream"])
            )
        )
        resolved_status = new_collection_status or existing["collection_status"] or "Collected"

        conn.execute(
            """
            INSERT INTO audit_corrections (
                record_id, record_code, action_type, supervisor_name, reason,
                old_category, new_category,
                old_weight_kg, new_weight_kg,
                old_storage_destination, new_storage_destination,
                old_recovery_stream, new_recovery_stream,
                old_collection_status, new_collection_status,
                corrected_at
            ) VALUES (?, ?, 'EDIT', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                existing["id"],
                existing["record_code"],
                supervisor_name.strip(),
                reason.strip(),
                existing["waste_category"],
                normalized_category,
                float(existing["measured_weight_kg"]),
                weight,
                existing["storage_destination"],
                normalize_storage_destination(new_storage_destination),
                existing["recovery_stream"] or "",
                resolved_stream,
                existing["collection_status"] or "Collected",
                resolved_status,
                now_iso,
            ),
        )

        conn.execute(
            """
            UPDATE waste_records
            SET waste_category = ?,
                recovery_stream = ?,
                measured_weight_kg = ?,
                storage_destination = ?,
                collection_status = ?,
                is_corrected = 1,
                updated_at = ?
            WHERE id = ?
            """,
            (
                normalized_category,
                resolved_stream,
                weight,
                normalize_storage_destination(new_storage_destination),
                resolved_status,
                now_iso,
                existing["id"],
            ),
        )
        return True, f"Correction saved for {existing['record_code']} and logged in audit trail."


def soft_delete_waste_record(
    record_id: int,
    supervisor_name: str,
    reason: str,
    pin: str,
    db_path: Path | str | None = None,
) -> tuple[bool, str]:
    """Safely archive (soft-delete) a waste record while preserving full SQLite audit history."""
    expected_pin = get_supervisor_pin()
    if not expected_pin:
        return (
            False,
            "Supervisor PIN is not configured. Set ECOFORGE_SUPERVISOR_PIN in Streamlit Secrets or environment variables.",
        )
    if pin.strip() != expected_pin:
        return False, "Invalid supervisor authorisation PIN."
    if not supervisor_name.strip():
        return False, "Supervisor name is required."
    if len(reason.strip()) < 5:
        return False, "Please provide a brief reason (at least 5 characters) for deletion."

    now_iso = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM waste_records WHERE id = ?", (int(record_id),)
        ).fetchone()
        if not existing:
            return False, "Selected record was not found."
        if int(existing["is_deleted"] or 0) == 1:
            return False, f"Record {existing['record_code']} is already archived."

        conn.execute(
            """
            INSERT INTO audit_corrections (
                record_id, record_code, action_type, supervisor_name, reason,
                old_category, new_category,
                old_weight_kg, new_weight_kg,
                old_storage_destination, new_storage_destination,
                old_recovery_stream, new_recovery_stream,
                old_collection_status, new_collection_status,
                corrected_at
            ) VALUES (?, ?, 'DELETE', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                existing["id"],
                existing["record_code"],
                supervisor_name.strip(),
                reason.strip(),
                existing["waste_category"],
                existing["waste_category"],
                float(existing["measured_weight_kg"]),
                float(existing["measured_weight_kg"]),
                existing["storage_destination"],
                existing["storage_destination"],
                existing["recovery_stream"] or "",
                existing["recovery_stream"] or "",
                existing["collection_status"] or "Collected",
                "Archived (Deleted)",
                now_iso,
            ),
        )
        conn.execute(
            """
            UPDATE waste_records
            SET is_deleted = 1,
                deleted_at = ?,
                deleted_by = ?,
                delete_reason = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, supervisor_name.strip(), reason.strip(), now_iso, existing["id"]),
        )
        return True, f"Record {existing['record_code']} safely archived and logged in history."


def restore_waste_record(
    record_id: int,
    supervisor_name: str,
    reason: str,
    pin: str,
    db_path: Path | str | None = None,
) -> tuple[bool, str]:
    """Restore an archived (soft-deleted) record and record the restore event in audit history."""
    expected_pin = get_supervisor_pin()
    if not expected_pin:
        return (
            False,
            "Supervisor PIN is not configured. Set ECOFORGE_SUPERVISOR_PIN in Streamlit Secrets or environment variables.",
        )
    if pin.strip() != expected_pin:
        return False, "Invalid supervisor authorisation PIN."
    if not supervisor_name.strip():
        return False, "Supervisor name is required."
    if len(reason.strip()) < 5:
        return False, "Please provide a brief reason (at least 5 characters) for restoration."

    now_iso = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM waste_records WHERE id = ?", (int(record_id),)
        ).fetchone()
        if not existing:
            return False, "Selected record was not found."
        if int(existing["is_deleted"] or 0) == 0:
            return False, f"Record {existing['record_code']} is already active."

        conn.execute(
            """
            INSERT INTO audit_corrections (
                record_id, record_code, action_type, supervisor_name, reason,
                old_category, new_category,
                old_weight_kg, new_weight_kg,
                old_storage_destination, new_storage_destination,
                old_recovery_stream, new_recovery_stream,
                old_collection_status, new_collection_status,
                corrected_at
            ) VALUES (?, ?, 'RESTORE', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                existing["id"],
                existing["record_code"],
                supervisor_name.strip(),
                reason.strip(),
                existing["waste_category"],
                existing["waste_category"],
                float(existing["measured_weight_kg"]),
                float(existing["measured_weight_kg"]),
                existing["storage_destination"],
                existing["storage_destination"],
                existing["recovery_stream"] or "",
                existing["recovery_stream"] or "",
                "Archived (Deleted)",
                existing["collection_status"] or "Collected",
                now_iso,
            ),
        )
        conn.execute(
            """
            UPDATE waste_records
            SET is_deleted = 0,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, existing["id"]),
        )
        return True, f"Record {existing['record_code']} restored to active SQLite records."


def get_correction_history(
    record_id: int, db_path: Path | str | None = None
) -> list[dict[str, Any]]:
    """Return audit correction entries for a given record ID."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_corrections WHERE record_id = ? ORDER BY id DESC",
            (int(record_id),),
        ).fetchall()
        return [dict(row) for row in rows]


def get_all_correction_history(
    limit: int = 50, db_path: Path | str | None = None
) -> list[dict[str, Any]]:
    """Return recent audit correction entries across all records."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_corrections ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]


def compute_reuse_recycling_summary(df: pd.DataFrame) -> dict[str, Any]:
    """Compute Reusable, Recyclable, and Non-Reusable totals and percentages from actual records."""
    if df.empty:
        empty_stream_df = pd.DataFrame(
            [{"recovery_stream": s, "total_kg": 0.0, "entries": 0, "pct": 0.0} for s in RECOVERY_STREAMS]
        )
        return {
            "reusable_kg": 0.0,
            "reusable_pct": 0.0,
            "recyclable_kg": 0.0,
            "recyclable_pct": 0.0,
            "non_reusable_kg": 0.0,
            "non_reusable_pct": 0.0,
            "diversion_rate_pct": 0.0,
            "by_stream": empty_stream_df,
        }

    work = df.copy()
    work["measured_weight_kg"] = work["measured_weight_kg"].astype(float)
    if "recovery_stream" not in work.columns:
        work["recovery_stream"] = work["waste_category"].map(
            lambda c: get_category_meta(str(c))["recovery_stream"]
        )
    else:
        work["recovery_stream"] = work.apply(
            lambda r: r["recovery_stream"]
            if str(r["recovery_stream"]).strip() in RECOVERY_STREAMS
            else get_category_meta(str(r["waste_category"]))["recovery_stream"],
            axis=1,
        )

    total_kg = float(work["measured_weight_kg"].sum())
    grouped = work.groupby("recovery_stream", as_index=False).agg(
        total_kg=("measured_weight_kg", "sum"),
        entries=("id", "count"),
    )
    by_map = {str(r["recovery_stream"]): r for _, r in grouped.iterrows()}

    stream_rows = []
    for stream in RECOVERY_STREAMS:
        row = by_map.get(stream)
        kg = round(float(row["total_kg"]), 2) if row is not None else 0.0
        entries = int(row["entries"]) if row is not None else 0
        pct = round((kg / total_kg) * 100.0, 1) if total_kg > 0 else 0.0
        stream_rows.append(
            {"recovery_stream": stream, "total_kg": kg, "entries": entries, "pct": pct}
        )

    reusable_kg = stream_rows[0]["total_kg"]
    reusable_pct = stream_rows[0]["pct"]
    recyclable_kg = stream_rows[1]["total_kg"]
    recyclable_pct = stream_rows[1]["pct"]
    non_reusable_kg = stream_rows[2]["total_kg"]
    non_reusable_pct = stream_rows[2]["pct"]
    diversion_pct = (
        round(((reusable_kg + recyclable_kg) / total_kg) * 100.0, 1) if total_kg > 0 else 0.0
    )

    return {
        "reusable_kg": reusable_kg,
        "reusable_pct": reusable_pct,
        "recyclable_kg": recyclable_kg,
        "recyclable_pct": recyclable_pct,
        "non_reusable_kg": non_reusable_kg,
        "non_reusable_pct": non_reusable_pct,
        "diversion_rate_pct": diversion_pct,
        "by_stream": pd.DataFrame(stream_rows),
    }


def get_supervisor_alerts(
    db_path: Path | str | None = None,
    include_demo: bool = True,
    high_weight_threshold_kg: float | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Identify excessive waste alerts, incomplete records, and pending collections from SQLite."""
    threshold = (
        float(high_weight_threshold_kg)
        if high_weight_threshold_kg is not None
        else get_high_batch_alert_kg()
    )
    df = fetch_waste_records(start_date=start_date, end_date=end_date, db_path=db_path)
    if not include_demo and not df.empty:
        df = df[df["record_source"] != "SAMPLE_DEMO"].copy()

    pending_sync = list_pending_sync(status_filter="PENDING", db_path=db_path)
    points = list_collection_points(db_path=db_path)

    high_waste_alerts: list[dict[str, Any]] = []
    dept_spike_alerts: list[dict[str, Any]] = []
    pending_pickup_alerts: list[dict[str, Any]] = []
    incomplete_alerts: list[dict[str, Any]] = []
    stale_point_alerts: list[dict[str, Any]] = []

    if not df.empty:
        work = df.copy()
        work["date"] = work["collected_at"].str.slice(0, 10)
        work["measured_weight_kg"] = work["measured_weight_kg"].astype(float)

        # Daily department total alerts (>= 1.75x batch threshold)
        daily_dept_threshold = round(threshold * 1.75, 1)
        dept_daily = work.groupby(["date", "department"], as_index=False)[
            "measured_weight_kg"
        ].sum()
        for _, drow in dept_daily.iterrows():
            if float(drow["measured_weight_kg"]) >= daily_dept_threshold:
                dept_spike_alerts.append(
                    {
                        "date": str(drow["date"]),
                        "department": str(drow["department"]),
                        "total_kg": round(float(drow["measured_weight_kg"]), 2),
                        "daily_limit_kg": daily_dept_threshold,
                    }
                )

        for _, row in work.iterrows():
            weight = float(row["measured_weight_kg"])
            status = str(row.get("collection_status") or "Collected")
            photo = str(row.get("photo_path") or "").strip()
            notes = str(row.get("notes") or "").strip()
            operator = str(row.get("operator_name") or "").strip()

            if weight >= threshold:
                high_waste_alerts.append(
                    {
                        "record_code": row["record_code"],
                        "qr_id": row["qr_id"],
                        "department": row["department"],
                        "waste_category": row["waste_category"],
                        "measured_weight_kg": weight,
                        "collected_at": row["collected_at"],
                        "record_source": row["record_source"],
                    }
                )

            if status == "Pending Pickup":
                pending_pickup_alerts.append(
                    {
                        "record_code": row["record_code"],
                        "qr_id": row["qr_id"],
                        "mill_name": row["mill_name"],
                        "department": row["department"],
                        "waste_category": row["waste_category"],
                        "measured_weight_kg": weight,
                        "collected_at": row["collected_at"],
                        "record_source": row["record_source"],
                    }
                )

            missing_parts = []
            if status == "Needs Verification":
                missing_parts.append("Status: Needs Verification")
            if not operator:
                missing_parts.append("Missing Operator")
            if not notes:
                missing_parts.append("Missing Notes")
            if not photo and row["record_source"] != "SAMPLE_DEMO":
                missing_parts.append("No Photo Evidence")

            if missing_parts:
                incomplete_alerts.append(
                    {
                        "record_code": row["record_code"],
                        "qr_id": row["qr_id"],
                        "department": row["department"],
                        "collected_at": row["collected_at"],
                        "issues": ", ".join(missing_parts),
                        "record_source": row["record_source"],
                    }
                )

        # Check collection points with no activity in the last 48 hours.
        cutoff = (datetime.now() - timedelta(hours=48)).strftime("%Y-%m-%d %H:%M")
        recent_qr_ids = set(work.loc[work["collected_at"] >= cutoff, "qr_id"].astype(str))
        for pt in points:
            if pt["qr_id"] not in recent_qr_ids:
                stale_point_alerts.append(
                    {
                        "qr_id": pt["qr_id"],
                        "city": pt["city"],
                        "department": pt["department"],
                        "collection_point_name": pt["collection_point_name"],
                    }
                )
    else:
        for pt in points:
            stale_point_alerts.append(
                {
                    "qr_id": pt["qr_id"],
                    "city": pt["city"],
                    "department": pt["department"],
                    "collection_point_name": pt["collection_point_name"],
                }
            )

    total_alerts = (
        len(high_waste_alerts)
        + len(dept_spike_alerts)
        + len(pending_pickup_alerts)
        + len(pending_sync)
        + len(incomplete_alerts)
    )
    return {
        "threshold_kg": threshold,
        "high_waste_alerts": high_waste_alerts,
        "dept_spike_alerts": dept_spike_alerts,
        "pending_pickup_alerts": pending_pickup_alerts,
        "pending_offline_count": len(pending_sync),
        "incomplete_alerts": incomplete_alerts,
        "stale_point_alerts": stale_point_alerts,
        "total_alerts": total_alerts,
    }


def get_dashboard_summary(
    db_path: Path | str | None = None,
    include_demo: bool = True,
    high_weight_threshold_kg: float | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Compute aggregated KPIs, reuse/recycling, alerts, and breakdown DataFrames from SQLite."""
    df = fetch_waste_records(start_date=start_date, end_date=end_date, db_path=db_path)
    if not include_demo and not df.empty:
        df = df[df["record_source"] != "SAMPLE_DEMO"].copy()

    pending_count = len(list_pending_sync(status_filter="PENDING", db_path=db_path))
    points_count = len(list_collection_points(db_path=db_path))
    reuse_recycling = compute_reuse_recycling_summary(df)
    alerts = get_supervisor_alerts(
        db_path=db_path,
        include_demo=include_demo,
        high_weight_threshold_kg=high_weight_threshold_kg,
        start_date=start_date,
        end_date=end_date,
    )

    if df.empty:
        empty_dept = pd.DataFrame(
            [
                {
                    "department": d,
                    "total_kg": 0.0,
                    "recycled_kg": 0.0,
                    "reusable_kg": 0.0,
                    "non_reusable_kg": 0.0,
                    "recycling_pct": 0.0,
                    "diversion_pct": 0.0,
                    "entries": 0,
                    "share_pct": 0.0,
                }
                for d in DEPARTMENTS
            ]
        )
        return {
            "total_weight_kg": 0.0,
            "total_records": 0,
            "demo_weight_kg": 0.0,
            "demo_records": 0,
            "live_weight_kg": 0.0,
            "live_records": 0,
            "pending_sync_count": pending_count,
            "pending_pickup_count": 0,
            "pending_pickup_kg": 0.0,
            "collection_points_count": points_count,
            "top_category": "N/A",
            "reuse_recycling": reuse_recycling,
            "alerts": alerts,
            "by_department": empty_dept,
            "by_department_category": pd.DataFrame(
                columns=["department", "waste_category", "total_kg", "entries"]
            ),
            "by_category": pd.DataFrame(columns=["waste_category", "total_kg", "entries"]),
            "by_zone": pd.DataFrame(columns=["zone_name", "total_kg", "entries", "pct"]),
            "by_city": pd.DataFrame(columns=["city", "total_kg", "entries"]),
            "by_mill": pd.DataFrame(columns=["mill_name", "city", "total_kg", "entries"]),
            "daily_trend": pd.DataFrame(columns=["date", "total_kg", "entries"]),
            "recent_records": df,
        }

    df["measured_weight_kg"] = df["measured_weight_kg"].astype(float)
    df["date"] = df["collected_at"].str.slice(0, 10)
    df["zone_name"] = df["waste_category"].map(
        lambda c: get_category_meta(str(c))["zone_name"]
    )
    if "recovery_stream" not in df.columns:
        df["recovery_stream"] = df["waste_category"].map(
            lambda c: get_category_meta(str(c))["recovery_stream"]
        )

    demo_mask = df["record_source"] == "SAMPLE_DEMO"
    total_kg = round(float(df["measured_weight_kg"].sum()), 2)
    demo_kg = round(float(df.loc[demo_mask, "measured_weight_kg"].sum()), 2)
    live_kg = round(float(df.loc[~demo_mask, "measured_weight_kg"].sum()), 2)

    pending_mask = df["collection_status"] == "Pending Pickup"
    pending_pickup_count = int(pending_mask.sum())
    pending_pickup_kg = round(float(df.loc[pending_mask, "measured_weight_kg"].sum()), 2)

    dept_rows = []
    seen_depts = set()
    all_depts = [*DEPARTMENTS, *sorted(set(df["department"].astype(str)) - set(DEPARTMENTS))]
    for dept in all_depts:
        if dept in seen_depts:
            continue
        seen_depts.add(dept)
        sub = df[df["department"] == dept]
        kg = round(float(sub["measured_weight_kg"].sum()), 2)
        rec_kg = round(
            float(sub.loc[sub["recovery_stream"] == "Recyclable", "measured_weight_kg"].sum()),
            2,
        )
        reu_kg = round(
            float(sub.loc[sub["recovery_stream"] == "Reusable", "measured_weight_kg"].sum()),
            2,
        )
        non_kg = round(
            float(sub.loc[sub["recovery_stream"] == "Non-Reusable", "measured_weight_kg"].sum()),
            2,
        )
        entries = int(len(sub))
        share_pct = round((kg / total_kg) * 100.0, 1) if total_kg > 0 else 0.0
        recycling_pct = round((rec_kg / kg) * 100.0, 1) if kg > 0 else 0.0
        diversion_pct = round(((rec_kg + reu_kg) / kg) * 100.0, 1) if kg > 0 else 0.0
        dept_rows.append(
            {
                "department": dept,
                "total_kg": kg,
                "recycled_kg": rec_kg,
                "reusable_kg": reu_kg,
                "non_reusable_kg": non_kg,
                "recycling_pct": recycling_pct,
                "diversion_pct": diversion_pct,
                "entries": entries,
                "share_pct": share_pct,
            }
        )
    by_department = pd.DataFrame(dept_rows).sort_values("total_kg", ascending=False)

    by_department_category = (
        df.groupby(["department", "waste_category"], as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values(["department", "total_kg"], ascending=[True, False])
    )
    by_category = (
        df.groupby("waste_category", as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("total_kg", ascending=False)
    )
    zone_raw = (
        df.groupby("zone_name", as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("total_kg", ascending=False)
    )
    zone_raw["pct"] = zone_raw["total_kg"].map(
        lambda v: round((float(v) / total_kg) * 100.0, 1) if total_kg > 0 else 0.0
    )
    by_city = (
        df.groupby("city", as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("total_kg", ascending=False)
    )
    by_mill = (
        df.groupby(["mill_name", "city"], as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("total_kg", ascending=False)
    )
    daily_trend = (
        df.groupby("date", as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("date", ascending=True)
    )

    top_category = (
        str(by_category.iloc[0]["waste_category"]) if not by_category.empty else "N/A"
    )

    return {
        "total_weight_kg": total_kg,
        "total_records": int(len(df)),
        "demo_weight_kg": demo_kg,
        "demo_records": int(demo_mask.sum()),
        "live_weight_kg": live_kg,
        "live_records": int((~demo_mask).sum()),
        "pending_sync_count": pending_count,
        "pending_pickup_count": pending_pickup_count,
        "pending_pickup_kg": pending_pickup_kg,
        "collection_points_count": points_count,
        "top_category": top_category,
        "reuse_recycling": reuse_recycling,
        "alerts": alerts,
        "by_department": by_department,
        "by_department_category": by_department_category,
        "by_category": by_category,
        "by_zone": zone_raw,
        "by_city": by_city,
        "by_mill": by_mill,
        "daily_trend": daily_trend,
        "recent_records": df.head(10),
    }


def compute_sus_score(sus_answers: list[int] | tuple[int, ...]) -> float:
    """Calculate the standard Brooke (1996) System Usability Scale score (0-100)."""
    if len(sus_answers) != len(SUS_STATEMENTS):
        raise ValueError(f"Expected {len(SUS_STATEMENTS)} SUS answers, received {len(sus_answers)}.")
    total_contribution = 0
    for idx, raw_val in enumerate(sus_answers):
        if isinstance(raw_val, bool) or not isinstance(raw_val, int) or raw_val < 1 or raw_val > 5:
            raise ValueError(f"SUS item {idx + 1} score must be an integer between 1 and 5.")
        if (idx + 1) % 2 == 1:
            total_contribution += raw_val - 1
        else:
            total_contribution += 5 - raw_val
    return round(float(total_contribution) * 2.5, 1)


def interpret_sus_band(score: float) -> str:
    """Return an adjective interpretation band for a calculated SUS score."""
    if score >= 80.3:
        return "Excellent (Grade A)"
    if score >= 68.0:
        return "Good (Above Average)"
    if score >= 51.0:
        return "Needs Improvement"
    return "Poor"


def insert_usability_feedback(
    payload: dict[str, Any], db_path: Path | str | None = None
) -> tuple[bool, str, dict[str, Any] | None]:
    """Validate and save one real participant usability feedback evaluation into SQLite."""
    init_db(db_path)

    participant_id = str(payload.get("participant_id", "")).strip()
    if not participant_id:
        return False, "Participant ID is required (e.g., P1, P2, P3).", None

    participant_name = str(payload.get("participant_name", "")).strip()
    testing_date = str(payload.get("testing_date", "")).strip()
    if not testing_date:
        return False, "Date of testing is required.", None

    device_type = str(payload.get("device_type", "Desktop")).strip() or "Desktop"
    raw_tasks = payload.get("tasks") or []
    normalized_tasks: list[dict[str, Any]] = []
    task_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_tasks, dict):
        task_map = {str(k): v for k, v in raw_tasks.items() if isinstance(v, dict)}
    elif isinstance(raw_tasks, list):
        for item in raw_tasks:
            if isinstance(item, dict) and item.get("key"):
                task_map[str(item["key"])] = item

    completed_count = 0
    for t_meta in USABILITY_TASKS:
        t_key = t_meta["key"]
        entry = task_map.get(t_key, {})
        raw_comp = entry.get("completion")
        if raw_comp is None or not str(raw_comp).strip():
            return False, f"Please select completion status for '{t_meta['label']}'.", None
        completion = str(raw_comp).strip()
        if completion not in TASK_COMPLETION_OPTIONS:
            return False, f"Invalid completion status for '{t_meta['label']}'.", None
        raw_diff = entry.get("difficulty")
        if raw_diff is None or not str(raw_diff).strip():
            return False, f"Please select difficulty rating for '{t_meta['label']}'.", None
        difficulty = str(raw_diff).strip()
        if difficulty not in TASK_DIFFICULTY_OPTIONS:
            return False, f"Invalid difficulty rating for '{t_meta['label']}'.", None
        raw_time = entry.get("time_seconds")
        if raw_time is None or raw_time == "":
            return False, f"Please enter time taken (seconds) for '{t_meta['label']}'.", None
        try:
            time_sec = int(raw_time)
        except (TypeError, ValueError):
            return False, f"Time taken for '{t_meta['label']}' must be a non-negative integer.", None
        if time_sec < 0:
            return False, f"Time taken for '{t_meta['label']}' cannot be negative.", None
        comments = str(entry.get("comments", "")).strip()
        if completion in ("Completed", "Completed With Hint"):
            completed_count += 1
        normalized_tasks.append(
            {
                "key": t_key,
                "label": t_meta["label"],
                "completion": completion,
                "difficulty": difficulty,
                "time_seconds": time_sec,
                "comments": comments,
            }
        )

    rating_fields = [
        ("overall_experience", "Overall Experience"),
        ("ease_of_navigation", "Ease of Navigation"),
        ("design_readability", "Design and Readability"),
        ("mobile_usability", "Mobile Usability"),
    ]
    validated_ratings: dict[str, int] = {}
    for field_key, label in rating_fields:
        val = payload.get(field_key)
        if isinstance(val, bool) or not isinstance(val, int) or val < 1 or val > 5:
            return False, f"Please select a 1–5 rating for {label}.", None
        validated_ratings[field_key] = val

    raw_sus = payload.get("sus_answers") or []
    if len(raw_sus) != len(SUS_STATEMENTS) or any(v is None for v in raw_sus):
        return False, "Please answer all 10 System Usability Scale (SUS) questions (1–5).", None
    try:
        sus_answers = [int(v) for v in raw_sus]
        sus_score = compute_sus_score(sus_answers)
    except (TypeError, ValueError) as exc:
        return False, str(exc), None

    problems = str(payload.get("problems_encountered", "")).strip()
    suggestions = str(payload.get("improvement_suggestions", "")).strip()
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT feedback_code, participant_id FROM usability_feedback WHERE LOWER(participant_id) = LOWER(?)",
            (participant_id,),
        ).fetchone()
        if existing:
            return (
                False,
                f"Participant ID '{existing['participant_id']}' already exists ({existing['feedback_code']}). "
                "Enter a distinct Participant ID (e.g., P2, P3).",
                None,
            )

        max_id_row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS max_id FROM usability_feedback"
        ).fetchone()
        next_num = int(max_id_row["max_id"]) + 1
        feedback_code = f"UF-{next_num:04d}-{uuid.uuid4().hex[:4].upper()}"

        cur = conn.execute(
            """
            INSERT INTO usability_feedback (
                feedback_code, participant_id, participant_name, testing_date,
                device_type, tasks_json, tasks_completed_count,
                overall_experience, ease_of_navigation, design_readability,
                mobile_usability, problems_encountered, improvement_suggestions,
                sus_answers_json, sus_score, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                feedback_code,
                participant_id,
                participant_name,
                testing_date,
                device_type,
                json.dumps(normalized_tasks),
                completed_count,
                validated_ratings["overall_experience"],
                validated_ratings["ease_of_navigation"],
                validated_ratings["design_readability"],
                validated_ratings["mobile_usability"],
                problems,
                suggestions,
                json.dumps(sus_answers),
                sus_score,
                now_iso,
            ),
        )
        new_id = int(cur.lastrowid)
        created = conn.execute(
            "SELECT * FROM usability_feedback WHERE id = ?", (new_id,)
        ).fetchone()
        return True, "SAVED", dict(created) if created else None


def fetch_usability_feedback(db_path: Path | str | None = None) -> pd.DataFrame:
    """Return all real participant usability feedback records ordered newest first."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        df = pd.read_sql_query(
            "SELECT * FROM usability_feedback ORDER BY id DESC",
            conn,
        )
    return df


def get_usability_summary(db_path: Path | str | None = None) -> dict[str, Any]:
    """Compute real aggregate SUS, rating, and task-completion metrics from SQLite."""
    df = fetch_usability_feedback(db_path)
    task_cols = [
        "task_label",
        "completed",
        "completed_with_hint",
        "not_completed",
        "completion_rate_pct",
        "avg_time_seconds",
        "most_common_difficulty",
    ]
    if df.empty:
        empty_tasks = pd.DataFrame(
            [
                {
                    "task_label": t["label"],
                    "completed": 0,
                    "completed_with_hint": 0,
                    "not_completed": 0,
                    "completion_rate_pct": 0.0,
                    "avg_time_seconds": 0.0,
                    "most_common_difficulty": "N/A",
                }
                for t in USABILITY_TASKS
            ],
            columns=task_cols,
        )
        return {
            "total_participants": 0,
            "average_sus_score": 0.0,
            "min_sus_score": 0.0,
            "max_sus_score": 0.0,
            "sus_band": "No Data",
            "avg_overall_experience": 0.0,
            "avg_ease_of_navigation": 0.0,
            "avg_design_readability": 0.0,
            "avg_mobile_usability": 0.0,
            "overall_task_completion_pct": 0.0,
            "task_summary_df": empty_tasks,
            "common_problem_tasks": [],
            "issues_and_suggestions": [],
            "records_df": df,
        }

    total_p = int(len(df))
    avg_sus = round(float(df["sus_score"].mean()), 1)
    min_sus = round(float(df["sus_score"].min()), 1)
    max_sus = round(float(df["sus_score"].max()), 1)

    task_stats: dict[str, dict[str, Any]] = {
        t["key"]: {
            "task_label": t["label"],
            "completed": 0,
            "completed_with_hint": 0,
            "not_completed": 0,
            "times": [],
            "difficulties": [],
        }
        for t in USABILITY_TASKS
    }
    issues_and_suggestions: list[dict[str, str]] = []

    for _, row in df.iterrows():
        try:
            t_list = json.loads(str(row["tasks_json"]))
        except json.JSONDecodeError:
            t_list = []
        for item in t_list:
            k = str(item.get("key", ""))
            if k not in task_stats:
                continue
            status = str(item.get("completion", ""))
            if status == "Completed":
                task_stats[k]["completed"] += 1
            elif status == "Completed With Hint":
                task_stats[k]["completed_with_hint"] += 1
            else:
                task_stats[k]["not_completed"] += 1
            task_stats[k]["times"].append(int(item.get("time_seconds", 0)))
            diff = str(item.get("difficulty", "")).strip()
            if diff:
                task_stats[k]["difficulties"].append(diff)

        prob = str(row.get("problems_encountered", "") or "").strip()
        sugg = str(row.get("improvement_suggestions", "") or "").strip()
        if prob or sugg:
            issues_and_suggestions.append(
                {
                    "feedback_code": str(row["feedback_code"]),
                    "participant_id": str(row["participant_id"]),
                    "participant_name": str(row.get("participant_name", "") or ""),
                    "testing_date": str(row["testing_date"]),
                    "problems": prob,
                    "suggestions": sugg,
                }
            )

    summary_rows = []
    total_completed_tasks = 0
    for t in USABILITY_TASKS:
        st_data = task_stats[t["key"]]
        comp_total = st_data["completed"] + st_data["completed_with_hint"]
        total_completed_tasks += comp_total
        times = st_data["times"]
        avg_t = round(sum(times) / len(times), 1) if times else 0.0
        diffs = st_data["difficulties"]
        common_diff = max(set(diffs), key=diffs.count) if diffs else "N/A"
        summary_rows.append(
            {
                "task_label": st_data["task_label"],
                "completed": st_data["completed"],
                "completed_with_hint": st_data["completed_with_hint"],
                "not_completed": st_data["not_completed"],
                "completion_rate_pct": round((comp_total / total_p) * 100.0, 1),
                "avg_time_seconds": avg_t,
                "most_common_difficulty": common_diff,
            }
        )

    task_summary_df = pd.DataFrame(summary_rows, columns=task_cols)
    overall_comp_pct = round(
        (total_completed_tasks / (total_p * len(USABILITY_TASKS))) * 100.0, 1
    )

    common_problem_tasks: list[dict[str, Any]] = []
    for t in USABILITY_TASKS:
        st_data = task_stats[t["key"]]
        hint_cnt = int(st_data["completed_with_hint"])
        fail_cnt = int(st_data["not_completed"])
        hard_cnt = sum(1 for d in st_data["difficulties"] if d in ("Difficult", "Very Difficult"))
        friction_total = fail_cnt * 2 + hint_cnt + hard_cnt
        if friction_total > 0:
            common_problem_tasks.append(
                {
                    "task_label": st_data["task_label"],
                    "not_completed": fail_cnt,
                    "completed_with_hint": hint_cnt,
                    "difficult_count": hard_cnt,
                    "friction_score": friction_total,
                }
            )
    common_problem_tasks.sort(key=lambda item: item["friction_score"], reverse=True)

    return {
        "total_participants": total_p,
        "average_sus_score": avg_sus,
        "min_sus_score": min_sus,
        "max_sus_score": max_sus,
        "sus_band": interpret_sus_band(avg_sus),
        "avg_overall_experience": round(float(df["overall_experience"].mean()), 2),
        "avg_ease_of_navigation": round(float(df["ease_of_navigation"].mean()), 2),
        "avg_design_readability": round(float(df["design_readability"].mean()), 2),
        "avg_mobile_usability": round(float(df["mobile_usability"].mean()), 2),
        "overall_task_completion_pct": overall_comp_pct,
        "task_summary_df": task_summary_df,
        "common_problem_tasks": common_problem_tasks,
        "issues_and_suggestions": issues_and_suggestions,
        "records_df": df,
    }


def insert_usability_finding(
    payload: dict[str, Any], db_path: Path | str | None = None
) -> tuple[bool, str, dict[str, Any] | None]:
    """Validate and save a genuine usability finding with Critical/Major/Minor severity."""
    init_db(db_path)

    workflow_section = str(payload.get("workflow_section", "")).strip()
    severity = str(payload.get("severity", "")).strip()
    issue_desc = str(payload.get("issue_description", "")).strip()
    recommendation = str(payload.get("recommendation", "")).strip()
    linked_participants = str(payload.get("linked_participants", "")).strip()

    if not workflow_section:
        return False, "Please select the workflow section or screen.", None
    if severity not in FINDING_SEVERITIES:
        return False, "Severity must be Critical, Major, or Minor.", None
    try:
        affected_count = int(payload.get("affected_count", 0))
    except (TypeError, ValueError):
        return False, "Participants affected must be an integer >= 1.", None
    if affected_count < 1:
        return False, "Participants affected must be at least 1.", None
    if not issue_desc:
        return False, "Observed usability issue description is required.", None
    if not recommendation:
        return False, "Concrete improvement recommendation is required.", None

    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        dup = conn.execute(
            """
            SELECT finding_code FROM usability_findings
            WHERE LOWER(workflow_section) = LOWER(?) AND LOWER(issue_description) = LOWER(?)
            """,
            (workflow_section, issue_desc),
        ).fetchone()
        if dup:
            return False, f"Duplicate finding already logged ({dup['finding_code']}).", None

        max_id_row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS max_id FROM usability_findings"
        ).fetchone()
        next_num = int(max_id_row["max_id"]) + 1
        finding_code = f"UFND-{next_num:04d}-{uuid.uuid4().hex[:4].upper()}"
        cur = conn.execute(
            """
            INSERT INTO usability_findings (
                finding_code, workflow_section, severity, affected_count,
                linked_participants, issue_description, recommendation, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                finding_code,
                workflow_section,
                severity,
                affected_count,
                linked_participants,
                issue_desc,
                recommendation,
                now_iso,
            ),
        )
        created = conn.execute(
            "SELECT * FROM usability_findings WHERE id = ?", (int(cur.lastrowid),)
        ).fetchone()
        return True, "SAVED", dict(created) if created else None


def fetch_usability_findings(db_path: Path | str | None = None) -> pd.DataFrame:
    """Return logged usability findings ordered by severity (Critical -> Major -> Minor)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query(
            """
            SELECT * FROM usability_findings
            ORDER BY CASE severity WHEN 'Critical' THEN 1 WHEN 'Major' THEN 2 ELSE 3 END, id DESC
            """,
            conn,
        )


def get_usability_findings_counts(db_path: Path | str | None = None) -> dict[str, int]:
    """Return severity counts across logged usability findings."""
    df = fetch_usability_findings(db_path)
    if df.empty:
        return {"total": 0, "Critical": 0, "Major": 0, "Minor": 0}
    counts = df["severity"].value_counts().to_dict()
    return {
        "total": int(len(df)),
        "Critical": int(counts.get("Critical", 0)),
        "Major": int(counts.get("Major", 0)),
        "Minor": int(counts.get("Minor", 0)),
    }


def insert_v2_improvement(
    payload: dict[str, Any], db_path: Path | str | None = None
) -> tuple[bool, str, dict[str, Any] | None]:
    """Save a Version 2 improvement plan item grounded in submitted feedback or findings."""
    init_db(db_path)

    priority = str(payload.get("priority", "")).strip()
    target_section = str(payload.get("target_section", "")).strip()
    action = str(payload.get("improvement_action", "")).strip()
    metric = str(payload.get("verification_metric", "")).strip()
    finding_code = str(payload.get("finding_code", "")).strip()
    status = str(payload.get("status", "Planned")).strip() or "Planned"

    if priority not in V2_PRIORITIES:
        return False, "Please select a valid Version 2 priority level.", None
    if not target_section:
        return False, "Target workflow section or file is required.", None
    if not action:
        return False, "Planned Version 2 improvement description is required.", None
    if not metric:
        return False, "Verification metric or target outcome is required.", None
    if status not in V2_STATUSES:
        return False, "Invalid Version 2 plan status.", None

    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        max_id_row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS max_id FROM v2_improvement_plan"
        ).fetchone()
        next_num = int(max_id_row["max_id"]) + 1
        plan_code = f"V2-{next_num:04d}-{uuid.uuid4().hex[:4].upper()}"
        cur = conn.execute(
            """
            INSERT INTO v2_improvement_plan (
                plan_code, finding_code, priority, target_section,
                improvement_action, verification_metric, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan_code,
                finding_code,
                priority,
                target_section,
                action,
                metric,
                status,
                now_iso,
                now_iso,
            ),
        )
        created = conn.execute(
            "SELECT * FROM v2_improvement_plan WHERE id = ?", (int(cur.lastrowid),)
        ).fetchone()
        return True, "SAVED", dict(created) if created else None


def update_v2_improvement_status(
    plan_id: int, new_status: str, db_path: Path | str | None = None
) -> tuple[bool, str]:
    """Update status (Planned / In Progress / Verified) for an existing Version 2 plan item."""
    if new_status not in V2_STATUSES:
        return False, "Invalid Version 2 status."
    init_db(db_path)
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE v2_improvement_plan SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, now_iso, int(plan_id)),
        )
        if cur.rowcount == 0:
            return False, "Version 2 item not found."
        return True, f"Updated status to {new_status}."


def fetch_v2_improvements(db_path: Path | str | None = None) -> pd.DataFrame:
    """Return Version 2 improvement roadmap items ordered by Priority (P1 -> P2 -> P3)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query(
            """
            SELECT * FROM v2_improvement_plan
            ORDER BY CASE priority WHEN 'P1 - High' THEN 1 WHEN 'P2 - Medium' THEN 2 ELSE 3 END, id DESC
            """,
            conn,
        )

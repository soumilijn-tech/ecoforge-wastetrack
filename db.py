"""SQLite data layer for ECOFORGE – WasteTrack."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from config import (
    MAX_SINGLE_WEIGHT_KG,
    WASTE_CATEGORIES,
    get_db_path,
    get_supervisor_pin,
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
                measured_weight_kg REAL NOT NULL CHECK(measured_weight_kg > 0),
                collected_at TEXT NOT NULL,
                storage_destination TEXT NOT NULL,
                operator_name TEXT NOT NULL,
                shift TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                record_source TEXT NOT NULL DEFAULT 'LIVE_ENTRY',
                is_corrected INTEGER NOT NULL DEFAULT 0,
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
                supervisor_name TEXT NOT NULL,
                reason TEXT NOT NULL,
                old_category TEXT NOT NULL,
                new_category TEXT NOT NULL,
                old_weight_kg REAL NOT NULL,
                new_weight_kg REAL NOT NULL,
                old_storage_destination TEXT NOT NULL,
                new_storage_destination TEXT NOT NULL,
                corrected_at TEXT NOT NULL,
                FOREIGN KEY (record_id) REFERENCES waste_records(id) ON DELETE CASCADE
            );
            """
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

    if record_data["waste_category"] not in WASTE_CATEGORIES:
        return False, f"Unsupported waste category: {record_data['waste_category']}"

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
        payload = {
            "record_code": record_code,
            "client_tx_id": client_tx_id,
            "qr_id": str(record_data["qr_id"]).strip(),
            "mill_name": str(record_data["mill_name"]).strip(),
            "city": str(record_data["city"]).strip(),
            "collection_point_name": str(record_data["collection_point_name"]).strip(),
            "department": str(record_data["department"]).strip(),
            "production_stage": str(record_data["production_stage"]).strip(),
            "waste_category": str(record_data["waste_category"]).strip(),
            "measured_weight_kg": round(float(record_data["measured_weight_kg"]), 2),
            "collected_at": str(record_data["collected_at"]).strip(),
            "storage_destination": str(record_data["storage_destination"]).strip(),
            "operator_name": str(record_data["operator_name"]).strip(),
            "shift": str(record_data["shift"]).strip(),
            "notes": str(record_data.get("notes") or "").strip(),
            "record_source": str(record_data.get("record_source") or "LIVE_ENTRY"),
            "is_corrected": 0,
            "created_at": now_iso,
            "updated_at": now_iso,
        }

        cur = conn.execute(
            """
            INSERT INTO waste_records (
                record_code, client_tx_id, qr_id, mill_name, city,
                collection_point_name, department, production_stage,
                waste_category, measured_weight_kg, collected_at,
                storage_destination, operator_name, shift, notes,
                record_source, is_corrected, created_at, updated_at
            ) VALUES (
                :record_code, :client_tx_id, :qr_id, :mill_name, :city,
                :collection_point_name, :department, :production_stage,
                :waste_category, :measured_weight_kg, :collected_at,
                :storage_destination, :operator_name, :shift, :notes,
                :record_source, :is_corrected, :created_at, :updated_at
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


def fetch_waste_records(
    search_text: str = "",
    city: str = "All",
    department: str = "All",
    category: str = "All",
    source: str = "All",
    start_date: str | None = None,
    end_date: str | None = None,
    db_path: Path | str | None = None,
) -> pd.DataFrame:
    """Query waste_records with optional search and multi-facet filters."""
    clauses = ["1=1"]
    params: list[Any] = []

    if city and city != "All":
        clauses.append("city = ?")
        params.append(city)
    if department and department != "All":
        clauses.append("department = ?")
        params.append(department)
    if category and category != "All":
        clauses.append("waste_category = ?")
        params.append(category)
    if source and source != "All":
        clauses.append("record_source = ?")
        params.append(source)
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
            "waste_category LIKE ? OR operator_name LIKE ? OR storage_destination LIKE ?"
            ")"
        )
        params.extend([like] * 8)

    query = f"SELECT * FROM waste_records WHERE {' AND '.join(clauses)} ORDER BY collected_at DESC, id DESC"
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


def apply_authorised_correction(
    record_id: int,
    new_category: str,
    new_weight_kg: float,
    new_storage_destination: str,
    supervisor_name: str,
    reason: str,
    pin: str,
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
    if new_category not in WASTE_CATEGORIES:
        return False, f"Invalid waste category: {new_category}"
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

        conn.execute(
            """
            INSERT INTO audit_corrections (
                record_id, record_code, supervisor_name, reason,
                old_category, new_category,
                old_weight_kg, new_weight_kg,
                old_storage_destination, new_storage_destination,
                corrected_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                existing["id"],
                existing["record_code"],
                supervisor_name.strip(),
                reason.strip(),
                existing["waste_category"],
                new_category,
                float(existing["measured_weight_kg"]),
                weight,
                existing["storage_destination"],
                new_storage_destination.strip(),
                now_iso,
            ),
        )

        conn.execute(
            """
            UPDATE waste_records
            SET waste_category = ?,
                measured_weight_kg = ?,
                storage_destination = ?,
                is_corrected = 1,
                updated_at = ?
            WHERE id = ?
            """,
            (new_category, weight, new_storage_destination.strip(), now_iso, existing["id"]),
        )
        return True, f"Correction saved for {existing['record_code']} and logged in audit trail."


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


def get_dashboard_summary(
    db_path: Path | str | None = None, include_demo: bool = True
) -> dict[str, Any]:
    """Compute aggregated KPIs and breakdown DataFrames from SQLite records."""
    df = fetch_waste_records(db_path=db_path)
    if not include_demo and not df.empty:
        df = df[df["record_source"] != "SAMPLE_DEMO"].copy()

    pending_count = len(list_pending_sync(status_filter="PENDING", db_path=db_path))
    points_count = len(list_collection_points(db_path=db_path))

    if df.empty:
        return {
            "total_weight_kg": 0.0,
            "total_records": 0,
            "demo_weight_kg": 0.0,
            "demo_records": 0,
            "live_weight_kg": 0.0,
            "live_records": 0,
            "pending_sync_count": pending_count,
            "collection_points_count": points_count,
            "top_category": "N/A",
            "by_department": pd.DataFrame(columns=["department", "total_kg", "entries"]),
            "by_category": pd.DataFrame(columns=["waste_category", "total_kg", "entries"]),
            "by_city": pd.DataFrame(columns=["city", "total_kg", "entries"]),
            "by_mill": pd.DataFrame(columns=["mill_name", "city", "total_kg", "entries"]),
            "daily_trend": pd.DataFrame(columns=["date", "total_kg", "entries"]),
            "recent_records": df,
        }

    df["measured_weight_kg"] = df["measured_weight_kg"].astype(float)
    df["date"] = df["collected_at"].str.slice(0, 10)

    demo_mask = df["record_source"] == "SAMPLE_DEMO"
    total_kg = round(float(df["measured_weight_kg"].sum()), 2)
    demo_kg = round(float(df.loc[demo_mask, "measured_weight_kg"].sum()), 2)
    live_kg = round(float(df.loc[~demo_mask, "measured_weight_kg"].sum()), 2)

    by_department = (
        df.groupby("department", as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("total_kg", ascending=False)
    )
    by_category = (
        df.groupby("waste_category", as_index=False)
        .agg(total_kg=("measured_weight_kg", "sum"), entries=("id", "count"))
        .sort_values("total_kg", ascending=False)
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
        "collection_points_count": points_count,
        "top_category": top_category,
        "by_department": by_department,
        "by_category": by_category,
        "by_city": by_city,
        "by_mill": by_mill,
        "daily_trend": daily_trend,
        "recent_records": df.head(10),
    }

"""Clearly labelled synthetic demonstration dataset for ECOFORGE – WasteTrack."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from config import DEMO_COLLECTION_POINTS
from db import (
    fetch_waste_records,
    init_db,
    insert_waste_record,
    upsert_collection_points,
)
from qr_utils import ensure_sample_qr_files

# Synthetic sample records representing 6 days of demonstration mill entries.
# Strictly labelled SAMPLE_DEMO; never represents real factory measurements.
_SAMPLE_ENTRIES = [
    ("demo-seed-001", "JM-KOL-01", "Short Jute Fibres", 42.5, 5, "09:15", "Shift A (06:00–14:00)", "[Demo] Operator A. Sen", "Collected"),
    ("demo-seed-002", "JM-KOL-02", "Broken Yarn", 28.0, 5, "14:40", "Shift B (14:00–22:00)", "[Demo] Operator R. Das", "Collected"),
    ("demo-seed-003", "JM-HWH-01", "Reusable Jute Waste", 51.2, 4, "10:20", "Shift A (06:00–14:00)", "[Demo] Operator S. Mondal", "Collected"),
    ("demo-seed-004", "JM-KOL-03", "Jute Caddies", 64.8, 4, "16:05", "Shift B (14:00–22:00)", "[Demo] Operator P. Roy", "Collected"),
    ("demo-seed-005", "JM-HWH-03", "Dust and Fine Waste", 19.4, 3, "11:30", "Shift A (06:00–14:00)", "[Demo] Operator K. Pal", "Collected"),
    ("demo-seed-006", "JM-KOL-04", "Gunny Cuttings", 33.7, 3, "15:50", "Shift B (14:00–22:00)", "[Demo] Operator B. Ghosh", "Collected"),
    ("demo-seed-007", "JM-HWH-02", "Broken Yarn", 24.6, 2, "08:45", "Shift A (06:00–14:00)", "[Demo] Operator M. Paul", "Collected"),
    ("demo-seed-008", "JM-HWH-04", "Jute Caddies", 58.3, 2, "18:10", "Shift B (14:00–22:00)", "[Demo] Operator T. Saha", "Collected"),
    ("demo-seed-009", "JM-KOL-01", "Short Jute Fibres", 39.0, 1, "10:05", "Shift A (06:00–14:00)", "[Demo] Operator A. Sen", "Collected"),
    ("demo-seed-010", "JM-KOL-04", "Gunny Cuttings", 29.5, 1, "17:25", "Shift B (14:00–22:00)", "[Demo] Operator B. Ghosh", "Pending Pickup"),
    ("demo-seed-011", "JM-HWH-01", "Reusable Jute Waste", 47.9, 0, "09:30", "Shift A (06:00–14:00)", "[Demo] Operator S. Mondal", "Collected"),
    ("demo-seed-012", "JM-HWH-03", "Dust and Fine Waste", 15.8, 0, "11:45", "Shift A (06:00–14:00)", "[Demo] Operator K. Pal", "Needs Verification"),
]


def seed_database(
    db_path: Path | str | None = None,
    generate_qr_assets: bool = True,
    force_demo_records: bool = False,
) -> dict[str, int]:
    """Initialize SQLite schema, collection points, sample QRs, and demo records."""
    init_db(db_path=db_path)
    upsert_collection_points(DEMO_COLLECTION_POINTS, db_path=db_path)

    if generate_qr_assets:
        ensure_sample_qr_files(DEMO_COLLECTION_POINTS)

    existing = fetch_waste_records(db_path=db_path)
    inserted_count = 0

    if existing.empty or force_demo_records:
        point_map = {pt["qr_id"]: pt for pt in DEMO_COLLECTION_POINTS}
        today = datetime.now().date()
        for (
            tx_id,
            qr_id,
            category,
            weight_kg,
            days_ago,
            hhmm,
            shift,
            operator,
            status,
        ) in _SAMPLE_ENTRIES:
            pt = point_map[qr_id]
            collected_date = (today - timedelta(days=days_ago)).isoformat()
            created, _, _ = insert_waste_record(
                {
                    "client_tx_id": tx_id,
                    "qr_id": pt["qr_id"],
                    "mill_name": pt["mill_name"],
                    "city": pt["city"],
                    "collection_point_name": pt["collection_point_name"],
                    "department": pt["department"],
                    "production_stage": pt["production_stage"],
                    "waste_category": category,
                    "measured_weight_kg": weight_kg,
                    "collected_at": f"{collected_date} {hhmm}",
                    "storage_destination": pt["default_storage_destination"],
                    "operator_name": operator,
                    "shift": shift,
                    "collection_status": status,
                    "notes": "[SAMPLE DEMONSTRATION DATA] Synthetic sample entry for system demonstration.",
                    "record_source": "SAMPLE_DEMO",
                },
                db_path=db_path,
            )
            if created:
                inserted_count += 1

    return {
        "collection_points": len(DEMO_COLLECTION_POINTS),
        "seeded_records": inserted_count,
    }

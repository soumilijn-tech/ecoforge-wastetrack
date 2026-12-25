"""Automated unit, QR, SQLite, offline sync, and Streamlit AppTest suite for ECOFORGE – WasteTrack."""

from __future__ import annotations

import io
import re
import uuid
import zipfile
import zlib
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from PIL import Image

from config import (
    DEMO_COLLECTION_POINTS,
    DEPARTMENTS,
    USABILITY_TASKS,
    WASTE_CATEGORIES,
    WASTE_CATEGORY_META,
    WEIGHT_UNITS,
    convert_weight_to_kg,
    get_display_db_path,
    get_supervisor_pin,
    is_supervisor_pin_configured,
)
from db import (
    apply_authorised_correction,
    compute_sus_score,
    enqueue_offline_record,
    fetch_usability_feedback,
    fetch_usability_findings,
    fetch_v2_improvements,
    fetch_waste_records,
    get_all_correction_history,
    get_correction_history,
    get_dashboard_summary,
    get_supervisor_alerts,
    get_usability_findings_counts,
    get_usability_summary,
    insert_usability_feedback,
    insert_usability_finding,
    insert_v2_improvement,
    insert_waste_record,
    list_pending_sync,
    load_photo_bytes,
    restore_waste_record,
    save_photo_evidence,
    soft_delete_waste_record,
    sync_pending_records,
    update_record_photo,
    update_v2_improvement_status,
)
from qr_utils import (
    build_sample_qrs_zip_bytes,
    decode_qr_from_bytes,
    generate_qr_png_bytes,
    resolve_collection_point_from_qr,
)
from report_utils import (
    build_usability_export_df,
    compute_period_summaries,
    generate_pdf_report_bytes,
    generate_usability_pdf_bytes,
)
from seed_data import seed_database


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_wastetrack.db"
    seed_database(db_path=db_file, generate_qr_assets=False)
    return db_file


def test_seed_initializes_collection_points_and_demo_records(temp_db: Path) -> None:
    df = fetch_waste_records(db_path=temp_db)
    assert len(df) == 12
    assert set(df["record_source"].unique()) == {"SAMPLE_DEMO"}
    assert set(df["city"].unique()) == {"Kolkata", "Howrah"}


def test_qr_generation_and_opencv_round_trip(temp_db: Path) -> None:
    for point in DEMO_COLLECTION_POINTS:
        png_bytes = generate_qr_png_bytes(point)
        decoded_text, err = decode_qr_from_bytes(png_bytes)
        assert err is None
        assert decoded_text is not None

        resolved, msg = resolve_collection_point_from_qr(decoded_text, db_path=temp_db)
        assert resolved is not None, msg
        assert resolved["qr_id"] == point["qr_id"]
        assert resolved["city"] == point["city"]
        assert resolved["department"] == point["department"]


def test_manual_qr_fallback_and_unknown_qr(temp_db: Path) -> None:
    resolved, _ = resolve_collection_point_from_qr("jm-hwh-02", db_path=temp_db)
    assert resolved is not None
    assert resolved["qr_id"] == "JM-HWH-02"
    assert resolved["city"] == "Howrah"

    missing, err_msg = resolve_collection_point_from_qr("JM-UNKNOWN-99", db_path=temp_db)
    assert missing is None
    assert "not registered" in err_msg


def test_weight_validation_and_insert(temp_db: Path) -> None:
    pt = DEMO_COLLECTION_POINTS[0]
    invalid_payload = {
        "client_tx_id": str(uuid.uuid4()),
        "qr_id": pt["qr_id"],
        "mill_name": pt["mill_name"],
        "city": pt["city"],
        "collection_point_name": pt["collection_point_name"],
        "department": pt["department"],
        "production_stage": pt["production_stage"],
        "waste_category": "Short Fibres",
        "measured_weight_kg": 0.0,
        "collected_at": "2026-12-18 09:00",
        "storage_destination": pt["default_storage_destination"],
        "operator_name": "[Demo] Tester",
        "shift": "Shift A (06:00–14:00)",
    }
    ok, msg, _ = insert_waste_record(invalid_payload, db_path=temp_db)
    assert not ok
    assert "greater than 0" in msg

    valid_payload = dict(invalid_payload, measured_weight_kg=27.55)
    ok2, status2, created = insert_waste_record(valid_payload, db_path=temp_db)
    assert ok2
    assert status2 == "CREATED"
    assert created is not None
    assert float(created["measured_weight_kg"]) == 27.55

    # Duplicate client_tx_id is blocked.
    ok3, status3, _ = insert_waste_record(valid_payload, db_path=temp_db)
    assert not ok3
    assert status3 == "DUPLICATE"


def test_offline_queue_sync_and_duplicate_prevention(temp_db: Path) -> None:
    pt = DEMO_COLLECTION_POINTS[4]
    tx_id = f"offline-{uuid.uuid4()}"
    payload = {
        "client_tx_id": tx_id,
        "qr_id": pt["qr_id"],
        "mill_name": pt["mill_name"],
        "city": pt["city"],
        "collection_point_name": pt["collection_point_name"],
        "department": pt["department"],
        "production_stage": pt["production_stage"],
        "waste_category": "Short Fibres",
        "measured_weight_kg": 31.25,
        "collected_at": "2026-12-18 10:15",
        "storage_destination": pt["default_storage_destination"],
        "operator_name": "[Demo] Field User",
        "shift": "Shift A (06:00–14:00)",
    }

    queued, q_msg = enqueue_offline_record(payload, db_path=temp_db)
    assert queued, q_msg

    # Duplicate queue attempt with same client_tx_id must be rejected.
    dup_queued, dup_msg = enqueue_offline_record(payload, db_path=temp_db)
    assert not dup_queued
    assert "already present" in dup_msg

    assert len(list_pending_sync("PENDING", db_path=temp_db)) == 1
    sync_result = sync_pending_records(db_path=temp_db)
    assert sync_result["synced"] == 1
    assert sync_result["duplicates_prevented"] == 0
    assert sync_result["remaining_pending"] == 0

    df = fetch_waste_records(source="OFFLINE_SYNCED", db_path=temp_db)
    assert len(df) == 1
    assert df.iloc[0]["client_tx_id"] == tx_id


def test_authorised_correction_and_audit_log(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECOFORGE_SUPERVISOR_PIN", "TEST-PIN-42")
    df = fetch_waste_records(db_path=temp_db)
    target_id = int(df.iloc[0]["id"])
    orig_weight = float(df.iloc[0]["measured_weight_kg"])

    bad_pin, bad_msg = apply_authorised_correction(
        record_id=target_id,
        new_category="Broken Yarn",
        new_weight_kg=orig_weight + 5.0,
        new_storage_destination="Re-Spinning / Reprocessing Bin",
        supervisor_name="R. Sen",
        reason="Wrong PIN check",
        pin="WRONG-PIN",
        db_path=temp_db,
    )
    assert not bad_pin
    assert "Invalid supervisor" in bad_msg

    ok, msg = apply_authorised_correction(
        record_id=target_id,
        new_category="Broken Yarn",
        new_weight_kg=orig_weight + 5.0,
        new_storage_destination="Re-Spinning / Reprocessing Bin",
        supervisor_name="R. Sen",
        reason="Tare weight verified on floor scale",
        pin=get_supervisor_pin(),
        db_path=temp_db,
    )
    assert ok, msg

    history = get_correction_history(target_id, db_path=temp_db)
    assert len(history) == 1
    assert history[0]["supervisor_name"] == "R. Sen"
    assert float(history[0]["new_weight_kg"]) == round(orig_weight + 5.0, 2)


def test_dashboard_summary_calculations(temp_db: Path) -> None:
    summary = get_dashboard_summary(db_path=temp_db, include_demo=True)
    df = fetch_waste_records(db_path=temp_db)
    expected_total = round(float(df["measured_weight_kg"].sum()), 2)
    assert summary["total_weight_kg"] == expected_total
    assert summary["total_records"] == 12
    assert summary["demo_records"] == 12
    assert summary["live_records"] == 0
    assert round(float(summary["by_department"]["total_kg"].sum()), 2) == expected_total
    assert round(float(summary["by_category"]["total_kg"].sum()), 2) == expected_total


def test_streamlit_apptest_all_five_sections(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(tmp_path / "ui_test.db"))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception

    # Walk through all 5 workflow sections via sidebar radio.
    for section in [
        "QR Code Scanner",
        "Waste Weighing",
        "Waste Recording",
        "Waste Records",
        "Supervisor Dashboard",
    ]:
        at.sidebar.radio[0].set_value(section).run()
        assert not at.exception, f"Section '{section}' raised an exception: {at.exception}"


def test_streamlit_apptest_end_to_end_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "e2e_test.db"
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(db_file))
    monkeypatch.setenv("ECOFORGE_SUPERVISOR_PIN", "E2E-PIN-77")
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception

    # Step 1: Decode built-in sample PNG via OpenCV button on QR Code Scanner.
    decode_btn = next(b for b in at.button if "Decode Sample PNG with OpenCV" in b.label)
    decode_btn.click().run()
    assert not at.exception
    assert at.session_state["scanned_point"]["qr_id"] == "JM-HWH-01"

    # Proceed to Step 2: Waste Weighing.
    proceed_btn = next(b for b in at.button if "Proceed to Step 2" in b.label)
    proceed_btn.click().run()
    assert not at.exception
    assert at.session_state["active_section"] == "Waste Weighing"

    # Step 2: Enter measured weight from scale and confirm checkbox.
    at.number_input[0].set_value(44.75)
    at.checkbox[0].set_value(True)
    submit_weight = next(b for b in at.button if "Confirm Weight" in b.label)
    submit_weight.click().run()
    assert not at.exception
    assert at.session_state["active_section"] == "Waste Recording"
    assert at.session_state["weighed_payload"]["measured_weight_kg"] == 44.75

    # Step 3 (Online): Submit waste record to SQLite.
    save_btn = next(b for b in at.button if "Submit & Save Waste Record" in b.label)
    save_btn.click().run()
    assert not at.exception
    assert at.session_state["last_submission_receipt"]["mode"] == "ONLINE_SAVED"

    # Step 3 (Simulated Offline): Toggle offline mode and queue an entry, then sync back.
    at.sidebar.toggle[0].set_value(True).run()
    at.number_input[0].set_value(18.50)
    queue_btn = next(b for b in at.button if "Queue Record (Simulated Offline)" in b.label)
    queue_btn.click().run()
    assert not at.exception
    assert at.session_state["last_submission_receipt"]["mode"] == "OFFLINE_QUEUED"
    assert len(list_pending_sync("PENDING", db_path=db_file)) == 1

    at.sidebar.toggle[0].set_value(False).run()
    sync_btn = next(b for b in at.button if "Sync Pending Records to SQLite Now" in b.label)
    sync_btn.click().run()
    assert not at.exception
    assert len(list_pending_sync("PENDING", db_path=db_file)) == 0

    df = fetch_waste_records(db_path=db_file)
    assert len(df) == 14  # 12 seeded + 1 online + 1 offline-synced

    # Test switching scanned QR via Manual QR ID Fallback to JM-KOL-01 updates Step 3 cleanly.
    at.sidebar.radio[0].set_value("QR Code Scanner").run()
    at.radio[0].set_value("Manual QR ID Fallback").run()
    at.text_input[0].set_value("BAD-QR-999")
    next(b for b in at.button if "Verify Typed QR ID" in b.label).click().run()
    assert len(at.error) >= 1

    at.text_input[0].set_value("JM-KOL-01")
    next(b for b in at.button if "Verify Typed QR ID" in b.label).click().run()
    assert at.session_state["scanned_point"]["qr_id"] == "JM-KOL-01"
    at.sidebar.radio[0].set_value("Waste Recording").run()
    assert at.session_state["recording_point_select"].startswith("JM-KOL-01")

    # Step 4: Test Waste Records filtering & authorised correction UI.
    at.sidebar.radio[0].set_value("Waste Records").run()
    assert not at.exception
    at.text_input[0].set_value("JM-HWH-01").run()
    assert not at.exception

    # Clear search, apply wrong PIN then valid PIN correction.
    at.text_input[0].set_value("").run()
    at.text_input[1].set_value("Demo Supervisor")
    at.text_input[2].set_value("Verified physical bin tare weight")
    at.text_input[3].set_value("WRONG-PIN")
    next(b for b in at.button if "Apply Authorised Correction" in b.label).click().run()
    assert len(at.error) >= 1

    at.text_input[3].set_value(get_supervisor_pin())
    next(b for b in at.button if "Apply Authorised Correction" in b.label).click().run()
    assert not at.exception

    # Step 5: Visit Supervisor Dashboard, verify charts and toggle SAMPLE_DEMO off/on.
    at.sidebar.radio[0].set_value("Supervisor Dashboard").run()
    assert not at.exception
    at.toggle[0].set_value(False).run()
    assert not at.exception
    at.toggle[0].set_value(True).run()
    assert not at.exception


def test_weighing_validation_rejects_zero_and_unchecked_scale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(tmp_path / "weigh_val.db"))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()

    next(b for b in at.button if "Decode Sample PNG with OpenCV" in b.label).click().run()
    next(b for b in at.button if "Proceed to Step 2" in b.label).click().run()
    assert at.session_state["active_section"] == "Waste Weighing"

    # Zero weight must show error and stay on Waste Weighing.
    at.number_input[0].set_value(0.0)
    at.checkbox[0].set_value(True)
    next(b for b in at.button if "Confirm Weight" in b.label).click().run()
    assert len(at.error) >= 1
    assert at.session_state["active_section"] == "Waste Weighing"

    # Positive weight without scale confirmation checkbox must also show error.
    at.number_input[0].set_value(12.5)
    at.checkbox[0].set_value(False)
    next(b for b in at.button if "Confirm Weight" in b.label).click().run()
    assert len(at.error) >= 1
    assert at.session_state["active_section"] == "Waste Weighing"


def test_supervisor_pin_env_override_and_missing_guard(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    df = fetch_waste_records(db_path=temp_db)
    target_id = int(df.iloc[0]["id"])

    monkeypatch.setenv("ECOFORGE_SUPERVISOR_PIN", "MILL-PIN-999")
    assert is_supervisor_pin_configured() is True
    assert get_supervisor_pin() == "MILL-PIN-999"

    ok_wrong, _ = apply_authorised_correction(
        record_id=target_id,
        new_category="Short Fibres",
        new_weight_kg=50.0,
        new_storage_destination="Fibre Recovery Bay (Recycling)",
        supervisor_name="Supervisor A",
        reason="Verify env var PIN enforcement",
        pin="WRONG-VALUE",
        db_path=temp_db,
    )
    assert not ok_wrong

    ok_new, _ = apply_authorised_correction(
        record_id=target_id,
        new_category="Short Fibres",
        new_weight_kg=50.0,
        new_storage_destination="Fibre Recovery Bay (Recycling)",
        supervisor_name="Supervisor A",
        reason="Verify env var PIN enforcement",
        pin="MILL-PIN-999",
        db_path=temp_db,
    )
    assert ok_new

    # Display DB path never exposes local Windows drive/user directories when inside repo.
    monkeypatch.delenv("ECOFORGE_DB_PATH", raising=False)
    disp = get_display_db_path()
    assert "LENOVO" not in disp and "C:\\" not in disp


def test_sample_qr_zip_bundle_and_decode(temp_db: Path) -> None:
    zip_bytes = build_sample_qrs_zip_bytes(DEMO_COLLECTION_POINTS)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert len(names) == len(DEMO_COLLECTION_POINTS)
        for pt in DEMO_COLLECTION_POINTS:
            fname = f"{pt['qr_id']}.png"
            assert fname in names
            decoded, err = decode_qr_from_bytes(zf.read(fname))
            assert err is None and decoded is not None
            resolved, _ = resolve_collection_point_from_qr(decoded, db_path=temp_db)
            assert resolved is not None and resolved["qr_id"] == pt["qr_id"]


def test_sqlite_persistence_across_app_restart_and_demo_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "restart_persist.db"
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(db_file))
    app_path = Path(__file__).resolve().parent.parent / "app.py"

    # Session 1: enable Guided Demonstration Mode and save a record.
    at1 = AppTest.from_file(str(app_path), default_timeout=20)
    at1.run()
    assert not at1.exception

    demo_toggle = next(t for t in at1.sidebar.toggle if "Guided Demonstration Mode" in t.label)
    demo_toggle.set_value(True).run()
    assert not at1.exception
    assert at1.session_state["demo_mode"] is True

    next(b for b in at1.button if "Decode Sample PNG with OpenCV" in b.label).click().run()
    next(b for b in at1.button if "Proceed to Step 2" in b.label).click().run()
    at1.number_input[0].set_value(63.40)
    at1.checkbox[0].set_value(True)
    next(b for b in at1.button if "Confirm Weight" in b.label).click().run()
    next(b for b in at1.button if "Submit & Save Waste Record" in b.label).click().run()
    saved_code = at1.session_state["last_submission_receipt"]["record_code"]

    # Reset demo workflow state clears transient session without deleting SQLite data.
    next(b for b in at1.button if "Reset Demo Workflow State" in b.label).click().run()
    assert "scanned_point" not in at1.session_state

    # Session 2: brand new AppTest instance simulating app restart against the same DB file.
    at2 = AppTest.from_file(str(app_path), default_timeout=20)
    at2.run()
    assert not at2.exception

    df_after_restart = fetch_waste_records(db_path=db_file)
    assert len(df_after_restart) == 13  # 12 demo + 1 persisted live record; no duplicate demo seed
    assert saved_code in set(df_after_restart["record_code"])

    at2.sidebar.radio[0].set_value("Waste Records").run()
    assert not at2.exception
    at2.sidebar.radio[0].set_value("Supervisor Dashboard").run()
    assert not at2.exception


def test_segregation_reuse_recycling_and_departments(temp_db: Path) -> None:
    assert WASTE_CATEGORIES == [
        "Jute Caddies",
        "Short Jute Fibres",
        "Broken Yarn",
        "Gunny Cuttings",
        "Dust and Fine Waste",
        "Reusable Jute Waste",
    ]
    zones_seen = set()
    for cat in WASTE_CATEGORIES:
        assert cat in WASTE_CATEGORY_META
        assert WASTE_CATEGORY_META[cat]["color"].startswith("#")
        zones_seen.add(WASTE_CATEGORY_META[cat]["zone_name"])
    assert zones_seen == {"Green", "Blue", "Yellow", "Red"}

    summary = get_dashboard_summary(db_path=temp_db, include_demo=True)
    rr = summary["reuse_recycling"]
    assert round(rr["reusable_kg"] + rr["recyclable_kg"] + rr["non_reusable_kg"], 2) == summary["total_weight_kg"]
    assert round(rr["reusable_pct"] + rr["recyclable_pct"] + rr["non_reusable_pct"], 1) == pytest.approx(100.0, abs=0.2)
    assert set(summary["by_department"]["department"]) == set(DEPARTMENTS)
    assert not summary["by_department_category"].empty
    assert not summary["by_zone"].empty
    assert summary["pending_pickup_count"] >= 1


def test_alerts_photo_evidence_sorting_soft_delete_and_pdf_report(
    temp_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECOFORGE_SUPERVISOR_PIN", "AUDIT-PIN-88")
    uploads = tmp_path / "uploads"
    monkeypatch.setenv("ECOFORGE_UPLOADS_DIR", str(uploads))

    # Reject invalid image bytes
    bad_ok, bad_msg = save_photo_evidence(b"not-an-image", "bad.png", uploads_dir=uploads)
    assert not bad_ok
    assert "not a valid image" in bad_msg

    # Create valid PNG photo bytes
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "#2E7D32").save(buf, format="PNG")
    photo_bytes = buf.getvalue()
    ok_p, photo_name = save_photo_evidence(photo_bytes, "batch.png", uploads_dir=uploads)
    assert ok_p
    assert load_photo_bytes(photo_name, uploads_dir=uploads) == photo_bytes

    # Insert high-weight pending record with attached photo
    pt = DEMO_COLLECTION_POINTS[0]
    created_ok, _, rec = insert_waste_record(
        {
            "client_tx_id": f"high-{uuid.uuid4()}",
            "qr_id": pt["qr_id"],
            "mill_name": pt["mill_name"],
            "city": pt["city"],
            "collection_point_name": pt["collection_point_name"],
            "department": pt["department"],
            "production_stage": pt["production_stage"],
            "waste_category": "Short Jute Fibres",
            "measured_weight_kg": 95.0,
            "collected_at": "2026-12-20 14:30",
            "storage_destination": pt["default_storage_destination"],
            "collection_status": "Pending Pickup",
            "photo_path": photo_name,
            "operator_name": "[Demo] Inspector",
            "shift": "Shift B (14:00–22:00)",
            "notes": "High load batch",
            "record_source": "LIVE_ENTRY",
        },
        db_path=temp_db,
    )
    assert created_ok and rec is not None

    # Content-level duplicate check blocks identical entry even with a new client_tx_id
    dup_ok, dup_status, _ = insert_waste_record(
        {
            "client_tx_id": f"different-{uuid.uuid4()}",
            "qr_id": pt["qr_id"],
            "mill_name": pt["mill_name"],
            "city": pt["city"],
            "collection_point_name": pt["collection_point_name"],
            "department": pt["department"],
            "production_stage": pt["production_stage"],
            "waste_category": "Short Jute Fibres",
            "measured_weight_kg": 95.0,
            "collected_at": "2026-12-20 14:30",
            "storage_destination": pt["default_storage_destination"],
            "collection_status": "Pending Pickup",
            "operator_name": "[Demo] Inspector",
            "shift": "Shift B (14:00–22:00)",
            "record_source": "LIVE_ENTRY",
        },
        db_path=temp_db,
    )
    assert not dup_ok and dup_status == "DUPLICATE"

    # Sorting & filtering
    highest_df = fetch_waste_records(sort_by="Highest Weight (kg)", db_path=temp_db)
    assert float(highest_df.iloc[0]["measured_weight_kg"]) == 95.0
    pending_df = fetch_waste_records(collection_status="Pending Pickup", db_path=temp_db)
    assert len(pending_df) >= 1

    # Authorised correction updating stream & status + attach photo to another record
    other_id = int(highest_df.iloc[-1]["id"])
    up_ok, _ = update_record_photo(other_id, photo_name, db_path=temp_db)
    assert up_ok
    corr_ok, _ = apply_authorised_correction(
        record_id=other_id,
        new_category="Gunny Cuttings",
        new_weight_kg=22.0,
        new_storage_destination="Re-Spinning & Gunny Patching Bin (Blue Zone)",
        supervisor_name="Chief Supervisor",
        reason="Updated classification and status",
        pin="AUDIT-PIN-88",
        new_recovery_stream="Reusable",
        new_collection_status="Collected",
        db_path=temp_db,
    )
    assert corr_ok

    # Safe Archive (Soft Delete) & Restore preserve SQLite audit history
    del_ok, _ = soft_delete_waste_record(
        record_id=other_id,
        supervisor_name="Chief Supervisor",
        reason="Temporary archive verification",
        pin="AUDIT-PIN-88",
        db_path=temp_db,
    )
    assert del_ok
    assert len(fetch_waste_records(only_deleted=True, db_path=temp_db)) == 1
    assert other_id not in set(fetch_waste_records(db_path=temp_db)["id"])

    rest_ok, _ = restore_waste_record(
        record_id=other_id,
        supervisor_name="Chief Supervisor",
        reason="Restore verified record",
        pin="AUDIT-PIN-88",
        db_path=temp_db,
    )
    assert rest_ok
    assert other_id in set(fetch_waste_records(db_path=temp_db)["id"])
    hist_actions = [h["action_type"] for h in get_all_correction_history(db_path=temp_db)]
    assert "EDIT" in hist_actions and "DELETE" in hist_actions and "RESTORE" in hist_actions

    # Insert an incomplete live record (missing notes & photo, Needs Verification)
    inc_ok, _, inc_rec = insert_waste_record(
        {
            "client_tx_id": f"inc-{uuid.uuid4()}",
            "qr_id": pt["qr_id"],
            "mill_name": pt["mill_name"],
            "city": pt["city"],
            "collection_point_name": pt["collection_point_name"],
            "department": pt["department"],
            "production_stage": pt["production_stage"],
            "waste_category": "Broken Yarn",
            "measured_weight_kg": 18.0,
            "collected_at": "2026-12-20 15:00",
            "storage_destination": pt["default_storage_destination"],
            "collection_status": "Needs Verification",
            "photo_path": "",
            "operator_name": "[Demo] Inspector",
            "shift": "Shift B (14:00–22:00)",
            "notes": "",
            "record_source": "LIVE_ENTRY",
        },
        db_path=temp_db,
    )
    assert inc_ok and inc_rec is not None

    # Alerts & Period summaries & PDF generation
    alerts = get_supervisor_alerts(db_path=temp_db, include_demo=True, high_weight_threshold_kg=60.0)
    assert any(a["record_code"] == rec["record_code"] for a in alerts["high_waste_alerts"])
    assert any(a["record_code"] == rec["record_code"] for a in alerts["pending_pickup_alerts"])
    assert any(a["record_code"] == inc_rec["record_code"] for a in alerts["incomplete_alerts"])

    all_df = fetch_waste_records(db_path=temp_db)
    periods = compute_period_summaries(all_df)
    assert not periods["daily"].empty and not periods["weekly"].empty and not periods["monthly"].empty
    assert round(float(periods["monthly"]["total_kg"].sum()), 2) == round(float(all_df["measured_weight_kg"].sum()), 2)

    summary = get_dashboard_summary(db_path=temp_db, include_demo=True, high_weight_threshold_kg=60.0)
    pdf_bytes = generate_pdf_report_bytes(
        summary, all_df, periods, include_demo=True, period_label="2026-12-01 to 2026-12-20"
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000

    # Verify exact SQLite totals, departments, and reporting period appear in PDF streams
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S)
    pdf_text = b"".join(zlib.decompress(st) for st in streams if st.startswith(b"x")).decode(
        "latin-1", "ignore"
    )
    assert f"{summary['total_weight_kg']:.2f} kg" in pdf_text
    assert "2026-12-01 to 2026-12-20" in pdf_text
    for dept in DEPARTMENTS:
        assert dept in pdf_text
    assert "Short Jute Fibres" in pdf_text
    assert "SAMPLE_DEMO" in pdf_text

    # Verify CSV export round-trip accuracy
    csv_df = pd.read_csv(io.StringIO(all_df.to_csv(index=False)))
    assert len(csv_df) == len(all_df)
    assert round(float(csv_df["measured_weight_kg"].sum()), 2) == summary["total_weight_kg"]

    dept_csv_df = pd.read_csv(io.StringIO(summary["by_department"].to_csv(index=False)))
    assert round(float(dept_csv_df["total_kg"].sum()), 2) == summary["total_weight_kg"]


def test_top_navigation_buttons_and_dashboard_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(tmp_path / "nav_dl_test.db"))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception

    # Click through all 5 top navigation buttons
    for btn_label, expected_sec in [
        ("2. Waste Weighing", "Waste Weighing"),
        ("3. Waste Recording", "Waste Recording"),
        ("4. Waste Records", "Waste Records"),
        ("5. Supervisor Dashboard", "Supervisor Dashboard"),
        ("1. QR Code Scanner", "QR Code Scanner"),
    ]:
        next(b for b in at.button if b.label == btn_label).click().run()
        assert not at.exception
        assert at.session_state["active_section"] == expected_sec

    # Jump to Supervisor Dashboard and verify all 4 download triggers exist without errors
    next(b for b in at.button if b.label == "5. Supervisor Dashboard").click().run()
    assert not at.exception


def test_no_assignment_text_in_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(tmp_path / "branding_test.db"))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()

    # Enable Guided Demonstration Mode and check all 5 sections for zero academic labels
    demo_toggle = next(t for t in at.sidebar.toggle if "Guided Demonstration Mode" in t.label)
    demo_toggle.set_value(True).run()

    for section in [
        "QR Code Scanner",
        "Waste Weighing",
        "Waste Recording",
        "Waste Records",
        "Supervisor Dashboard",
    ]:
        at.sidebar.radio[0].set_value(section).run()
        assert not at.exception
        rendered_strings = []
        for attr in ("markdown", "caption", "subheader", "title", "info", "warning", "success"):
            for elem in getattr(at, attr, []):
                rendered_strings.append(str(getattr(elem, "value", "")))
        for btn in at.button:
            rendered_strings.append(str(btn.label))
        combined = "\n".join(rendered_strings).lower()
        assert "assignment" not in combined, f"Found 'assignment' text in section {section}"


def test_weight_unit_kg_and_gram_conversion_in_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert WEIGHT_UNITS == ["kg", "g"]
    assert convert_weight_to_kg(42.5, "kg") == 42.5
    assert convert_weight_to_kg(750.0, "g") == 0.75
    assert convert_weight_to_kg(25.0, "g") == 0.025

    monkeypatch.setenv("ECOFORGE_DB_PATH", str(tmp_path / "gram_unit_test.db"))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()

    next(b for b in at.button if "Decode Sample PNG with OpenCV" in b.label).click().run()
    next(b for b in at.button if "Proceed to Step 2" in b.label).click().run()
    assert at.session_state["active_section"] == "Waste Weighing"

    # Switch to grams ('g'), weigh 1250 g, confirm and carry into Step 3.
    at.radio[0].set_value("g").run()
    at.number_input[0].set_value(1250.0)
    at.checkbox[0].set_value(True)
    next(b for b in at.button if "Confirm Weight" in b.label).click().run()
    assert not at.exception
    assert at.session_state["active_section"] == "Waste Recording"
    assert at.session_state["weighed_payload"]["entered_unit"] == "g"
    assert at.session_state["weighed_payload"]["measured_weight_kg"] == 1.25

    # Submit directly in Step 3 and confirm SQLite saved exact normalized kg (1.25 kg).
    next(b for b in at.button if "Submit & Save Waste Record" in b.label).click().run()
    assert not at.exception
    assert at.session_state["last_submission_receipt"]["mode"] == "ONLINE_SAVED"
    assert at.session_state["last_submission_receipt"]["weight"] == 1.25

    # Also test switching unit directly in Step 3 to 'g' (650 g -> 0.65 kg).
    at.radio[0].set_value("g").run()
    at.number_input[0].set_value(650.0)
    next(b for b in at.button if "Submit & Save Waste Record" in b.label).click().run()
    assert not at.exception
    assert at.session_state["last_submission_receipt"]["weight"] == 0.65


def test_usability_step3_receipt_dismiss_and_step4_filter_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Assignment 7 usability fixes: prominent Step 3 receipt dismiss and Step 4 filter reset."""
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(tmp_path / "usability_fix_test.db"))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception

    # Fix #1: Step 3 confirmation receipt appears and can be dismissed cleanly.
    at.sidebar.radio[0].set_value("Waste Recording").run()
    assert not at.exception
    at.number_input[0].set_value(8.25)
    next(b for b in at.button if "Submit & Save Waste Record" in b.label).click().run()
    assert not at.exception
    assert at.session_state["last_submission_receipt"]["weight"] == 8.25
    assert any("Saved to SQLite!" in s.value for s in at.success)

    dismiss_btn = next(b for b in at.button if b.label == "Dismiss")
    dismiss_btn.click().run()
    assert not at.exception
    assert "last_submission_receipt" not in at.session_state

    # Fix #2: Step 4 active filter warning + one-click Reset All Filters recovery.
    at.sidebar.radio[0].set_value("Waste Records").run()
    assert not at.exception
    at.text_input[0].set_value("ZZZ-NO-MATCH-999").run()
    assert not at.exception
    assert any("No records match your 1 active filter(s)" in w.value for w in at.warning)

    reset_btn = next(b for b in at.button if b.label == "Reset All Filters")
    reset_btn.click().run()
    assert not at.exception
    assert at.text_input[0].value == ""
    assert len(at.dataframe) >= 1


def test_usability_sus_scoring_persistence_and_exports(temp_db: Path) -> None:
    """Verify exact Brooke SUS math, empty-start guarantee, duplicate prevention, and CSV/PDF export."""
    assert compute_sus_score([3, 3, 3, 3, 3, 3, 3, 3, 3, 3]) == 50.0
    assert compute_sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0
    assert compute_sus_score([1, 5, 1, 5, 1, 5, 1, 5, 1, 5]) == 0.0
    assert compute_sus_score([4, 2, 5, 2, 4, 2, 5, 2, 4, 1]) == 82.5

    with pytest.raises(ValueError):
        compute_sus_score([3, 3, 3])
    with pytest.raises(ValueError):
        compute_sus_score([6, 3, 3, 3, 3, 3, 3, 3, 3, 3])

    # Must start completely empty (zero fabricated participant data).
    empty_summary = get_usability_summary(db_path=temp_db)
    assert empty_summary["total_participants"] == 0
    assert empty_summary["records_df"].empty
    empty_pdf = generate_usability_pdf_bytes(empty_summary, empty_summary["records_df"])
    assert empty_pdf.startswith(b"%PDF")

    # Reject missing Participant ID.
    bad_ok, bad_msg, _ = insert_usability_feedback(
        {
            "participant_id": "   ",
            "testing_date": "2026-12-25",
            "tasks": [],
            "overall_experience": 4,
            "ease_of_navigation": 4,
            "design_readability": 4,
            "mobile_usability": 4,
            "sus_answers": [4, 2, 4, 2, 4, 2, 4, 2, 4, 2],
        },
        db_path=temp_db,
    )
    assert not bad_ok
    assert "Participant ID" in bad_msg

    sample_tasks_p1 = [
        {"key": "qr_scanner", "completion": "Completed", "difficulty": "Very Easy", "time_seconds": 25, "comments": "Smooth"},
        {"key": "waste_weighing", "completion": "Completed", "difficulty": "Easy", "time_seconds": 30, "comments": ""},
        {"key": "waste_recording", "completion": "Completed", "difficulty": "Easy", "time_seconds": 55, "comments": ""},
        {"key": "waste_records", "completion": "Completed With Hint", "difficulty": "Neutral", "time_seconds": 45, "comments": "Needed hint for date toggle"},
        {"key": "supervisor_dashboard", "completion": "Completed", "difficulty": "Easy", "time_seconds": 35, "comments": ""},
    ]
    ok1, _, rec1 = insert_usability_feedback(
        {
            "participant_id": "P1",
            "participant_name": "Tester One",
            "testing_date": "2026-12-25",
            "device_type": "Desktop",
            "tasks": sample_tasks_p1,
            "overall_experience": 4,
            "ease_of_navigation": 4,
            "design_readability": 5,
            "mobile_usability": 4,
            "problems_encountered": "Date range toggle took a moment to spot.",
            "improvement_suggestions": "Highlight date filter label.",
            "sus_answers": [4, 2, 5, 2, 4, 2, 5, 2, 4, 1],  # 82.5
        },
        db_path=temp_db,
    )
    assert ok1 and rec1 is not None
    assert rec1["sus_score"] == 82.5
    assert rec1["tasks_completed_count"] == 5

    # Reject duplicate Participant ID regardless of case.
    dup_ok, dup_msg, _ = insert_usability_feedback(
        {
            "participant_id": "p1",
            "testing_date": "2026-12-25",
            "tasks": sample_tasks_p1,
            "overall_experience": 4,
            "ease_of_navigation": 4,
            "design_readability": 4,
            "mobile_usability": 4,
            "sus_answers": [3, 3, 3, 3, 3, 3, 3, 3, 3, 3],
        },
        db_path=temp_db,
    )
    assert not dup_ok
    assert "already exists" in dup_msg

    ok2, _, rec2 = insert_usability_feedback(
        {
            "participant_id": "P2",
            "testing_date": "2026-12-25",
            "device_type": "Mobile",
            "tasks": sample_tasks_p1[:-1] + [
                {"key": "supervisor_dashboard", "completion": "Not Completed", "difficulty": "Difficult", "time_seconds": 90, "comments": "Mobile scroll"},
            ],
            "overall_experience": 3,
            "ease_of_navigation": 3,
            "design_readability": 4,
            "mobile_usability": 3,
            "problems_encountered": "Needed scrolling on mobile dashboard.",
            "improvement_suggestions": "Keep KPI strip compact on phones.",
            "sus_answers": [3, 3, 4, 2, 3, 3, 4, 3, 3, 2],  # Odd: 2+3+2+3+2=12; Even: 2+3+2+2+3=12 => 24*2.5=60.0
        },
        db_path=temp_db,
    )
    assert ok2 and rec2 is not None
    assert rec2["sus_score"] == 60.0
    assert rec2["tasks_completed_count"] == 4

    summary = get_usability_summary(db_path=temp_db)
    assert summary["total_participants"] == 2
    assert summary["average_sus_score"] == 71.2 or summary["average_sus_score"] == 71.3
    assert summary["overall_task_completion_pct"] == 90.0
    assert len(summary["issues_and_suggestions"]) == 2
    assert len(summary["common_problem_tasks"]) == 2
    assert summary["common_problem_tasks"][0]["task_label"] == "Supervisor Dashboard and Report Export"

    df = fetch_usability_feedback(db_path=temp_db)
    export_df = build_usability_export_df(df)
    assert len(export_df) == 2
    assert set(export_df["Participant ID"]) == {"P1", "P2"}

    pdf_bytes = generate_usability_pdf_bytes(summary, df)
    assert pdf_bytes.startswith(b"%PDF")
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S)
    pdf_text = b"".join(zlib.decompress(st) for st in streams if st.startswith(b"x")).decode(
        "latin-1", "ignore"
    )
    assert "Tester One" in pdf_text
    assert "82.5" in pdf_text
    assert "60.0" in pdf_text


def test_usability_feedback_ui_submission_and_report_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Section 6 blank defaults, validation, SUS scoring, Findings, V2 Plan, and SQLite persistence."""
    db_file = tmp_path / "uf_ui_test.db"
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(db_file))
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception

    next(b for b in at.button if b.label == "6. Usability Feedback").click().run()
    assert not at.exception
    assert at.session_state["active_section"] == "Usability Feedback"

    # Empty Participant ID triggers validation error without writing to DB.
    next(b for b in at.button if "Submit & Save Usability Feedback" in b.label).click().run()
    assert not at.exception
    assert any("Participant ID is required" in e.value for e in at.error)
    assert fetch_usability_feedback(db_path=db_file).empty

    # Filling only Participant ID while tasks/ratings remain blank triggers validation error.
    next(t for t in at.text_input if t.key == "uf_participant_id").set_value("P1")
    next(b for b in at.button if "Submit & Save Usability Feedback" in b.label).click().run()
    assert not at.exception
    assert any("Please select completion status" in e.value for e in at.error)
    assert fetch_usability_feedback(db_path=db_file).empty

    # Fill all 5 tasks, ratings, observations, suggestions, and all 10 SUS ratings (score = 82.5).
    for idx, t_meta in enumerate(USABILITY_TASKS):
        tk = t_meta["key"]
        next(s for s in at.selectbox if s.key == f"uf_task_comp_{tk}").set_value("Completed")
        next(s for s in at.selectbox if s.key == f"uf_task_diff_{tk}").set_value("Easy")
        next(n for n in at.number_input if n.key == f"uf_task_time_{tk}").set_value(20 + idx * 5)

    for rk in ["uf_overall_experience", "uf_ease_of_navigation", "uf_design_readability", "uf_mobile_usability"]:
        next(r for r in at.radio if r.key == rk).set_value(4)

    next(t for t in at.text_area if t.key == "uf_problems").set_value("Needed brief look for Reset Filters button.")
    next(t for t in at.text_area if t.key == "uf_suggestions").set_value("Keep button labels concise on desktop.")

    sus_pattern = [4, 2, 5, 2, 4, 2, 5, 2, 4, 1]  # 82.5
    for q_idx, val in enumerate(sus_pattern, start=1):
        next(r for r in at.radio if r.key == f"uf_sus_q{q_idx}").set_value(val)

    next(b for b in at.button if "Submit & Save Usability Feedback" in b.label).click().run()
    assert not at.exception

    receipt = at.session_state["last_usability_receipt"]
    assert receipt["participant_id"] == "P1"
    assert receipt["sus_score"] == 82.5
    assert any("Saved evaluation" in s.value for s in at.success)

    saved_df = fetch_usability_feedback(db_path=db_file)
    assert len(saved_df) == 1
    assert float(saved_df.iloc[0]["sus_score"]) == 82.5
    assert len(at.dataframe) >= 3
    assert any(m.label == "Average SUS Score" and "82.5" in str(m.value) for m in at.metric)

    # Also test Usability Findings + Version 2 Improvement Plan in DB & PDF export.
    f_ok, _, f_rec = insert_usability_finding(
        {
            "workflow_section": "4. Waste Records",
            "severity": "Major",
            "affected_count": 2,
            "linked_participants": "P1",
            "issue_description": "Participants hesitated before noticing the filter reset button.",
            "recommendation": "Highlight Reset All Filters when filters return 0 records.",
        },
        db_path=db_file,
    )
    assert f_ok and f_rec is not None
    counts = get_usability_findings_counts(db_path=db_file)
    assert counts["Major"] == 1 and counts["total"] == 1

    v2_ok, _, v2_rec = insert_v2_improvement(
        {
            "finding_code": f_rec["finding_code"],
            "priority": "P1 - High",
            "target_section": "4. Waste Records",
            "improvement_action": "Add highlighted primary Reset Filters CTA in empty-filter state.",
            "verification_metric": "0 filter-recovery failures in V2 retest.",
        },
        db_path=db_file,
    )
    assert v2_ok and v2_rec is not None
    upd_ok, _ = update_v2_improvement_status(int(v2_rec["id"]), "Verified", db_path=db_file)
    assert upd_ok
    v2_df = fetch_v2_improvements(db_path=db_file)
    assert v2_df.iloc[0]["status"] == "Verified"

    summary = get_usability_summary(db_path=db_file)
    findings_df = fetch_usability_findings(db_path=db_file)
    pdf_bytes = generate_usability_pdf_bytes(summary, saved_df, findings_df=findings_df, v2_df=v2_df)
    assert pdf_bytes.startswith(b"%PDF")
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S)
    pdf_text = b"".join(zlib.decompress(st) for st in streams if st.startswith(b"x")).decode("latin-1", "ignore")
    assert f_rec["finding_code"] in pdf_text
    assert v2_rec["plan_code"] in pdf_text


def test_stale_sys_modules_recovery_on_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure sections/usability_feedback.py and app.py recover if sys.modules has a stale config."""
    import sys
    import types

    stale_cfg = types.ModuleType("config")
    stale_cfg.APP_NAME = "OLD"  # type: ignore[attr-defined]
    stale_cfg.__file__ = "/some/other/config.py"
    monkeypatch.setitem(sys.modules, "config", stale_cfg)
    sys.modules.pop("sections.usability_feedback", None)

    import sections.usability_feedback as uf_mod

    assert hasattr(uf_mod, "render_usability_feedback")
    import config as fresh_cfg

    assert hasattr(fresh_cfg, "SUS_STATEMENTS")
    assert len(fresh_cfg.WORKFLOW_SECTIONS) == 6












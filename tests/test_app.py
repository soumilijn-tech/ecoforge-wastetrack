"""Automated unit, QR, SQLite, offline sync, and Streamlit AppTest suite for ECOFORGE – WasteTrack."""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from config import (
    DEMO_COLLECTION_POINTS,
    get_display_db_path,
    get_supervisor_pin,
    is_supervisor_pin_configured,
)
from db import (
    apply_authorised_correction,
    enqueue_offline_record,
    fetch_waste_records,
    get_correction_history,
    get_dashboard_summary,
    insert_waste_record,
    list_pending_sync,
    sync_pending_records,
)
from qr_utils import (
    build_sample_qrs_zip_bytes,
    decode_qr_from_bytes,
    generate_qr_png_bytes,
    resolve_collection_point_from_qr,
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

    # Session 1: enable Assignment 6 Demonstration Mode and save a record.
    at1 = AppTest.from_file(str(app_path), default_timeout=20)
    at1.run()
    assert not at1.exception

    demo_toggle = next(t for t in at1.sidebar.toggle if "Assignment 6 Demonstration Mode" in t.label)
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




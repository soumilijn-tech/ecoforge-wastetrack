"""Automated tests for standalone qr_scanner_app.py without disturbing app.py."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
import qrcode
from PIL import Image
from streamlit.testing.v1 import AppTest

from config import DEMO_COLLECTION_POINTS
from qr_utils import generate_qr_png_bytes
import qr_scanner_app


def test_standalone_qr_scanner_sample_manual_and_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "standalone_qr.db"
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(db_file))
    app_path = Path(__file__).resolve().parent.parent / "qr_scanner_app.py"

    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception
    assert len(at.warning) >= 1

    # 1. Decode built-in Sample PNG via OpenCV button
    decode_btn = next(b for b in at.button if "Decode Sample PNG with OpenCV" in b.label)
    decode_btn.click().run()
    assert not at.exception
    assert len(at.success) >= 1
    assert at.session_state["standalone_scanned_point"]["qr_id"] == "JM-HWH-01"
    assert at.session_state["standalone_scanned_point"]["department"] == "Fibre Preparation"
    assert len(at.dataframe) >= 1

    # 2. Switch to Camera Scan mode and verify clean camera widget + HTTPS notice render
    at.radio[0].set_value("Camera Scan (OpenCV)").run()
    assert not at.exception
    assert any("HTTPS" in str(info.value) for info in at.info)

    # 3. Switch to Manual QR ID Fallback: invalid ID gives helpful error, valid ID resolves
    at.radio[0].set_value("Manual QR ID Fallback").run()
    at.text_input[0].set_value("BAD-QR-999")
    next(b for b in at.button if "Verify Typed QR ID" in b.label).click().run()
    assert len(at.error) >= 1
    assert "standalone_scanned_point" not in at.session_state

    at.text_input[0].set_value("JM-KOL-03")
    next(b for b in at.button if "Verify Typed QR ID" in b.label).click().run()
    assert not at.exception
    assert at.session_state["standalone_scanned_point"]["qr_id"] == "JM-KOL-03"
    assert at.session_state["standalone_scanned_point"]["department"] == "Weaving"
    assert at.session_state["standalone_scanned_point"]["default_waste_category"] == "Jute Caddies"

    # 4. Reset / Scan Again clears scan state & increments scan cycle
    prev_cycle = at.session_state["standalone_scan_cycle"]
    next(b for b in at.button if "Reset / Scan Again" in b.label).click().run()
    assert not at.exception
    assert "standalone_scanned_point" not in at.session_state
    assert at.session_state["standalone_scan_cycle"] == prev_cycle + 1


def test_standalone_qr_auto_decode_valid_corrupted_and_unregistered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "standalone_upload_check.db"
    monkeypatch.setenv("ECOFORGE_DB_PATH", str(db_file))
    app_path = Path(__file__).resolve().parent.parent / "qr_scanner_app.py"

    # Boot app once to seed DB cleanly
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception

    # Parse structured fields helper works cleanly on JSON and unregistered raw strings
    kol_pt = next(p for p in DEMO_COLLECTION_POINTS if p["qr_id"] == "JM-KOL-02")
    kol_png = generate_qr_png_bytes(kol_pt)

    # Corrupted image bytes return clean error
    buf_blank = io.BytesIO()
    Image.new("RGB", (120, 120), color=(255, 255, 255)).save(buf_blank, format="PNG")
    raw_blank, err_blank = qr_scanner_app.decode_qr_from_bytes(buf_blank.getvalue())
    assert raw_blank is None and err_blank is not None

    # Valid QR PNG for JM-KOL-02 decodes cleanly and extracts real fields
    raw_kol, err_kol = qr_scanner_app.decode_qr_from_bytes(kol_png)
    assert err_kol is None and raw_kol is not None
    pt_kol, msg_kol = qr_scanner_app.resolve_collection_point_from_qr(raw_kol, db_path=db_file)
    assert pt_kol is not None and pt_kol["department"] == "Spinning"
    df_fields = qr_scanner_app._parse_decoded_fields(raw_kol, pt_kol)
    assert "Spinning" in set(df_fields["Decoded Value"])
    assert "Broken Yarn" in set(df_fields["Decoded Value"])

    # Valid QR encoding an unregistered payload triggers clear error while exposing actual decoded text
    qr = qrcode.QRCode(box_size=8, border=3)
    qr.add_data("EXTERNAL-FACTORY-TAG-404")
    qr.make(fit=True)
    ubuf = io.BytesIO()
    qr.make_image(fill_color="#000000", back_color="#FFFFFF").save(ubuf, format="PNG")
    raw_ext, err_ext = qr_scanner_app.decode_qr_from_bytes(ubuf.getvalue())
    assert err_ext is None and raw_ext == "EXTERNAL-FACTORY-TAG-404"
    pt_ext, msg_ext = qr_scanner_app.resolve_collection_point_from_qr(raw_ext, db_path=db_file)
    assert pt_ext is None and "not registered" in msg_ext.lower()

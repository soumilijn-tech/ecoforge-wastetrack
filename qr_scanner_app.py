"""Standalone QR Code Scanner application for ECOFORGE – WasteTrack.

Launch independently:
    streamlit run qr_scanner_app.py
"""

from __future__ import annotations

import hashlib
import html
import json
from typing import Any

import pandas as pd
import streamlit as st

from config import (
    APP_NAME,
    APP_TAGLINE,
    CONCEPT_SCOPE,
    DEMO_COLLECTION_POINTS,
    SAMPLE_QR_DIR,
    get_category_meta,
    get_display_db_path,
    render_category_badge_html,
)
from db import fetch_waste_records, list_collection_points
from qr_utils import (
    build_sample_qrs_zip_bytes,
    decode_qr_from_bytes,
    extract_qr_id,
    resolve_collection_point_from_qr,
)
from seed_data import seed_database

st.set_page_config(
    page_title=f"{APP_NAME} • QR Code Scanner",
    page_icon="📷",
    layout="wide",
    initial_sidebar_state="collapsed",
)

_SCANNER_CSS = """
<style>
    .stApp {
        background-color: #F5F8F5;
        color: #1F2933;
    }
    .ecoforge-banner {
        background: linear-gradient(135deg, #1B5E20 0%, #2E7D32 65%, #37474F 100%);
        color: #FFFFFF;
        padding: 1.0rem 1.3rem;
        border-radius: 12px;
        margin-bottom: 0.85rem;
        box-shadow: 0 2px 8px rgba(27, 94, 32, 0.14);
    }
    .ecoforge-banner h2 {
        margin: 0;
        color: #FFFFFF;
        font-size: 1.42rem;
        font-weight: 700;
    }
    .ecoforge-banner p {
        margin: 0.25rem 0 0 0;
        color: #E8F5E9;
        font-size: 0.91rem;
    }
    .ecoforge-pill {
        display: inline-block;
        background: rgba(255, 255, 255, 0.18);
        border: 1px solid rgba(255, 255, 255, 0.35);
        color: #FFFFFF;
        padding: 0.15rem 0.62rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-top: 0.45rem;
    }
    .ecoforge-card {
        background-color: #FFFFFF;
        border: 1px solid #D1E3D3;
        border-left: 5px solid #2E7D32;
        border-radius: 10px;
        padding: 0.95rem 1.1rem;
        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
    }
    .ecoforge-badge {
        display: inline-block;
        background-color: #E8F5E9;
        color: #1B5E20;
        border: 1px solid #A5D6A7;
        padding: 0.16rem 0.6rem;
        border-radius: 6px;
        font-size: 0.78rem;
        font-weight: 700;
    }
    .scanner-frame {
        position: relative;
        background: linear-gradient(180deg, #0F172A 0%, #1E293B 100%);
        border: 1.5px solid #2E7D32;
        border-radius: 12px;
        padding: 0.85rem 1rem;
        margin-bottom: 0.75rem;
        color: #E2E8F0;
    }
    .scanner-reticle {
        border: 2px dashed rgba(74, 222, 128, 0.72);
        border-radius: 10px;
        padding: 0.65rem 0.85rem;
        background: rgba(15, 23, 42, 0.55);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.6rem;
        flex-wrap: wrap;
    }
    .scanner-status-ready {
        display: inline-block;
        background: #DCFCE7;
        color: #166534;
        border: 1px solid #4ADE80;
        border-radius: 999px;
        padding: 0.12rem 0.55rem;
        font-size: 0.74rem;
        font-weight: 700;
    }
    .scanner-status-verified {
        display: inline-block;
        background: #1B5E20;
        color: #FFFFFF;
        border: 1px solid #4ADE80;
        border-radius: 999px;
        padding: 0.12rem 0.55rem;
        font-size: 0.74rem;
        font-weight: 700;
    }
    .scanner-status-error {
        display: inline-block;
        background: #FEE2E2;
        color: #991B1B;
        border: 1px solid #F87171;
        border-radius: 999px;
        padding: 0.12rem 0.55rem;
        font-size: 0.74rem;
        font-weight: 700;
    }
    .detail-grid {
        margin-top: 0.55rem;
        font-size: 0.91rem;
        line-height: 1.55;
    }
    @media (max-width: 768px) {
        .stApp {
            overflow-x: hidden;
        }
        .ecoforge-banner {
            padding: 0.85rem 1rem;
        }
        .ecoforge-banner h2 {
            font-size: 1.18rem;
        }
        .stButton > button {
            min-height: 2.65rem;
        }
    }
</style>
"""


def _init_state() -> None:
    if not st.session_state.get("_standalone_qr_db_ready"):
        seed_database()
        st.session_state["_standalone_qr_db_ready"] = True
    if "standalone_scan_cycle" not in st.session_state:
        st.session_state["standalone_scan_cycle"] = 0


def reset_scanner_state() -> None:
    """Clear current scan results and increment widget cycle for a clean re-scan."""
    for key in (
        "standalone_scanned_point",
        "standalone_scan_method",
        "standalone_last_raw_qr",
        "standalone_scan_success",
        "standalone_scan_error",
        "standalone_raw_decoded_unregistered",
        "_last_processed_image_sig",
        "standalone_manual_qr_input",
    ):
        st.session_state.pop(key, None)
    st.session_state["standalone_scan_cycle"] = (
        int(st.session_state.get("standalone_scan_cycle", 0)) + 1
    )


def _record_resolution(raw_text: str, method: str) -> None:
    point, msg = resolve_collection_point_from_qr(raw_text)
    if point:
        st.session_state["standalone_scanned_point"] = point
        st.session_state["standalone_scan_method"] = method
        st.session_state["standalone_last_raw_qr"] = raw_text
        st.session_state["standalone_scan_success"] = f"{msg} Identified via {method}."
        st.session_state.pop("standalone_scan_error", None)
        st.session_state.pop("standalone_raw_decoded_unregistered", None)
    else:
        st.session_state["standalone_scan_error"] = msg
        st.session_state["standalone_raw_decoded_unregistered"] = raw_text
        st.session_state.pop("standalone_scanned_point", None)
        st.session_state.pop("standalone_scan_success", None)


def _process_image_bytes(image_bytes: bytes, source_tag: str, method: str) -> None:
    sig = f"{source_tag}:{len(image_bytes)}:{hashlib.sha256(image_bytes).hexdigest()[:16]}"
    if st.session_state.get("_last_processed_image_sig") == sig:
        return
    st.session_state["_last_processed_image_sig"] = sig

    raw_text, err = decode_qr_from_bytes(image_bytes)
    if err:
        st.session_state["standalone_scan_error"] = err
        st.session_state.pop("standalone_scanned_point", None)
        st.session_state.pop("standalone_scan_success", None)
        st.session_state.pop("standalone_raw_decoded_unregistered", None)
        return
    if raw_text:
        _record_resolution(raw_text, method)


def _parse_decoded_fields(raw_text: str, point: dict[str, Any] | None) -> pd.DataFrame:
    """Format decoded QR payload into a clean two-column structured DataFrame."""
    cleaned = (raw_text or "").strip()
    rows: list[dict[str, str]] = []
    parsed_json: dict[str, Any] | None = None
    if cleaned.startswith("{"):
        try:
            candidate = json.loads(cleaned)
            if isinstance(candidate, dict):
                parsed_json = candidate
        except json.JSONDecodeError:
            parsed_json = None

    if parsed_json:
        for k, v in parsed_json.items():
            rows.append({"Field": str(k), "Decoded Value": str(v)})
    else:
        rows.append({"Field": "extracted_qr_id", "Decoded Value": extract_qr_id(cleaned) or "N/A"})
        rows.append({"Field": "raw_qr_text", "Decoded Value": cleaned or "N/A"})

    if point:
        rows.extend(
            [
                {"Field": "default_waste_category", "Decoded Value": str(point["default_waste_category"])},
                {"Field": "default_storage_destination", "Decoded Value": str(point["default_storage_destination"])},
            ]
        )
    return pd.DataFrame(rows)


def _get_station_waste_summary(qr_id: str) -> dict[str, Any]:
    """Read actual recorded SQLite statistics for a scanned collection point without inventing data."""
    df = fetch_waste_records(search_text=qr_id)
    if not df.empty:
        df = df[df["qr_id"].astype(str).str.upper() == qr_id.strip().upper()].copy()
    if df.empty:
        return {"count": 0, "total_kg": 0.0, "demo_count": 0, "latest": None}

    df["measured_weight_kg"] = df["measured_weight_kg"].astype(float)
    latest_row = df.iloc[0].to_dict()
    return {
        "count": int(len(df)),
        "total_kg": round(float(df["measured_weight_kg"].sum()), 2),
        "demo_count": int((df["record_source"] == "SAMPLE_DEMO").sum()),
        "latest": latest_row,
    }


def render_standalone_qr_scanner() -> None:
    """Render the dedicated standalone QR Code Scanner interface."""
    _init_state()
    st.markdown(_SCANNER_CSS, unsafe_allow_html=True)

    with st.sidebar:
        st.markdown(f"### ♻️ {APP_NAME}")
        st.caption("Standalone QR Code Scanner Module")
        st.divider()
        st.info(
            "Dedicated QR verification utility matching the WasteTrack registry schema. "
            "QR codes identify collection point location, department, and default waste stream only."
        )
        st.caption(f"Registry Source: `{get_display_db_path()}`")

    st.markdown(
        f"""
        <div class="ecoforge-banner">
            <h2>♻️ {html.escape(APP_NAME)} &mdash; Standalone QR Code Scanner</h2>
            <p>{html.escape(APP_TAGLINE)} &bull; {html.escape(CONCEPT_SCOPE)}</p>
            <span class="ecoforge-pill">DEDICATED OPENCV QR SCANNER &bull; LIVE CAMERA &bull; IMAGE UPLOAD</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    points = list_collection_points()
    scanned = st.session_state.get("standalone_scanned_point")
    scan_error = st.session_state.get("standalone_scan_error")
    scan_success = st.session_state.get("standalone_scan_success")
    cycle = int(st.session_state.get("standalone_scan_cycle", 0))

    head_left, head_right = st.columns([3.4, 1.0])
    with head_left:
        st.subheader("QR Code Scanner")
        st.caption(
            "Scan a Jute Mill collection point QR code using OpenCV QRCodeDetector or upload a QR image. "
            "QR codes identify the collection point, department, and default waste category — never weight."
        )
    with head_right:
        st.write("")
        if st.button("Reset / Scan Again", key="standalone_reset_btn", use_container_width=True):
            reset_scanner_state()
            st.rerun()

    left_col, right_col = st.columns([1.25, 1.0], gap="large")

    with left_col:
        if scanned:
            status_badge = '<span class="scanner-status-verified">QR VERIFIED</span>'
            frame_msg = f"Verified {html.escape(scanned['qr_id'])} ({html.escape(scanned['city'])})"
        elif scan_error:
            status_badge = '<span class="scanner-status-error">SCAN ERROR</span>'
            frame_msg = "Check QR clarity, permissions, or try another registered label"
        else:
            status_badge = '<span class="scanner-status-ready">READY TO SCAN</span>'
            frame_msg = "Align mill collection station QR code cleanly inside the capture area"

        st.markdown(
            f"""
            <div class="scanner-frame">
                <div class="scanner-reticle">
                    <div>
                        <div style="font-size:0.78rem; font-weight:700; letter-spacing:0.04em; color:#86EFAC;">
                            [ &#x2316; ] OPTICAL QR SCANNER FRAME
                        </div>
                        <div style="font-size:0.82rem; color:#F1F5F9; margin-top:0.15rem;">{frame_msg}</div>
                    </div>
                    <div>{status_badge}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        scan_mode = st.radio(
            "Select Identification Method",
            options=[
                "Camera Scan (OpenCV)",
                "Upload QR Image (OpenCV)",
                "Manual QR ID Fallback",
            ],
            index=1,
            horizontal=True,
            key="standalone_scan_mode",
        )

        if scan_mode == "Camera Scan (OpenCV)":
            st.info(
                "Capture the collection point QR label using your device camera. "
                "Browser camera access requires HTTPS (enabled automatically on Streamlit Community Cloud) "
                "or localhost — click **Allow** when prompted. If camera access is unavailable or denied, "
                "switch to **Upload QR Image (OpenCV)** or **Manual QR ID Fallback**."
            )
            camera_file = st.camera_input(
                "Capture Collection Point QR Code",
                key=f"standalone_camera_input_{cycle}",
            )
            if camera_file is not None:
                _process_image_bytes(
                    camera_file.getvalue(), f"cam_{cycle}", "OpenCV Camera Scan"
                )

        elif scan_mode == "Upload QR Image (OpenCV)":
            uploaded = st.file_uploader(
                "Upload a QR Code image (PNG, JPG, JPEG)",
                type=["png", "jpg", "jpeg"],
                key=f"standalone_qr_uploader_{cycle}",
                help="Valid uploaded QR images are decoded automatically via OpenCV.",
            )
            if uploaded is not None:
                st.image(uploaded, caption=f"Uploaded: {uploaded.name}", width=210)
                _process_image_bytes(
                    uploaded.getvalue(), f"up_{cycle}_{uploaded.name}", "OpenCV Image Upload"
                )

            with st.expander("Test with Built-In Sample Jute Mill QR Codes (Demo)", expanded=True):
                st.caption(
                    "Select any Kolkata or Howrah demonstration QR code below to download or decode it "
                    "directly using OpenCV QRCodeDetector."
                )
                point_labels = {
                    f"{p['qr_id']} — {p['city']} ({p['department']})": p for p in points
                }
                selected_label = st.selectbox(
                    "Sample QR Label",
                    options=list(point_labels.keys()),
                    key="standalone_sample_qr_select",
                )
                selected_pt = point_labels[selected_label]
                qr_file = SAMPLE_QR_DIR / f"{selected_pt['qr_id']}.png"

                if qr_file.exists():
                    qr_bytes = qr_file.read_bytes()
                    c1, c2 = st.columns([1, 1.4])
                    with c1:
                        st.image(qr_bytes, width=175, caption=selected_pt["qr_id"])
                    with c2:
                        if st.button(
                            "Decode Sample PNG with OpenCV",
                            type="primary",
                            key="standalone_decode_sample_btn",
                            use_container_width=True,
                        ):
                            raw_text, err = decode_qr_from_bytes(qr_bytes)
                            if err:
                                st.session_state["standalone_scan_error"] = err
                                st.session_state.pop("standalone_scanned_point", None)
                            elif raw_text:
                                _record_resolution(raw_text, "OpenCV Sample QR Decode")
                            st.rerun()

                        st.download_button(
                            label=f"Download {selected_pt['qr_id']}.png",
                            data=qr_bytes,
                            file_name=f"{selected_pt['qr_id']}.png",
                            mime="image/png",
                            key="standalone_dl_single_qr",
                            use_container_width=True,
                        )
                        st.download_button(
                            label="Download All 8 Sample QR Codes (ZIP)",
                            data=build_sample_qrs_zip_bytes(points or DEMO_COLLECTION_POINTS),
                            file_name="ecoforge_sample_qr_codes.zip",
                            mime="application/zip",
                            key="standalone_dl_zip_qr",
                            use_container_width=True,
                        )

        else:
            st.info(
                "Use Manual QR ID Fallback if a printed mill QR label is damaged or camera scanning is unavailable."
            )
            manual_id = st.text_input(
                "Enter QR ID (e.g., JM-KOL-01 or JM-HWH-01)",
                placeholder="JM-KOL-01",
                key="standalone_manual_qr_input",
            )
            if st.button("Verify Typed QR ID", type="primary", key="standalone_verify_manual_btn"):
                _record_resolution(manual_id, "Manual QR ID Entry")
                st.rerun()

            st.markdown("**Or select from Registered Collection Points:**")
            dropdown_map = {
                f"{p['qr_id']} | {p['city']} | {p['collection_point_name']}": p
                for p in points
            }
            chosen = st.selectbox(
                "Registered Jute Mill Points",
                options=list(dropdown_map.keys()),
                key="standalone_manual_dropdown",
            )
            if st.button("Select Collection Point", key="standalone_pick_btn", use_container_width=True):
                pt = dropdown_map[chosen]
                _record_resolution(pt["qr_id"], "Manual Registry Fallback")
                st.rerun()

    # Read updated state after upload/camera auto-decode
    scanned = st.session_state.get("standalone_scanned_point")
    scan_error = st.session_state.get("standalone_scan_error")
    scan_success = st.session_state.get("standalone_scan_success")

    with right_col:
        st.markdown("#### Identified Collection Point")
        if scan_success and scanned:
            st.success(scan_success)
        if scan_error:
            st.error(scan_error)
            raw_unreg = st.session_state.get("standalone_raw_decoded_unregistered")
            if raw_unreg:
                with st.expander("Decoded Unregistered QR Data", expanded=True):
                    st.dataframe(
                        _parse_decoded_fields(raw_unreg, None),
                        use_container_width=True,
                        hide_index=True,
                    )
                    st.code(raw_unreg, language="text")

        if scanned:
            cat_meta = get_category_meta(scanned["default_waste_category"])
            cat_badge_html = render_category_badge_html(scanned["default_waste_category"])
            station_stats = _get_station_waste_summary(scanned["qr_id"])

            latest = station_stats["latest"]
            if latest:
                waste_detail_html = (
                    f"{station_stats['count']} SQLite record(s) totaling "
                    f"<strong>{station_stats['total_kg']:.2f} kg</strong> "
                    f"(Latest: {html.escape(str(latest['record_code']))} &bull; "
                    f"{float(latest['measured_weight_kg']):.2f} kg on {html.escape(str(latest['collected_at']))})"
                )
                if station_stats["demo_count"] > 0:
                    waste_detail_html += (
                        f" &mdash; <em>includes {station_stats['demo_count']} SAMPLE_DEMO entry/entries</em>"
                    )
            else:
                waste_detail_html = "No recorded waste batches stored for this QR station yet."

            st.markdown(
                f"""
                <div class="ecoforge-card">
                    <div class="ecoforge-badge">{html.escape(scanned['city'])} &bull; {html.escape(scanned['qr_id'])}</div>
                    <h4 style="margin:0.45rem 0 0.25rem 0; color:#1B5E20;">{html.escape(scanned['collection_point_name'])}</h4>
                    <div class="detail-grid">
                        <div><strong>Collection Location:</strong> {html.escape(scanned['mill_name'])} ({html.escape(scanned['city'])})</div>
                        <div><strong>Department:</strong> {html.escape(scanned['department'])}</div>
                        <div><strong>Production Stage:</strong> {html.escape(scanned['production_stage'])}</div>
                        <div style="margin:0.25rem 0;"><strong>Waste Category:</strong> {cat_badge_html}</div>
                        <div style="font-size:0.83rem; color:#4B5563; margin-bottom:0.2rem;">
                            <strong>Handling Guidance:</strong> {html.escape(cat_meta['handling_hint'])}
                        </div>
                        <div><strong>Default Destination:</strong> {html.escape(scanned['default_storage_destination'])}</div>
                        <div><strong>Station Waste Details:</strong> {waste_detail_html}</div>
                        <div style="margin-top:0.45rem; font-size:0.82rem; color:#4B5563;">
                            <strong>Identified via:</strong> {html.escape(str(st.session_state.get('standalone_scan_method', 'N/A')))}
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            raw_qr = st.session_state.get("standalone_last_raw_qr")
            if raw_qr:
                with st.expander("View Decoded QR Payload & Structured Fields", expanded=True):
                    st.dataframe(
                        _parse_decoded_fields(raw_qr, scanned),
                        use_container_width=True,
                        hide_index=True,
                    )
                    is_json = str(raw_qr).strip().startswith("{")
                    st.code(raw_qr, language="json" if is_json else "text")
        else:
            st.warning(
                "No collection point identified yet. Scan a QR code, upload an image, or use Manual QR ID Fallback on the left."
            )
            st.markdown(
                """
                **Available Demo QR IDs:**
                - **Kolkata:** `JM-KOL-01`, `JM-KOL-02`, `JM-KOL-03`, `JM-KOL-04`
                - **Howrah:** `JM-HWH-01`, `JM-HWH-02`, `JM-HWH-03`, `JM-HWH-04`
                """
            )


if __name__ == "__main__":
    render_standalone_qr_scanner()

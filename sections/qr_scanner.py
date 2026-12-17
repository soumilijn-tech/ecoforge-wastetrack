"""Section 1: QR Code Scanner (OpenCV QRCodeDetector + Manual QR ID Fallback)."""

from __future__ import annotations

from typing import Callable

import streamlit as st

from config import DEMO_COLLECTION_POINTS, SAMPLE_QR_DIR
from db import list_collection_points
from qr_utils import (
    build_sample_qrs_zip_bytes,
    decode_qr_from_bytes,
    resolve_collection_point_from_qr,
)


def _handle_decoded_payload(raw_text: str, method: str) -> None:
    point, msg = resolve_collection_point_from_qr(raw_text)
    if point:
        st.session_state["scanned_point"] = point
        st.session_state["scan_method"] = method
        st.session_state["last_raw_qr"] = raw_text
        st.success(f"{msg} Identified via {method}.")
    else:
        st.error(msg)


def render_qr_scanner(navigate_to: Callable[[str], None]) -> None:
    """Render Section 1: QR Code Scanner."""
    st.subheader("1. QR Code Scanner")
    st.caption(
        "Scan a Jute Mill collection point QR code using OpenCV QRCodeDetector or enter a QR ID manually. "
        "QR codes identify the collection point, department, and production stage only — "
        "they do not measure waste weight."
    )

    points = list_collection_points()
    left_col, right_col = st.columns([1.25, 1.0], gap="large")

    with left_col:
        scan_mode = st.radio(
            "Select Identification Method",
            options=[
                "Upload QR Image (OpenCV)",
                "Camera Scan (OpenCV)",
                "Manual QR ID Fallback",
            ],
            horizontal=True,
        )

        if scan_mode == "Camera Scan (OpenCV)":
            st.info(
                "Capture the collection point QR label using your device camera. "
                "Browser camera access requires HTTPS (enabled automatically on Streamlit Community Cloud) "
                "or localhost — click **Allow** when prompted. If camera access is unavailable or denied, "
                "use **Upload QR Image (OpenCV)** or **Manual QR ID Fallback**."
            )
            camera_file = st.camera_input("Capture Collection Point QR Code")
            if camera_file is not None:
                raw_text, err = decode_qr_from_bytes(camera_file.getvalue())
                if err:
                    st.error(err)
                elif raw_text:
                    _handle_decoded_payload(raw_text, "OpenCV Camera Scan")

        elif scan_mode == "Upload QR Image (OpenCV)":
            uploaded = st.file_uploader(
                "Upload a QR Code image (PNG, JPG, JPEG)",
                type=["png", "jpg", "jpeg"],
            )
            if uploaded is not None:
                st.image(uploaded, caption=f"Uploaded: {uploaded.name}", width=220)
                raw_text, err = decode_qr_from_bytes(uploaded.getvalue())
                if err:
                    st.error(err)
                elif raw_text:
                    _handle_decoded_payload(raw_text, "OpenCV Image Upload")

            with st.expander("Test with Built-In Sample Jute Mill QR Codes (Demo)", expanded=True):
                st.caption(
                    "Select any Kolkata or Howrah demonstration QR code below to download it "
                    "or run OpenCV QRCodeDetector directly on the sample PNG."
                )
                point_labels = {
                    f"{p['qr_id']} — {p['city']} ({p['department']})": p for p in points
                }
                selected_label = st.selectbox(
                    "Sample QR Label",
                    options=list(point_labels.keys()),
                    key="sample_qr_preview_select",
                )
                selected_pt = point_labels[selected_label]
                qr_file = SAMPLE_QR_DIR / f"{selected_pt['qr_id']}.png"

                if qr_file.exists():
                    qr_bytes = qr_file.read_bytes()
                    c1, c2 = st.columns([1, 1.4])
                    with c1:
                        st.image(qr_bytes, width=180, caption=selected_pt["qr_id"])
                    with c2:
                        if st.button(
                            "Decode Sample PNG with OpenCV",
                            type="primary",
                            use_container_width=True,
                        ):
                            raw_text, err = decode_qr_from_bytes(qr_bytes)
                            if err:
                                st.error(err)
                            elif raw_text:
                                _handle_decoded_payload(
                                    raw_text, "OpenCV Sample QR Decode"
                                )
                        st.download_button(
                            label=f"Download {selected_pt['qr_id']}.png",
                            data=qr_bytes,
                            file_name=f"{selected_pt['qr_id']}.png",
                            mime="image/png",
                            use_container_width=True,
                        )
                        st.download_button(
                            label="Download All 8 Sample QR Codes (ZIP)",
                            data=build_sample_qrs_zip_bytes(
                                points or DEMO_COLLECTION_POINTS
                            ),
                            file_name="ecoforge_sample_qr_codes.zip",
                            mime="application/zip",
                            use_container_width=True,
                        )

        else:
            st.info(
                "Use Manual QR ID Fallback if the QR label is damaged or camera scanning is unavailable."
            )
            manual_id = st.text_input(
                "Enter QR ID (e.g., JM-KOL-01 or JM-HWH-01)",
                placeholder="JM-KOL-01",
            )
            if st.button("Verify Typed QR ID", type="primary"):
                _handle_decoded_payload(manual_id, "Manual QR ID Entry")

            st.markdown("**Or select from Registered Collection Points:**")
            dropdown_map = {
                f"{p['qr_id']} | {p['city']} | {p['collection_point_name']}": p
                for p in points
            }
            chosen = st.selectbox(
                "Registered Jute Mill Points",
                options=list(dropdown_map.keys()),
                key="manual_point_dropdown",
            )
            if st.button("Select Collection Point", use_container_width=True):
                pt = dropdown_map[chosen]
                _handle_decoded_payload(pt["qr_id"], "Manual Registry Fallback")

    with right_col:
        st.markdown("#### Identified Collection Point")
        scanned = st.session_state.get("scanned_point")
        if scanned:
            st.markdown(
                f"""
                <div class="ecoforge-card">
                    <div class="ecoforge-badge">{scanned['city']} &bull; {scanned['qr_id']}</div>
                    <h4 style="margin:0.4rem 0 0.2rem 0; color:#1B5E20;">{scanned['collection_point_name']}</h4>
                    <p style="margin:0.15rem 0;"><strong>Mill Unit:</strong> {scanned['mill_name']}</p>
                    <p style="margin:0.15rem 0;"><strong>Department:</strong> {scanned['department']}</p>
                    <p style="margin:0.15rem 0;"><strong>Production Stage:</strong> {scanned['production_stage']}</p>
                    <p style="margin:0.15rem 0;"><strong>Default Category:</strong> {scanned['default_waste_category']}</p>
                    <p style="margin:0.15rem 0;"><strong>Default Destination:</strong> {scanned['default_storage_destination']}</p>
                    <p style="margin:0.4rem 0 0 0; font-size:0.82rem; color:#4B5563;">
                        Identified via: {st.session_state.get('scan_method', 'N/A')}
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.session_state.get("last_raw_qr"):
                with st.expander("View Decoded QR Payload"):
                    st.code(st.session_state["last_raw_qr"], language="json")

            st.write("")
            if st.button(
                "Proceed to Step 2: Waste Weighing →",
                type="primary",
                use_container_width=True,
            ):
                navigate_to("Waste Weighing")
        else:
            st.warning(
                "No collection point identified yet. Scan a QR code or use Manual QR ID Fallback on the left."
            )
            st.markdown(
                """
                **Available Demo QR IDs:**
                - **Kolkata:** `JM-KOL-01`, `JM-KOL-02`, `JM-KOL-03`, `JM-KOL-04`
                - **Howrah:** `JM-HWH-01`, `JM-HWH-02`, `JM-HWH-03`, `JM-HWH-04`
                """
            )

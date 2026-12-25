"""Section 3: Waste Recording (Mobile-Responsive Form, SQLite Storage & Simulated Offline Queue)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Callable

import streamlit as st

from config import (
    COLLECTION_STATUSES,
    DEPARTMENTS,
    HIGH_WEIGHT_WARNING_KG,
    MAX_SINGLE_WEIGHT_KG,
    RECOVERY_STREAMS,
    SHIFTS,
    STORAGE_DESTINATIONS,
    WASTE_CATEGORIES,
    WEIGHT_UNITS,
    convert_weight_to_kg,
    get_category_meta,
    normalize_department,
    normalize_waste_category,
    render_category_badge_html,
)
from db import (
    clear_synced_queue_history,
    enqueue_offline_record,
    insert_waste_record,
    list_collection_points,
    list_pending_sync,
    save_photo_evidence,
    sync_pending_records,
)


def render_waste_recording(navigate_to: Callable[[str], None]) -> None:
    """Render Section 3: Waste Recording and Simulated Offline Queue."""
    st.subheader("3. Waste Recording")
    st.caption(
        "Complete mobile-ready waste recording with collection timestamp, department, "
        "production stage, and storage/handling destination."
    )

    is_offline = bool(st.session_state.get("offline_mode", False))
    if is_offline:
        st.warning(
            "**SIMULATED OFFLINE MODE ACTIVE (Prototype):** Connectivity to central SQLite storage is paused. "
            "New submissions will enter the **simulated pending-record queue** instead of `waste_records`. "
            "*(Prototype note: This Streamlit toggle simulates an offline queue inside the app; "
            "it is distinct from genuine browser Service Worker / IndexedDB offline storage.)*"
        )
    else:
        st.success(
            "**ONLINE MODE:** Validated submissions are written directly to SQLite storage (`waste_records`)."
        )

    receipt = st.session_state.get("last_submission_receipt")
    if receipt:
        with st.container(border=True):
            if receipt["mode"] == "ONLINE_SAVED":
                st.success(
                    f"Saved to SQLite! Record ID: **{receipt['record_code']}** | "
                    f"{receipt['qr_id']} | {receipt['category']} | **{receipt['weight']:.2f} kg**"
                )
            else:
                st.info(
                    f"Queued in Simulated Offline Queue (`tx={receipt['tx_id'][:8]}...`) | "
                    f"{receipt['qr_id']} | {receipt['category']} | **{receipt['weight']:.2f} kg**"
                )
            nav1, nav2, nav3 = st.columns([1.3, 1.3, 0.8])
            with nav1:
                if st.button(
                    "View in Step 4: Waste Records →",
                    use_container_width=True,
                    key="step3_receipt_step4",
                ):
                    navigate_to("Waste Records")
            with nav2:
                if st.button(
                    "Open Step 5: Supervisor Dashboard →",
                    use_container_width=True,
                    key="step3_receipt_step5",
                ):
                    navigate_to("Supervisor Dashboard")
            with nav3:
                if st.button(
                    "Dismiss",
                    use_container_width=True,
                    key="step3_receipt_dismiss",
                ):
                    st.session_state.pop("last_submission_receipt", None)
                    st.rerun()

    points = list_collection_points()
    scanned = st.session_state.get("scanned_point")
    weighed = st.session_state.get("weighed_payload")

    if not scanned:
        st.info(
            "Tip: Normally you reach this step via Step 1 (QR Code Scanner) and Step 2 (Waste Weighing). "
            "You can still select a registered point below or return to Step 1."
        )
        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("← Go to Step 1: QR Code Scanner", use_container_width=True):
                navigate_to("QR Code Scanner")
        with col_b:
            if st.button("Go to Step 2: Waste Weighing", use_container_width=True):
                navigate_to("Waste Weighing")

    point_options = {
        f"{p['qr_id']} | {p['city']} | {p['collection_point_name']}": p for p in points
    }
    default_label = next(iter(point_options.keys()))
    if scanned:
        for lbl, pt in point_options.items():
            if pt["qr_id"] == scanned["qr_id"]:
                default_label = lbl
                break
        if st.session_state.get("_last_synced_qr_for_recording") != scanned["qr_id"]:
            st.session_state["recording_point_select"] = default_label
            st.session_state["_last_synced_qr_for_recording"] = scanned["qr_id"]

    selected_label = st.selectbox(
        "Collection Point (QR Verified)",
        options=list(point_options.keys()),
        index=list(point_options.keys()).index(default_label),
        key="recording_point_select",
    )
    active_point = point_options[selected_label]

    if "draft_tx_id" not in st.session_state:
        st.session_state["draft_tx_id"] = str(uuid.uuid4())

    default_category = normalize_waste_category(
        weighed["waste_category"]
        if weighed and weighed.get("qr_id") == active_point["qr_id"]
        else active_point["default_waste_category"]
    )
    if default_category not in WASTE_CATEGORIES:
        default_category = WASTE_CATEGORIES[0]

    default_stream = get_category_meta(default_category)["recovery_stream"]

    default_weight = (
        float(weighed["measured_weight_kg"])
        if weighed and weighed.get("qr_id") == active_point["qr_id"]
        else 0.0
    )

    if default_weight > HIGH_WEIGHT_WARNING_KG:
        st.warning(
            f"High single-entry weight ({default_weight:.2f} kg) carried from Step 2. "
            "Please verify tare weight on the scale before submitting."
        )

    st.markdown(
        f"<div style='margin-bottom:0.5rem;'>Active Segregation Preview: {render_category_badge_html(default_category)}</div>",
        unsafe_allow_html=True,
    )

    dept_options = list(dict.fromkeys([*DEPARTMENTS, *(normalize_department(p["department"]) for p in points)]))
    active_dept = normalize_department(active_point["department"])
    stage_options = sorted({p["production_stage"] for p in points})

    carried_unit = (
        str(weighed.get("entered_unit") or "kg")
        if weighed and weighed.get("qr_id") == active_point["qr_id"]
        else "kg"
    )
    if st.session_state.get("_last_weighed_verified_at") != (
        weighed.get("verified_at") if weighed else None
    ):
        st.session_state["recording_weight_unit"] = (
            carried_unit if carried_unit in WEIGHT_UNITS else "kg"
        )
        st.session_state["_last_weighed_verified_at"] = (
            weighed.get("verified_at") if weighed else None
        )

    rec_unit = st.radio(
        "Recording Weight Unit",
        options=WEIGHT_UNITS,
        horizontal=True,
        key="recording_weight_unit",
        help="Enter weight in kilograms (kg) or grams (g); SQLite normalizes and stores all totals in kg.",
    )
    rec_max = float(MAX_SINGLE_WEIGHT_KG * 1000.0) if rec_unit == "g" else float(MAX_SINGLE_WEIGHT_KG)
    rec_step = 50.0 if rec_unit == "g" else 0.5
    rec_fmt = "%.0f" if rec_unit == "g" else "%.2f"
    rec_default_val = (
        round(default_weight * 1000.0, 0) if rec_unit == "g" else default_weight
    )

    with st.form("waste_recording_form"):
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            waste_category = st.selectbox(
                "Waste Category",
                options=WASTE_CATEGORIES,
                index=WASTE_CATEGORIES.index(default_category),
            )
            recovery_stream = st.selectbox(
                "Reuse / Recycling Classification",
                options=RECOVERY_STREAMS,
                index=RECOVERY_STREAMS.index(default_stream),
                help="Auto-matched to waste category; adjust only if contamination changes recovery potential.",
            )
            department = st.selectbox(
                "Department",
                options=dept_options,
                index=dept_options.index(active_dept),
            )
            collection_date = st.date_input(
                "Collection Date",
                value=datetime.now().date(),
            )
            storage_idx = (
                STORAGE_DESTINATIONS.index(active_point["default_storage_destination"])
                if active_point["default_storage_destination"] in STORAGE_DESTINATIONS
                else 0
            )
            storage_destination = st.selectbox(
                "Storage / Handling Destination",
                options=STORAGE_DESTINATIONS,
                index=storage_idx,
            )

        with c2:
            measured_weight = st.number_input(
                f"Actual Measured Weight ({rec_unit})",
                min_value=0.0,
                max_value=rec_max,
                value=float(rec_default_val),
                step=rec_step,
                format=rec_fmt,
            )
            if rec_unit == "g":
                st.caption(
                    f"Converted SQLite weight: **{convert_weight_to_kg(measured_weight, 'g'):.3f} kg**"
                )
            collection_status = st.selectbox(
                "Collection Status",
                options=COLLECTION_STATUSES,
                index=0,
                help="Mark Pending Pickup if waste bin still awaits transport, or Needs Verification for supervisor check.",
            )
            production_stage = st.selectbox(
                "Production Stage",
                options=stage_options,
                index=stage_options.index(active_point["production_stage"]),
            )
            collection_time = st.time_input(
                "Collection Time",
                value=datetime.now().time().replace(second=0, microsecond=0),
            )
            shift = st.selectbox("Mill Shift", options=SHIFTS)

        c3, c4 = st.columns(2, gap="medium")
        with c3:
            operator_name = st.text_input(
                "Operator / Recorder Name",
                value="[Demo] Floor Operator",
            )
        with c4:
            notes = st.text_input(
                "Notes (Optional)",
                placeholder="e.g., Moisture checked, bundled for fibre recovery",
            )

        photo_file = st.file_uploader(
            "Upload Photo Evidence of Collected Waste (Optional PNG/JPG)",
            type=["png", "jpg", "jpeg"],
            help="Attach a photograph of the weighed jute waste batch for supervisor verification.",
        )

        submit_label = (
            "Queue Record (Simulated Offline)"
            if is_offline
            else "Submit & Save Waste Record to SQLite"
        )
        submitted = st.form_submit_button(
            submit_label,
            type="primary",
            use_container_width=True,
        )

    with st.expander("Or Capture Waste Photo Using Device Camera"):
        cam_photo = st.camera_input(
            "Capture Photo Evidence",
            key="waste_recording_cam_photo",
            help="Requires HTTPS (Streamlit Community Cloud) or localhost camera access.",
        )
        if cam_photo is not None:
            st.image(cam_photo, caption="Captured Photo Ready to Attach", width=220)
            st.session_state["_pending_cam_photo"] = {
                "bytes": cam_photo.getvalue(),
                "name": "camera_evidence.jpg",
            }

    if submitted:
        weight_kg = convert_weight_to_kg(measured_weight, rec_unit)
        if measured_weight <= 0 or weight_kg <= 0:
            st.error("Actual measured weight must be greater than 0.00 kg (minimum 1 g).")
        elif not operator_name.strip():
            st.error("Operator / Recorder name is required.")
        else:
            saved_photo_name = ""
            chosen_photo_bytes = None
            chosen_photo_name = "evidence.jpg"
            if photo_file is not None:
                chosen_photo_bytes = photo_file.getvalue()
                chosen_photo_name = photo_file.name
            elif st.session_state.get("_pending_cam_photo"):
                chosen_photo_bytes = st.session_state["_pending_cam_photo"]["bytes"]
                chosen_photo_name = st.session_state["_pending_cam_photo"]["name"]

            if chosen_photo_bytes is not None:
                ok_photo, photo_res = save_photo_evidence(
                    chosen_photo_bytes, chosen_photo_name
                )
                if not ok_photo:
                    st.error(photo_res)
                    return
                saved_photo_name = photo_res

            collected_at = f"{collection_date.isoformat()} {collection_time.strftime('%H:%M')}"
            record_payload = {
                "client_tx_id": st.session_state["draft_tx_id"],
                "qr_id": active_point["qr_id"],
                "mill_name": active_point["mill_name"],
                "city": active_point["city"],
                "collection_point_name": active_point["collection_point_name"],
                "department": department,
                "production_stage": production_stage,
                "waste_category": waste_category,
                "recovery_stream": recovery_stream,
                "measured_weight_kg": weight_kg,
                "collected_at": collected_at,
                "storage_destination": storage_destination,
                "collection_status": collection_status,
                "photo_path": saved_photo_name,
                "operator_name": operator_name.strip(),
                "shift": shift,
                "notes": notes.strip(),
                "record_source": "LIVE_ENTRY",
            }

            if is_offline:
                ok, result = enqueue_offline_record(record_payload)
                if ok:
                    st.session_state["last_submission_receipt"] = {
                        "mode": "OFFLINE_QUEUED",
                        "tx_id": result,
                        "qr_id": active_point["qr_id"],
                        "weight": record_payload["measured_weight_kg"],
                        "category": waste_category,
                    }
                    st.session_state["draft_tx_id"] = str(uuid.uuid4())
                    st.session_state.pop("weighed_payload", None)
                    st.session_state.pop("_pending_cam_photo", None)
                    st.rerun()
                else:
                    st.warning(result)
            else:
                ok, status, created = insert_waste_record(record_payload)
                if ok and created:
                    st.session_state["last_submission_receipt"] = {
                        "mode": "ONLINE_SAVED",
                        "record_code": created["record_code"],
                        "tx_id": created["client_tx_id"],
                        "qr_id": created["qr_id"],
                        "weight": created["measured_weight_kg"],
                        "category": created["waste_category"],
                    }
                    st.session_state["draft_tx_id"] = str(uuid.uuid4())
                    st.session_state.pop("weighed_payload", None)
                    st.session_state.pop("_pending_cam_photo", None)
                    st.rerun()
                elif status == "DUPLICATE":
                    st.warning(
                        "Duplicate submission prevented: this transaction ID or identical collection entry is already saved in SQLite."
                    )
                else:
                    st.error(status)

    st.divider()
    st.markdown("#### Unexpected Situation: Simulated Pending-Record Queue & Sync")
    pending_items = list_pending_sync(status_filter="PENDING")
    all_queue = list_pending_sync(status_filter=None)

    q_col1, q_col2, q_col3 = st.columns(3)
    q_col1.metric("Pending Offline Records", len(pending_items))
    q_col2.metric(
        "Synced From Queue",
        sum(1 for item in all_queue if item["sync_status"] == "SYNCED"),
    )
    q_col3.metric(
        "Duplicates Prevented",
        sum(1 for item in all_queue if item["sync_status"] == "DUPLICATE_SKIPPED"),
    )

    if pending_items:
        for item in pending_items:
            p = item["payload"]
            st.markdown(
                f"- **PENDING** `{item['client_tx_id'][:8]}...` | **{p['qr_id']}** ({p['city']}) | "
                f"{p['waste_category']} — **{p['measured_weight_kg']} kg** | Queued at `{item['queued_at']}`"
            )

        sync_col, dup_col = st.columns(2)
        with sync_col:
            if is_offline:
                st.button(
                    "Sync Pending Records (Switch to Online in Sidebar First)",
                    disabled=True,
                    use_container_width=True,
                )
            else:
                if st.button(
                    "Sync Pending Records to SQLite Now",
                    type="primary",
                    use_container_width=True,
                ):
                    summary = sync_pending_records()
                    st.success(
                        f"Sync complete: {summary['synced']} synced, "
                        f"{summary['duplicates_prevented']} duplicates prevented, "
                        f"{summary['remaining_pending']} remaining."
                    )
                    st.rerun()
        with dup_col:
            if st.button(
                "Test Duplicate Queue Prevention",
                use_container_width=True,
                help="Attempts to re-queue the first pending item using the same client_tx_id.",
            ):
                ok, msg = enqueue_offline_record(pending_items[0]["payload"])
                if not ok:
                    st.info(f"Duplicate prevention verified: {msg}")
    else:
        st.caption("No records waiting in the simulated pending queue.")

    if all_queue and not pending_items:
        if st.button("Clear Completed Sync Log"):
            clear_synced_queue_history()
            st.rerun()

"""Section 4: Waste Records (Search, Filter, Sorting, Photo Evidence & Authorised Edit History)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

import streamlit as st

from config import (
    COLLECTION_STATUSES,
    DEPARTMENTS,
    RECOVERY_STREAMS,
    STORAGE_DESTINATIONS,
    WASTE_CATEGORIES,
    is_supervisor_pin_configured,
    normalize_department,
    render_category_badge_html,
)
from db import (
    apply_authorised_correction,
    fetch_waste_records,
    get_all_correction_history,
    get_correction_history,
    get_record_by_id,
    list_collection_points,
    load_photo_bytes,
    restore_waste_record,
    save_photo_evidence,
    soft_delete_waste_record,
    update_record_photo,
)


_FILTER_DEFAULTS = {
    "records_filter_search": "",
    "records_filter_city": "All",
    "records_filter_dept": "All",
    "records_filter_cat": "All",
    "records_filter_stream": "All",
    "records_filter_status": "All",
    "records_filter_source": "All",
    "records_filter_sort": "Newest First",
    "records_filter_use_date": False,
}


def _reset_records_filters() -> None:
    """Reset all Step 4 search, dropdown, sort, and date filters safely."""
    for key, default_val in _FILTER_DEFAULTS.items():
        st.session_state[key] = default_val
    st.session_state.pop("records_filter_start_date", None)
    st.session_state.pop("records_filter_end_date", None)


def render_waste_records(navigate_to: Callable[[str], None]) -> None:
    """Render Section 4: Waste Records."""
    st.subheader("4. Waste Records")
    st.caption(
        "Search, filter, and sort SQLite waste records, inspect attached photo evidence, "
        "and apply supervisor-authorised corrections with full edit history."
    )

    points = list_collection_points()
    departments = list(
        dict.fromkeys([*DEPARTMENTS, *(normalize_department(p["department"]) for p in points)])
    )
    cities = sorted({p["city"] for p in points})

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.6, 1, 1, 1])
        with f1:
            search_text = st.text_input(
                "Search (Record ID, QR ID, Mill, Operator, Destination)",
                placeholder="e.g., WT-0001 or JM-KOL-01",
                key="records_filter_search",
            )
        with f2:
            city_filter = st.selectbox("City", ["All", *cities], key="records_filter_city")
        with f3:
            dept_filter = st.selectbox("Department", ["All", *departments], key="records_filter_dept")
        with f4:
            cat_filter = st.selectbox("Waste Category", ["All", *WASTE_CATEGORIES], key="records_filter_cat")

        d1, d2, d3, d4 = st.columns(4)
        with d1:
            stream_filter = st.selectbox("Recovery Stream", ["All", *RECOVERY_STREAMS], key="records_filter_stream")
        with d2:
            status_filter = st.selectbox("Collection Status", ["All", *COLLECTION_STATUSES], key="records_filter_status")
        with d3:
            source_filter = st.selectbox(
                "Record Source",
                ["All", "SAMPLE_DEMO", "LIVE_ENTRY", "OFFLINE_SYNCED"],
                key="records_filter_source",
            )
        with d4:
            sort_by = st.selectbox(
                "Sort Records By",
                ["Newest First", "Oldest First", "Highest Weight (kg)", "Lowest Weight (kg)"],
                key="records_filter_sort",
            )

        active_filters = sum(
            [
                bool(search_text.strip()),
                city_filter != "All",
                dept_filter != "All",
                cat_filter != "All",
                stream_filter != "All",
                status_filter != "All",
                source_filter != "All",
            ]
        )

        dt1, dt2, dt3 = st.columns([1.15, 1.85, 1.0])
        with dt1:
            use_date_filter = st.checkbox(
                "Filter by Collection Date Range",
                value=False,
                key="records_filter_use_date",
            )
        if use_date_filter:
            active_filters += 1
        with dt2:
            start_date_str = None
            end_date_str = None
            date_range_invalid = False
            if use_date_filter:
                today = datetime.now().date()
                c_start, c_end = st.columns(2)
                with c_start:
                    start_date = st.date_input(
                        "From",
                        value=today - timedelta(days=7),
                        key="records_filter_start_date",
                    )
                with c_end:
                    end_date = st.date_input(
                        "To",
                        value=today,
                        key="records_filter_end_date",
                    )
                if start_date > end_date:
                    date_range_invalid = True
                start_date_str = start_date.isoformat()
                end_date_str = end_date.isoformat()
            elif active_filters > 0:
                st.caption(f"**{active_filters} active filter(s)** narrowing the record list.")
            else:
                st.caption("Showing all active records (no filters applied).")
        with dt3:
            st.button(
                "Reset All Filters",
                on_click=_reset_records_filters,
                disabled=(active_filters == 0 and sort_by == "Newest First"),
                use_container_width=True,
                key="records_reset_filters_top",
            )

    if date_range_invalid:
        st.warning("Invalid date range: 'From' date cannot be after 'To' date.")
        return

    df = fetch_waste_records(
        search_text=search_text,
        city=city_filter,
        department=dept_filter,
        category=cat_filter,
        source=source_filter,
        recovery_stream=stream_filter,
        collection_status=status_filter,
        start_date=start_date_str,
        end_date=end_date_str,
        sort_by=sort_by,
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Matching Records", len(df))
    total_filtered_kg = round(float(df["measured_weight_kg"].sum()), 2) if not df.empty else 0.0
    m2.metric("Matching Weight", f"{total_filtered_kg:,.2f} kg")
    corrected_count = int(df["is_corrected"].sum()) if not df.empty else 0
    m3.metric("Edited Records", corrected_count)
    photo_count = (
        int(df["photo_path"].fillna("").str.strip().ne("").sum())
        if not df.empty and "photo_path" in df.columns
        else 0
    )
    m4.metric("With Photo Evidence", photo_count)

    if df.empty:
        if active_filters > 0:
            st.warning(
                f"No records match your {active_filters} active filter(s). "
                "Reset filters to view saved waste entries."
            )
            e1, e2 = st.columns(2)
            with e1:
                st.button(
                    "Reset All Filters",
                    type="primary",
                    on_click=_reset_records_filters,
                    use_container_width=True,
                    key="records_reset_filters_empty",
                )
            with e2:
                if st.button("Record New Waste Entry →", use_container_width=True):
                    navigate_to("QR Code Scanner")
        else:
            st.info("No active waste records stored yet.")
            if st.button("Record New Waste Entry →", type="primary"):
                navigate_to("QR Code Scanner")
        return

    display_df = df[
        [
            "record_code",
            "collected_at",
            "city",
            "qr_id",
            "department",
            "waste_category",
            "recovery_stream",
            "measured_weight_kg",
            "collection_status",
            "photo_path",
            "record_source",
            "is_corrected",
        ]
    ].rename(
        columns={
            "record_code": "Record ID",
            "collected_at": "Collected At",
            "city": "City",
            "qr_id": "QR ID",
            "department": "Department",
            "waste_category": "Waste Category",
            "recovery_stream": "Recovery Stream",
            "measured_weight_kg": "Weight (kg)",
            "collection_status": "Status",
            "photo_path": "Photo",
            "record_source": "Source",
            "is_corrected": "Edited",
        }
    )
    display_df["Photo"] = display_df["Photo"].fillna("").str.strip().ne("").map({True: "Yes", False: "No"})
    display_df["Edited"] = display_df["Edited"].map({1: "Yes", 0: "No"})

    st.dataframe(display_df, use_container_width=True, hide_index=True)

    st.divider()
    detail_col, edit_col = st.columns([1.05, 1.0], gap="large")

    record_choices = {
        f"{row['record_code']} | {row['qr_id']} | {row['waste_category']} ({row['measured_weight_kg']} kg)": int(
            row["id"]
        )
        for _, row in df.iterrows()
    }
    selected_rec_label = st.selectbox(
        "Select a Record to Inspect or Correct",
        options=list(record_choices.keys()),
    )
    selected_id = record_choices[selected_rec_label]
    rec = get_record_by_id(selected_id)

    if rec:
        with detail_col:
            st.markdown("#### Individual Record Details")
            cat_badge = render_category_badge_html(rec["waste_category"])
            st.markdown(
                f"""
                <div class="ecoforge-card">
                    <div class="ecoforge-badge">{rec['record_code']} &bull; {rec['record_source']}</div>
                    <div style="margin:0.45rem 0;">{cat_badge}</div>
                    <p style="margin:0.25rem 0 0.15rem 0;"><strong>Mill Unit:</strong> {rec['mill_name']} ({rec['city']})</p>
                    <p style="margin:0.15rem 0;"><strong>Collection Point:</strong> {rec['qr_id']} &mdash; {rec['collection_point_name']}</p>
                    <p style="margin:0.15rem 0;"><strong>Department / Stage:</strong> {rec['department']} &rarr; {rec['production_stage']}</p>
                    <p style="margin:0.15rem 0;"><strong>Measured Weight:</strong> {float(rec['measured_weight_kg']):.2f} kg</p>
                    <p style="margin:0.15rem 0;"><strong>Recovery Stream:</strong> {rec.get('recovery_stream') or 'N/A'}</p>
                    <p style="margin:0.15rem 0;"><strong>Collection Status:</strong> {rec.get('collection_status') or 'Collected'}</p>
                    <p style="margin:0.15rem 0;"><strong>Collected At:</strong> {rec['collected_at']} ({rec['shift']})</p>
                    <p style="margin:0.15rem 0;"><strong>Storage Destination:</strong> {rec['storage_destination']}</p>
                    <p style="margin:0.15rem 0;"><strong>Operator:</strong> {rec['operator_name']}</p>
                    <p style="margin:0.15rem 0;"><strong>Notes:</strong> {rec['notes'] or '—'}</p>
                    <p style="margin:0.35rem 0 0 0; font-size:0.8rem; color:#4B5563;">
                        Tx ID: <code>{rec['client_tx_id']}</code> | Updated: {rec['updated_at']}
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.write("")
            st.markdown("**Photo Evidence Attachment**")
            photo_bytes = load_photo_bytes(rec.get("photo_path", ""))
            if photo_bytes:
                st.image(
                    photo_bytes,
                    caption=f"Attached Photo ({rec['record_code']})",
                    width=280,
                )
            else:
                st.caption("No photo evidence attached to this record yet.")

            with st.expander("Attach or Replace Photo Evidence"):
                new_photo = st.file_uploader(
                    "Upload Photo (PNG/JPG/JPEG)",
                    type=["png", "jpg", "jpeg"],
                    key=f"attach_photo_{rec['id']}",
                )
                if new_photo is not None and st.button(
                    "Save Photo to Record", key=f"save_photo_btn_{rec['id']}"
                ):
                    ok_p, p_res = save_photo_evidence(new_photo.getvalue(), new_photo.name)
                    if ok_p:
                        ok_upd, msg_upd = update_record_photo(rec["id"], p_res)
                        if ok_upd:
                            st.success(msg_upd)
                            st.rerun()
                        else:
                            st.error(msg_upd)
                    else:
                        st.error(p_res)

            history = get_correction_history(rec["id"])
            if history:
                st.markdown("**Record Audit History:**")
                for h in history:
                    action = h.get("action_type") or "EDIT"
                    stream_note = (
                        f", Stream `{h['old_recovery_stream']}` → `{h['new_recovery_stream']}`"
                        if h.get("old_recovery_stream") != h.get("new_recovery_stream")
                        and h.get("new_recovery_stream")
                        else ""
                    )
                    status_note = (
                        f", Status `{h['old_collection_status']}` → `{h['new_collection_status']}`"
                        if h.get("old_collection_status") != h.get("new_collection_status")
                        and h.get("new_collection_status")
                        else ""
                    )
                    st.caption(
                        f"[{h['corrected_at']}] **[{action}] {h['supervisor_name']}**: "
                        f"Category `{h['old_category']}` → `{h['new_category']}`, "
                        f"Weight `{h['old_weight_kg']} kg` → `{h['new_weight_kg']} kg`"
                        f"{stream_note}{status_note} | Reason: {h['reason']}"
                    )

        with edit_col:
            edit_tab, delete_tab = st.tabs(
                ["Authorised Record Edit", "Safe Archive / Delete"]
            )
            pin_configured = is_supervisor_pin_configured()

            with edit_tab:
                if pin_configured:
                    st.caption(
                        "Edits require supervisor authorisation (via `ECOFORGE_SUPERVISOR_PIN` / "
                        "Streamlit Secrets) and write a permanent audit entry."
                    )
                else:
                    st.warning(
                        "Supervisor correction PIN is not configured. Add `ECOFORGE_SUPERVISOR_PIN` to "
                        "Streamlit Community Cloud Secrets, `.streamlit/secrets.toml`, or environment variables."
                    )
                with st.form(f"correction_form_{rec['id']}"):
                    cat_idx = (
                        WASTE_CATEGORIES.index(rec["waste_category"])
                        if rec["waste_category"] in WASTE_CATEGORIES
                        else 0
                    )
                    new_category = st.selectbox(
                        "Corrected Waste Category",
                        options=WASTE_CATEGORIES,
                        index=cat_idx,
                    )
                    curr_stream = rec.get("recovery_stream") or RECOVERY_STREAMS[0]
                    stream_idx = (
                        RECOVERY_STREAMS.index(curr_stream)
                        if curr_stream in RECOVERY_STREAMS
                        else 0
                    )
                    new_stream = st.selectbox(
                        "Corrected Recovery Stream",
                        options=RECOVERY_STREAMS,
                        index=stream_idx,
                    )
                    new_weight = st.number_input(
                        "Corrected Measured Weight (kg)",
                        min_value=0.01,
                        max_value=2500.0,
                        value=float(rec["measured_weight_kg"]),
                        step=0.5,
                        format="%.2f",
                    )
                    curr_status = rec.get("collection_status") or COLLECTION_STATUSES[0]
                    status_idx = (
                        COLLECTION_STATUSES.index(curr_status)
                        if curr_status in COLLECTION_STATUSES
                        else 0
                    )
                    new_status = st.selectbox(
                        "Corrected Collection Status",
                        options=COLLECTION_STATUSES,
                        index=status_idx,
                    )
                    dest_idx = (
                        STORAGE_DESTINATIONS.index(rec["storage_destination"])
                        if rec["storage_destination"] in STORAGE_DESTINATIONS
                        else 0
                    )
                    new_dest = st.selectbox(
                        "Corrected Storage Destination",
                        options=STORAGE_DESTINATIONS,
                        index=dest_idx,
                    )
                    supervisor_name = st.text_input(
                        "Authorised Supervisor Name",
                        placeholder="e.g., S. Chatterjee (Shift Supervisor)",
                    )
                    reason = st.text_input(
                        "Reason for Correction",
                        placeholder="e.g., Scale tare weight adjusted after bin verification",
                    )
                    pin = st.text_input(
                        "Supervisor Authorisation PIN",
                        type="password",
                        placeholder="Configured via ECOFORGE_SUPERVISOR_PIN",
                    )
                    apply_btn = st.form_submit_button(
                        "Apply Authorised Correction",
                        type="primary",
                        use_container_width=True,
                    )

                if apply_btn:
                    ok, msg = apply_authorised_correction(
                        record_id=rec["id"],
                        new_category=new_category,
                        new_weight_kg=new_weight,
                        new_storage_destination=new_dest,
                        supervisor_name=supervisor_name,
                        reason=reason,
                        pin=pin,
                        new_recovery_stream=new_stream,
                        new_collection_status=new_status,
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

            with delete_tab:
                st.caption(
                    "Safe archive removes the entry from active analytics while preserving the record "
                    "and audit trail inside SQLite history (recoverable anytime)."
                )
                with st.form(f"delete_form_{rec['id']}"):
                    del_supervisor = st.text_input(
                        "Supervisor Name",
                        placeholder="e.g., S. Chatterjee",
                    )
                    del_reason = st.text_input(
                        "Reason for Archiving / Deletion",
                        placeholder="e.g., Erroneous duplicate scale entry",
                    )
                    del_pin = st.text_input(
                        "Supervisor Authorisation PIN",
                        type="password",
                        placeholder="Configured via ECOFORGE_SUPERVISOR_PIN",
                    )
                    del_confirm = st.checkbox(
                        f"Confirm safe archive of {rec['record_code']} ({rec['measured_weight_kg']} kg)"
                    )
                    del_btn = st.form_submit_button(
                        "Archive (Safe Delete) Record",
                        use_container_width=True,
                    )

                if del_btn:
                    if not del_confirm:
                        st.error("Please tick the confirmation box before archiving this record.")
                    else:
                        ok_d, msg_d = soft_delete_waste_record(
                            record_id=rec["id"],
                            supervisor_name=del_supervisor,
                            reason=del_reason,
                            pin=del_pin,
                        )
                        if ok_d:
                            st.success(msg_d)
                            st.rerun()
                        else:
                            st.error(msg_d)

    with st.expander("Archived (Safe-Deleted) Records & Restore"):
        archived_df = fetch_waste_records(only_deleted=True)
        if archived_df.empty:
            st.caption("No archived records in SQLite.")
        else:
            st.dataframe(
                archived_df[
                    [
                        "record_code",
                        "collected_at",
                        "department",
                        "waste_category",
                        "measured_weight_kg",
                        "deleted_by",
                        "delete_reason",
                        "deleted_at",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )
            restore_map = {
                f"{r['record_code']} | {r['waste_category']} ({r['measured_weight_kg']} kg)": int(r["id"])
                for _, r in archived_df.iterrows()
            }
            with st.form("restore_archived_form"):
                chosen_restore = st.selectbox("Select Archived Record to Restore", list(restore_map.keys()))
                r_sup = st.text_input("Supervisor Name", key="restore_sup")
                r_reason = st.text_input("Reason for Restore", key="restore_reason")
                r_pin = st.text_input("Supervisor Authorisation PIN", type="password", key="restore_pin")
                if st.form_submit_button("Restore Selected Record"):
                    ok_r, msg_r = restore_waste_record(
                        record_id=restore_map[chosen_restore],
                        supervisor_name=r_sup,
                        reason=r_reason,
                        pin=r_pin,
                    )
                    if ok_r:
                        st.success(msg_r)
                        st.rerun()
                    else:
                        st.error(msg_r)

    with st.expander("Full Record History Log (All Edits, Archives & Restores)"):
        all_hist = get_all_correction_history(limit=50)
        if not all_hist:
            st.caption("No record edits have been logged yet.")
        else:
            st.dataframe(all_hist, use_container_width=True, hide_index=True)

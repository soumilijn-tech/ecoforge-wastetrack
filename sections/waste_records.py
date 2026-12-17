"""Section 4: Waste Records (Search, Filter, Record Details & Authorised Corrections)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

import streamlit as st

from config import STORAGE_DESTINATIONS, WASTE_CATEGORIES, is_supervisor_pin_configured
from db import (
    apply_authorised_correction,
    fetch_waste_records,
    get_correction_history,
    get_record_by_id,
    list_collection_points,
)


def render_waste_records(navigate_to: Callable[[str], None]) -> None:
    """Render Section 4: Waste Records."""
    st.subheader("4. Waste Records")
    st.caption(
        "Browse all stored SQLite waste records. Sample demonstration entries are explicitly "
        "marked as SAMPLE_DEMO so they are never mistaken for real factory measurements."
    )

    points = list_collection_points()
    departments = sorted({p["department"] for p in points})
    cities = sorted({p["city"] for p in points})

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.6, 1, 1, 1])
        with f1:
            search_text = st.text_input(
                "Search (Record ID, QR ID, Mill, Operator, Destination)",
                placeholder="e.g., WT-0001 or JM-KOL-01",
            )
        with f2:
            city_filter = st.selectbox("City", ["All", *cities])
        with f3:
            dept_filter = st.selectbox("Department", ["All", *departments])
        with f4:
            cat_filter = st.selectbox("Waste Category", ["All", *WASTE_CATEGORIES])

        d1, d2, d3 = st.columns(3)
        with d1:
            source_filter = st.selectbox(
                "Record Source",
                ["All", "SAMPLE_DEMO", "LIVE_ENTRY", "OFFLINE_SYNCED"],
            )
        with d2:
            use_date_filter = st.checkbox("Filter by Collection Date Range", value=False)
        with d3:
            start_date_str = None
            end_date_str = None
            date_range_invalid = False
            if use_date_filter:
                today = datetime.now().date()
                c_start, c_end = st.columns(2)
                with c_start:
                    start_date = st.date_input("From", value=today - timedelta(days=7))
                with c_end:
                    end_date = st.date_input("To", value=today)
                if start_date > end_date:
                    date_range_invalid = True
                start_date_str = start_date.isoformat()
                end_date_str = end_date.isoformat()

    if date_range_invalid:
        st.warning("Invalid date range: 'From' date cannot be after 'To' date.")
        return

    df = fetch_waste_records(
        search_text=search_text,
        city=city_filter,
        department=dept_filter,
        category=cat_filter,
        source=source_filter,
        start_date=start_date_str,
        end_date=end_date_str,
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("Matching Records", len(df))
    total_filtered_kg = round(float(df["measured_weight_kg"].sum()), 2) if not df.empty else 0.0
    m2.metric("Matching Total Weight (kg)", f"{total_filtered_kg:,.2f} kg")
    corrected_count = int(df["is_corrected"].sum()) if not df.empty else 0
    m3.metric("Authorised Corrections", corrected_count)

    if df.empty:
        st.info("No records match the current filters.")
        if st.button("Record New Waste Entry →", type="primary"):
            navigate_to("QR Code Scanner")
        return

    display_df = df[
        [
            "record_code",
            "collected_at",
            "city",
            "mill_name",
            "qr_id",
            "department",
            "waste_category",
            "measured_weight_kg",
            "storage_destination",
            "record_source",
            "is_corrected",
        ]
    ].rename(
        columns={
            "record_code": "Record ID",
            "collected_at": "Collected At",
            "city": "City",
            "mill_name": "Mill Unit",
            "qr_id": "QR ID",
            "department": "Department",
            "waste_category": "Waste Category",
            "measured_weight_kg": "Weight (kg)",
            "storage_destination": "Storage Destination",
            "record_source": "Source",
            "is_corrected": "Corrected",
        }
    )
    display_df["Corrected"] = display_df["Corrected"].map({1: "Yes", 0: "No"})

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
            st.markdown(
                f"""
                <div class="ecoforge-card">
                    <div class="ecoforge-badge">{rec['record_code']} &bull; {rec['record_source']}</div>
                    <p style="margin:0.45rem 0 0.15rem 0;"><strong>Mill Unit:</strong> {rec['mill_name']} ({rec['city']})</p>
                    <p style="margin:0.15rem 0;"><strong>Collection Point:</strong> {rec['qr_id']} &mdash; {rec['collection_point_name']}</p>
                    <p style="margin:0.15rem 0;"><strong>Department / Stage:</strong> {rec['department']} &rarr; {rec['production_stage']}</p>
                    <p style="margin:0.15rem 0;"><strong>Waste Category:</strong> {rec['waste_category']}</p>
                    <p style="margin:0.15rem 0;"><strong>Measured Weight:</strong> {float(rec['measured_weight_kg']):.2f} kg</p>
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

            history = get_correction_history(rec["id"])
            if history:
                st.markdown("**Audit Correction Trail:**")
                for h in history:
                    st.caption(
                        f"[{h['corrected_at']}] **{h['supervisor_name']}**: "
                        f"Category `{h['old_category']}` → `{h['new_category']}`, "
                        f"Weight `{h['old_weight_kg']} kg` → `{h['new_weight_kg']} kg` | "
                        f"Reason: {h['reason']}"
                    )

        with edit_col:
            st.markdown("#### Authorised Record Correction")
            pin_configured = is_supervisor_pin_configured()
            if pin_configured:
                st.caption(
                    "Corrections require supervisor authorisation (via `ECOFORGE_SUPERVISOR_PIN` / "
                    "Streamlit Secrets) and write a permanent audit entry."
                )
            else:
                st.warning(
                    "Supervisor correction PIN is not configured. Add `ECOFORGE_SUPERVISOR_PIN` to "
                    "Streamlit Community Cloud Secrets, `.streamlit/secrets.toml`, or environment variables."
                )
            with st.form(f"correction_form_{rec['id']}"):
                new_category = st.selectbox(
                    "Corrected Waste Category",
                    options=WASTE_CATEGORIES,
                    index=WASTE_CATEGORIES.index(rec["waste_category"]),
                )
                new_weight = st.number_input(
                    "Corrected Measured Weight (kg)",
                    min_value=0.01,
                    max_value=2500.0,
                    value=float(rec["measured_weight_kg"]),
                    step=0.5,
                    format="%.2f",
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
                )
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

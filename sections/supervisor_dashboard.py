"""Section 5: Supervisor Dashboard (KPIs, Plotly Charts, Recent Records & CSV Export)."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import plotly.express as px
import streamlit as st

from db import fetch_waste_records, get_dashboard_summary, sync_pending_records

_GREEN_PALETTE = ["#1B5E20", "#2E7D32", "#43A047", "#66BB6A", "#37474F"]


def render_supervisor_dashboard(navigate_to: Callable[[str], None]) -> None:
    """Render Section 5: Supervisor Dashboard."""
    header_col, toggle_col = st.columns([2.2, 1.0])
    with header_col:
        st.subheader("5. Supervisor Dashboard")
        st.caption(
            "Review consolidated waste metrics across Kolkata and Howrah jute mill collection points, "
            "inspect interactive breakdowns, and export CSV reports."
        )
    with toggle_col:
        include_demo = st.toggle(
            "Include [SAMPLE_DEMO] Data",
            value=True,
            help="Uncheck to view only LIVE_ENTRY and OFFLINE_SYNCED records.",
        )

    summary = get_dashboard_summary(include_demo=include_demo)

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Recorded Waste", f"{summary['total_weight_kg']:,.2f} kg")
    k2.metric("Total Entries", summary["total_records"])
    k3.metric("Top Waste Category", summary["top_category"])
    k4.metric("Kolkata & Howrah Points", summary["collection_points_count"])
    k5.metric("Pending Offline Sync", summary["pending_sync_count"])

    st.info(
        f"**Data Transparency:** Current view includes **{summary['demo_records']} SAMPLE_DEMO** entries "
        f"({summary['demo_weight_kg']:,.2f} kg) and **{summary['live_records']} live/synced** entries "
        f"({summary['live_weight_kg']:,.2f} kg). Sample demonstration data is clearly labelled and "
        "never represents real factory measurements."
    )

    if summary["pending_sync_count"] > 0:
        is_offline = bool(st.session_state.get("offline_mode", False))
        if is_offline:
            st.warning(
                f"{summary['pending_sync_count']} record(s) are waiting in the simulated offline queue. "
                "Switch Connectivity Mode to Online in the sidebar to sync them."
            )
        else:
            if st.button("Sync Pending Offline Records Now", type="primary"):
                res = sync_pending_records()
                st.success(
                    f"Synced {res['synced']} record(s); {res['duplicates_prevented']} duplicate(s) prevented."
                )
                st.rerun()

    if summary["total_records"] == 0:
        st.warning("No records available for the selected data filter.")
        if st.button("Go to Step 1: QR Code Scanner →", type="primary"):
            navigate_to("QR Code Scanner")
        return

    c1, c2 = st.columns(2, gap="large")

    with c1:
        dept_df = summary["by_department"]
        fig_dept = px.bar(
            dept_df,
            x="department",
            y="total_kg",
            text="total_kg",
            title="Department-Wise Waste Quantity (kg)",
            labels={"department": "Department", "total_kg": "Total Weight (kg)"},
            color_discrete_sequence=["#2E7D32"],
        )
        fig_dept.update_traces(texttemplate="%{text:.1f} kg", textposition="outside")
        max_dept = float(dept_df["total_kg"].max()) if not dept_df.empty else 10.0
        fig_dept.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=56, b=30, l=20, r=20),
            yaxis_title="Weight (kg)",
            yaxis_range=[0, max_dept * 1.18],
            xaxis_title="",
        )
        st.plotly_chart(fig_dept, use_container_width=True)

    with c2:
        cat_df = summary["by_category"]
        fig_cat = px.pie(
            cat_df,
            names="waste_category",
            values="total_kg",
            hole=0.46,
            title="Waste Category Breakdown (kg)",
            color_discrete_sequence=_GREEN_PALETTE,
        )
        fig_cat.update_traces(textinfo="label+percent")
        fig_cat.update_layout(
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=48, b=20, l=20, r=20),
            legend=dict(orientation="h", y=-0.15),
        )
        st.plotly_chart(fig_cat, use_container_width=True)

    c3, c4 = st.columns(2, gap="large")

    with c3:
        mill_df = summary["by_mill"]
        fig_mill = px.bar(
            mill_df,
            x="total_kg",
            y="mill_name",
            color="city",
            orientation="h",
            title="Kolkata vs. Howrah Mill-Wise Waste (kg)",
            labels={"mill_name": "Demo Jute Mill", "total_kg": "Total Weight (kg)", "city": "City"},
            color_discrete_map={"Kolkata": "#1B5E20", "Howrah": "#455A64"},
        )
        fig_mill.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=48, b=20, l=20, r=20),
            yaxis=dict(autorange="reversed"),
        )
        st.plotly_chart(fig_mill, use_container_width=True)

    with c4:
        trend_df = summary["daily_trend"]
        fig_trend = px.area(
            trend_df,
            x="date",
            y="total_kg",
            markers=True,
            title="Daily Recorded Waste Trend (kg)",
            labels={"date": "Collection Date", "total_kg": "Weight (kg)"},
            color_discrete_sequence=["#2E7D32"],
        )
        fig_trend.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=48, b=20, l=20, r=20),
        )
        st.plotly_chart(fig_trend, use_container_width=True)

    st.markdown("#### Recent Waste Records")
    recent = summary["recent_records"][
        [
            "record_code",
            "collected_at",
            "city",
            "department",
            "waste_category",
            "measured_weight_kg",
            "storage_destination",
            "record_source",
        ]
    ].rename(
        columns={
            "record_code": "Record ID",
            "collected_at": "Collected At",
            "city": "City",
            "department": "Department",
            "waste_category": "Waste Category",
            "measured_weight_kg": "Weight (kg)",
            "storage_destination": "Storage Destination",
            "record_source": "Source",
        }
    )
    st.dataframe(recent, use_container_width=True, hide_index=True)

    st.markdown("#### Download Supervisor Reports (CSV)")
    export_df = fetch_waste_records()
    if not include_demo and not export_df.empty:
        export_df = export_df[export_df["record_source"] != "SAMPLE_DEMO"].copy()

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            label="Download Detailed Waste Records CSV",
            data=export_df.to_csv(index=False).encode("utf-8"),
            file_name=f"ecoforge_wastetrack_records_{stamp}.csv",
            mime="text/csv",
            type="primary",
            use_container_width=True,
        )
    with dl2:
        dept_csv = summary["by_department"].to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Download Department Summary CSV",
            data=dept_csv,
            file_name=f"ecoforge_department_summary_{stamp}.csv",
            mime="text/csv",
            use_container_width=True,
        )

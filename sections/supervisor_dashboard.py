"""Section 5: Supervisor Dashboard (Segregation, Reuse/Recycling, Dept Analytics, Alerts, Reports)."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import pandas as pd
import plotly.express as px
import streamlit as st

from config import (
    DEFAULT_HIGH_BATCH_ALERT_KG,
    RECOVERY_STREAM_COLORS,
    WASTE_CATEGORY_META,
)
from db import fetch_waste_records, get_dashboard_summary, sync_pending_records
from report_utils import compute_period_summaries, generate_pdf_report_bytes


def render_supervisor_dashboard(navigate_to: Callable[[str], None]) -> None:
    """Render Section 5: Supervisor Dashboard."""
    header_col, ctrl1, ctrl2 = st.columns([1.8, 1.0, 1.0])
    with header_col:
        st.subheader("5. Supervisor Dashboard")
        st.caption(
            "Consolidated Kolkata & Howrah jute mill analytics computed strictly from actual SQLite records."
        )
    with ctrl1:
        include_demo = st.toggle(
            "Include [SAMPLE_DEMO] Data",
            value=True,
            help="Uncheck to view only LIVE_ENTRY and OFFLINE_SYNCED records.",
        )
    with ctrl2:
        high_alert_kg = st.number_input(
            "High-Waste Alert Threshold (kg)",
            min_value=5.0,
            max_value=2500.0,
            value=float(DEFAULT_HIGH_BATCH_ALERT_KG),
            step=5.0,
            format="%.1f",
        )

    summary = get_dashboard_summary(
        include_demo=include_demo,
        high_weight_threshold_kg=float(high_alert_kg),
    )
    rr = summary["reuse_recycling"]
    alerts = summary["alerts"]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Collected Waste", f"{summary['total_weight_kg']:,.2f} kg")
    k2.metric("Total Entries", summary["total_records"])
    k3.metric("Recovery / Diversion", f"{rr['diversion_rate_pct']:.1f}%")
    k4.metric("Top Waste Category", summary["top_category"])
    k5.metric("Active Alerts", alerts["total_alerts"])

    st.info(
        f"**Data Transparency:** Current view includes **{summary['demo_records']} SAMPLE_DEMO** entries "
        f"({summary['demo_weight_kg']:,.2f} kg) and **{summary['live_records']} live/synced** entries "
        f"({summary['live_weight_kg']:,.2f} kg). Sample demonstration data is clearly labelled and "
        "never represents real factory measurements."
    )

    # --- Supervisor Alert Centre ---
    with st.expander(
        f"Supervisor Alert Centre ({alerts['total_alerts']} Active Alert(s))",
        expanded=alerts["total_alerts"] > 0,
    ):
        a1, a2, a3, a4 = st.columns(4)
        a1.metric(f"High Waste (>= {alerts['threshold_kg']:.0f} kg)", len(alerts["high_waste_alerts"]))
        a2.metric("Pending Pickup", len(alerts["pending_pickup_alerts"]))
        a3.metric("Pending Offline Sync", alerts["pending_offline_count"])
        a4.metric("Incomplete / Unverified", len(alerts["incomplete_alerts"]))

        if alerts["pending_offline_count"] > 0:
            is_offline = bool(st.session_state.get("offline_mode", False))
            if is_offline:
                st.warning(
                    f"{alerts['pending_offline_count']} record(s) are waiting in the simulated offline queue. "
                    "Switch Connectivity Mode to Online in the sidebar to sync them."
                )
            else:
                if st.button("Sync Pending Offline Records Now", type="primary"):
                    res = sync_pending_records()
                    st.success(
                        f"Synced {res['synced']} record(s); {res['duplicates_prevented']} duplicate(s) prevented."
                    )
                    st.rerun()

        if alerts["high_waste_alerts"]:
            st.warning(
                f"**High Waste Quantity Alerts (>= {alerts['threshold_kg']:.1f} kg):** "
                + ", ".join(
                    f"{item['record_code']} ({item['department']}: {item['measured_weight_kg']:.1f} kg)"
                    for item in alerts["high_waste_alerts"]
                )
            )
        if alerts["pending_pickup_alerts"]:
            st.warning(
                "**Pending Waste Collections:** "
                + ", ".join(
                    f"{item['record_code']} at {item['qr_id']} ({item['measured_weight_kg']:.1f} kg)"
                    for item in alerts["pending_pickup_alerts"]
                )
            )
        if alerts["incomplete_alerts"]:
            st.info(
                "**Incomplete / Needs Verification Records:** "
                + " | ".join(
                    f"{item['record_code']} ({item['issues']})"
                    for item in alerts["incomplete_alerts"]
                )
            )
        if alerts["stale_point_alerts"]:
            st.caption(
                "Collection points with no entry in the last 48h: "
                + ", ".join(
                    f"{pt['qr_id']} ({pt['department']})" for pt in alerts["stale_point_alerts"]
                )
            )

    if summary["total_records"] == 0:
        st.warning("No records available for the selected data filter.")
        if st.button("Go to Step 1: QR Code Scanner →", type="primary"):
            navigate_to("QR Code Scanner")
        return

    # --- Reuse & Recycling Tracker ---
    st.markdown("#### Reuse & Recycling Tracker")
    r1, r2, r3, r4 = st.columns(4)
    r1.metric(
        "Reusable Waste",
        f"{rr['reusable_kg']:,.2f} kg",
        delta=f"{rr['reusable_pct']:.1f}% of total",
        delta_color="off",
    )
    r2.metric(
        "Recyclable Waste",
        f"{rr['recyclable_kg']:,.2f} kg",
        delta=f"{rr['recyclable_pct']:.1f}% of total",
        delta_color="off",
    )
    r3.metric(
        "Non-Reusable Waste",
        f"{rr['non_reusable_kg']:,.2f} kg",
        delta=f"{rr['non_reusable_pct']:.1f}% of total",
        delta_color="off",
    )
    r4.metric(
        "Combined Diversion Rate",
        f"{rr['diversion_rate_pct']:.1f}%",
        delta="Reusable + Recyclable",
        delta_color="off",
    )

    cat_color_map = {cat: meta["color"] for cat, meta in WASTE_CATEGORY_META.items()}

    # --- Department-Wise & Category Analytics ---
    st.markdown("#### Department-Wise & Waste Segregation Analytics")
    c1, c2 = st.columns(2, gap="large")

    with c1:
        dept_cat_df = summary["by_department_category"]
        fig_dept_cat = px.bar(
            dept_cat_df,
            x="department",
            y="total_kg",
            color="waste_category",
            barmode="stack",
            title="Waste by Department & Category (Fibre Prep, Spinning, Weaving, Cutting)",
            labels={
                "department": "Jute Mill Department",
                "total_kg": "Total Weight (kg)",
                "waste_category": "Waste Category",
            },
            color_discrete_map=cat_color_map,
        )
        fig_dept_cat.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=54, b=30, l=20, r=20),
            xaxis_title="",
            yaxis_title="Weight (kg)",
            legend=dict(orientation="h", y=-0.22),
        )
        st.plotly_chart(fig_dept_cat, use_container_width=True)

    with c2:
        cat_df = summary["by_category"]
        fig_cat = px.pie(
            cat_df,
            names="waste_category",
            values="total_kg",
            color="waste_category",
            hole=0.46,
            title="Colour-Coded Waste Category Breakdown (kg)",
            color_discrete_map=cat_color_map,
        )
        fig_cat.update_traces(textinfo="label+percent")
        fig_cat.update_layout(
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=54, b=20, l=20, r=20),
            legend=dict(orientation="h", y=-0.2),
        )
        st.plotly_chart(fig_cat, use_container_width=True)

    c3, c4 = st.columns(2, gap="large")

    with c3:
        stream_df = rr["by_stream"]
        fig_stream = px.bar(
            stream_df,
            x="recovery_stream",
            y="total_kg",
            text="pct",
            color="recovery_stream",
            title="Reuse & Recycling Stream Summary (kg & %)",
            labels={
                "recovery_stream": "Recovery Stream",
                "total_kg": "Weight (kg)",
            },
            color_discrete_map=RECOVERY_STREAM_COLORS,
        )
        fig_stream.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        max_stream = float(stream_df["total_kg"].max()) if not stream_df.empty else 10.0
        fig_stream.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=54, b=20, l=20, r=20),
            yaxis_range=[0, max(10.0, max_stream * 1.18)],
            showlegend=False,
            xaxis_title="",
        )
        st.plotly_chart(fig_stream, use_container_width=True)

    with c4:
        dept_df = summary["by_department"]
        fig_dept = px.bar(
            dept_df,
            x="department",
            y="total_kg",
            text="total_kg",
            title="Total Recorded Waste by Department (kg)",
            labels={"department": "Department", "total_kg": "Total Weight (kg)"},
            color_discrete_sequence=["#2E7D32"],
        )
        fig_dept.update_traces(texttemplate="%{text:.1f} kg", textposition="outside")
        max_dept = float(dept_df["total_kg"].max()) if not dept_df.empty else 10.0
        fig_dept.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=54, b=30, l=20, r=20),
            yaxis_title="Weight (kg)",
            yaxis_range=[0, max(10.0, max_dept * 1.18)],
            xaxis_title="",
        )
        st.plotly_chart(fig_dept, use_container_width=True)

    c5, c6 = st.columns(2, gap="large")

    with c5:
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

    with c6:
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

    # --- Daily / Weekly / Monthly Period Summaries ---
    export_df = fetch_waste_records()
    if not include_demo and not export_df.empty:
        export_df = export_df[export_df["record_source"] != "SAMPLE_DEMO"].copy()

    period_summaries = compute_period_summaries(export_df)

    st.markdown("#### Daily, Weekly & Monthly Waste Summaries")
    tab_d, tab_w, tab_m = st.tabs(["Daily Summary", "Weekly Summary", "Monthly Summary"])
    with tab_d:
        st.dataframe(period_summaries["daily"], use_container_width=True, hide_index=True)
    with tab_w:
        st.dataframe(period_summaries["weekly"], use_container_width=True, hide_index=True)
    with tab_m:
        st.dataframe(period_summaries["monthly"], use_container_width=True, hide_index=True)

    st.markdown("#### Recent Waste Records")
    recent = summary["recent_records"][
        [
            "record_code",
            "collected_at",
            "city",
            "department",
            "waste_category",
            "recovery_stream",
            "measured_weight_kg",
            "collection_status",
            "record_source",
        ]
    ].rename(
        columns={
            "record_code": "Record ID",
            "collected_at": "Collected At",
            "city": "City",
            "department": "Department",
            "waste_category": "Waste Category",
            "recovery_stream": "Recovery Stream",
            "measured_weight_kg": "Weight (kg)",
            "collection_status": "Status",
            "record_source": "Source",
        }
    )
    st.dataframe(recent, use_container_width=True, hide_index=True)

    # --- PDF & CSV Report Downloads ---
    st.markdown("#### Download Supervisor Reports (PDF & CSV)")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    pdf_bytes = generate_pdf_report_bytes(
        summary=summary,
        records_df=export_df,
        period_summaries=period_summaries,
        include_demo=include_demo,
    )

    dl1, dl2, dl3, dl4 = st.columns(4)
    with dl1:
        st.download_button(
            label="Download PDF Report",
            data=pdf_bytes,
            file_name=f"ecoforge_supervisor_report_{stamp}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            label="Download Detailed Waste Records CSV",
            data=export_df.to_csv(index=False).encode("utf-8"),
            file_name=f"ecoforge_wastetrack_records_{stamp}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with dl3:
        dept_csv = summary["by_department"].to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Download Department Summary CSV",
            data=dept_csv,
            file_name=f"ecoforge_department_summary_{stamp}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with dl4:
        combined_periods = pd.concat(
            [
                period_summaries["daily"].assign(granularity="daily"),
                period_summaries["weekly"].assign(granularity="weekly"),
                period_summaries["monthly"].assign(granularity="monthly"),
            ],
            ignore_index=True,
        )
        st.download_button(
            label="Download Daily/Weekly/Monthly CSV",
            data=combined_periods.to_csv(index=False).encode("utf-8"),
            file_name=f"ecoforge_period_summaries_{stamp}.csv",
            mime="text/csv",
            use_container_width=True,
        )

"""Section 5: Supervisor Dashboard (KPIs, 4-Color Segregation, Recycling, Dept Analytics, Alerts & Reports)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

import pandas as pd
import plotly.express as px
import streamlit as st

from config import (
    DEFAULT_HIGH_BATCH_ALERT_KG,
    RECOVERY_STREAM_COLORS,
    SEGREGATION_ZONES,
    WASTE_CATEGORY_META,
)
from db import fetch_waste_records, get_dashboard_summary, sync_pending_records
from report_utils import compute_period_summaries, generate_pdf_report_bytes

_ZONE_COLORS = {
    "Green": "#15803D",
    "Blue": "#0284C7",
    "Yellow": "#CA8A04",
    "Red": "#DC2626",
}


def render_supervisor_dashboard(navigate_to: Callable[[str], None]) -> None:
    """Render Section 5: Supervisor Dashboard."""
    header_col, ctrl1, ctrl2 = st.columns([1.8, 1.0, 1.0])
    with header_col:
        st.subheader("5. Supervisor Dashboard")
        st.caption(
            "Industrial jute waste analytics, recycling performance, supervisor alerts, and downloadable reports."
        )
    with ctrl1:
        include_demo = st.toggle(
            "Include [SAMPLE_DEMO] Data",
            value=True,
            help="Uncheck to view only LIVE_ENTRY and OFFLINE_SYNCED records.",
        )
    with ctrl2:
        high_alert_kg = st.number_input(
            "Excessive Waste Alert Threshold (kg)",
            min_value=5.0,
            max_value=2500.0,
            value=float(DEFAULT_HIGH_BATCH_ALERT_KG),
            step=5.0,
            format="%.1f",
        )

    # Reporting Period Filter
    with st.container(border=True):
        p1, p2, p3 = st.columns([1.2, 1.0, 1.0])
        with p1:
            use_period_filter = st.checkbox("Filter by Reporting Period", value=False)
        start_date_str = None
        end_date_str = None
        period_label = "All Recorded Dates"
        invalid_period = False
        if use_period_filter:
            today = datetime.now().date()
            with p2:
                start_d = st.date_input("Report From", value=today - timedelta(days=30))
            with p3:
                end_d = st.date_input("Report To", value=today)
            if start_d > end_d:
                invalid_period = True
            start_date_str = start_d.isoformat()
            end_date_str = end_d.isoformat()
            period_label = f"{start_date_str} to {end_date_str}"
        else:
            with p2:
                st.caption(f"Reporting Scope: **{period_label}**")

    if invalid_period:
        st.warning("Invalid reporting period: 'Report From' date cannot be after 'Report To' date.")
        return

    summary = get_dashboard_summary(
        include_demo=include_demo,
        high_weight_threshold_kg=float(high_alert_kg),
        start_date=start_date_str,
        end_date=end_date_str,
    )
    rr = summary["reuse_recycling"]
    alerts = summary["alerts"]

    # 6 Core Industrial KPIs (3x2 grid to avoid label truncation)
    k1, k2, k3 = st.columns(3)
    k1.metric(
        "Total Waste Generated",
        f"{summary['total_weight_kg']:,.2f} kg",
        delta=f"{summary['total_records']} record(s)",
        delta_color="off",
    )
    k2.metric(
        "Recycled Waste",
        f"{rr['recyclable_kg']:,.2f} kg",
        delta=f"{rr['recyclable_pct']:.1f}% of total",
        delta_color="off",
    )
    k3.metric(
        "Reusable Waste",
        f"{rr['reusable_kg']:,.2f} kg",
        delta=f"{rr['reusable_pct']:.1f}% of total",
        delta_color="off",
    )

    k4, k5, k6 = st.columns(3)
    pending_total_count = summary["pending_pickup_count"] + summary["pending_sync_count"]
    k4.metric(
        "Pending Waste Collection",
        f"{pending_total_count} batch(es)",
        delta=f"{summary['pending_pickup_kg']:,.1f} kg awaiting pickup",
        delta_color="off",
    )
    k5.metric(
        "Recycling Percentage",
        f"{rr['recyclable_pct']:.1f}%",
        delta=f"{rr['diversion_rate_pct']:.1f}% combined diversion",
        delta_color="off",
    )
    k6.metric("Supervisor Alerts", alerts["total_alerts"])

    st.info(
        f"**Data Transparency:** View includes **{summary['demo_records']} SAMPLE_DEMO** entries "
        f"({summary['demo_weight_kg']:,.2f} kg) and **{summary['live_records']} live/synced** entries "
        f"({summary['live_weight_kg']:,.2f} kg). Sample demonstration data is clearly labelled and "
        "never represents real factory measurements."
    )

    # --- Supervisor Alert System ---
    with st.expander(
        f"Supervisor Alert System ({alerts['total_alerts']} Active Alert(s))",
        expanded=alerts["total_alerts"] > 0,
    ):
        a1, a2, a3, a4 = st.columns(4)
        a1.metric(
            f"Excessive Waste (>= {alerts['threshold_kg']:.0f} kg)",
            len(alerts["high_waste_alerts"]) + len(alerts.get("dept_spike_alerts", [])),
        )
        a2.metric("Pending Pickup", len(alerts["pending_pickup_alerts"]))
        a3.metric("Pending Offline Sync", alerts["pending_offline_count"])
        a4.metric("Missing / Incomplete", len(alerts["incomplete_alerts"]))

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
                f"**Excessive Batch Alerts (>= {alerts['threshold_kg']:.1f} kg):** "
                + ", ".join(
                    f"{item['record_code']} ({item['department']}: {item['measured_weight_kg']:.1f} kg)"
                    for item in alerts["high_waste_alerts"]
                )
            )
        if alerts.get("dept_spike_alerts"):
            st.warning(
                "**Daily Department Spike Alerts:** "
                + ", ".join(
                    f"{d['date']} {d['department']} ({d['total_kg']:.1f} kg >= {d['daily_limit_kg']:.1f} kg)"
                    for d in alerts["dept_spike_alerts"]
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
                "**Missing / Incomplete Records:** "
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
        st.warning("No records available for the selected filter / reporting period.")
        if st.button("Go to Step 1: QR Code Scanner →", type="primary"):
            navigate_to("QR Code Scanner")
        return

    # --- 4-Colour Waste Segregation Overview ---
    st.markdown("#### Colour-Coded Waste Segregation Summary (Green / Blue / Yellow / Red)")
    zcols = st.columns(4)
    zone_lookup = {str(r["zone_name"]): r for _, r in summary["by_zone"].iterrows()} if not summary["by_zone"].empty else {}
    for idx, z in enumerate(SEGREGATION_ZONES):
        zrow = zone_lookup.get(z["zone"])
        z_kg = float(zrow["total_kg"]) if zrow is not None else 0.0
        z_pct = float(zrow["pct"]) if zrow is not None else 0.0
        zcols[idx].markdown(
            f"""
            <div style="background:{z['bg']}; border:1px solid {z['border']}; border-top:4px solid {z['color']};
                        border-radius:10px; padding:0.7rem 0.85rem; height:100%;">
                <div style="font-weight:700; color:{z['color']}; font-size:0.95rem;">{z['icon']} {z['zone']} Zone</div>
                <div style="font-size:1.25rem; font-weight:700; color:#1F2933; margin:0.15rem 0;">{z_kg:,.2f} kg ({z_pct:.1f}%)</div>
                <div style="font-size:0.78rem; color:#374151;"><strong>Categories:</strong> {z['categories']}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    cat_color_map = {cat: meta["color"] for cat, meta in WASTE_CATEGORY_META.items()}

    # --- Department-Wise & Category Analytics ---
    st.write("")
    st.markdown("#### Department-Wise Analytics & Recycling Analysis")
    c1, c2 = st.columns(2, gap="large")

    with c1:
        dept_cat_df = summary["by_department_category"]
        fig_dept_cat = px.bar(
            dept_cat_df,
            x="department",
            y="total_kg",
            color="waste_category",
            barmode="stack",
            title="Waste by Department & Jute Category",
            labels={
                "department": "Department",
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
            legend=dict(orientation="h", y=-0.25),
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
            title="Jute Waste Category Share (kg)",
            color_discrete_map=cat_color_map,
        )
        fig_cat.update_traces(textinfo="label+percent")
        fig_cat.update_layout(
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=54, b=20, l=20, r=20),
            legend=dict(orientation="h", y=-0.22),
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
            title="Recycling & Reuse Analysis (kg & %)",
            labels={"recovery_stream": "Recovery Stream", "total_kg": "Weight (kg)"},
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
            y="diversion_pct",
            text="diversion_pct",
            title="Department Recycling & Reuse Diversion Rate (%)",
            labels={"department": "Department", "diversion_pct": "Diversion %"},
            color_discrete_sequence=["#15803D"],
        )
        fig_dept.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig_dept.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=54, b=30, l=20, r=20),
            yaxis_title="Recycled + Reusable (%)",
            yaxis_range=[0, 118],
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
            labels={"mill_name": "Jute Mill Unit", "total_kg": "Total Weight (kg)", "city": "City"},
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
        zone_df = summary["by_zone"]
        fig_zone = px.bar(
            zone_df,
            x="zone_name",
            y="total_kg",
            text="total_kg",
            color="zone_name",
            title="Waste by 4-Colour Segregation Zone (kg)",
            labels={"zone_name": "Segregation Zone", "total_kg": "Weight (kg)"},
            color_discrete_map=_ZONE_COLORS,
        )
        fig_zone.update_traces(texttemplate="%{text:.1f} kg", textposition="outside")
        max_z = float(zone_df["total_kg"].max()) if not zone_df.empty else 10.0
        fig_zone.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=48, b=20, l=20, r=20),
            yaxis_range=[0, max(10.0, max_z * 1.18)],
            showlegend=False,
            xaxis_title="",
        )
        st.plotly_chart(fig_zone, use_container_width=True)

    # --- Advanced Analytics: Daily / Weekly / Monthly Trends ---
    export_df = fetch_waste_records(start_date=start_date_str, end_date=end_date_str)
    if not include_demo and not export_df.empty:
        export_df = export_df[export_df["record_source"] != "SAMPLE_DEMO"].copy()

    period_summaries = compute_period_summaries(export_df)

    st.markdown("#### Advanced Analytics: Daily, Weekly & Monthly Trends")
    tab_d, tab_w, tab_m = st.tabs(["Daily Trend & Summary", "Weekly Trend & Summary", "Monthly Trend & Summary"])

    def _render_period_tab(df_p: pd.DataFrame, title: str) -> None:
        if df_p.empty:
            st.caption("No records in this period.")
            return
        chart_df = df_p.sort_values("period", ascending=True)
        fig_p = px.line(
            chart_df,
            x="period",
            y=["total_kg", "recyclable_kg", "reusable_kg"],
            markers=True,
            title=title,
            labels={"period": "Period", "value": "Weight (kg)", "variable": "Metric"},
            color_discrete_map={
                "total_kg": "#1F2933",
                "recyclable_kg": "#15803D",
                "reusable_kg": "#0284C7",
            },
        )
        fig_p.update_layout(
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            font_color="#1F2933",
            margin=dict(t=46, b=20, l=20, r=20),
            legend=dict(orientation="h", y=-0.22),
        )
        st.plotly_chart(fig_p, use_container_width=True)
        st.dataframe(df_p, use_container_width=True, hide_index=True)

    with tab_d:
        _render_period_tab(period_summaries["daily"], "Daily Waste Generation & Recovery Trend (kg)")
    with tab_w:
        _render_period_tab(period_summaries["weekly"], "Weekly Waste Generation & Recovery Trend (kg)")
    with tab_m:
        _render_period_tab(period_summaries["monthly"], "Monthly Waste Generation & Recovery Trend (kg)")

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

    # --- Professional PDF & CSV Reports ---
    st.markdown("#### Download Professional Reports (PDF & CSV)")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    pdf_bytes = generate_pdf_report_bytes(
        summary=summary,
        records_df=export_df,
        period_summaries=period_summaries,
        include_demo=include_demo,
        period_label=period_label,
    )

    dl1, dl2, dl3, dl4 = st.columns(4)
    with dl1:
        st.download_button(
            label="Download PDF Report",
            data=pdf_bytes,
            file_name=f"ecoforge_industrial_report_{stamp}.pdf",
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

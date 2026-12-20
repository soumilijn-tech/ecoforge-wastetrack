"""Daily/Weekly/Monthly summary calculations and PDF report export for ECOFORGE – WasteTrack."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
from fpdf import FPDF

from config import APP_NAME, CONCEPT_SCOPE, get_category_meta


def _pdf_safe(text: Any) -> str:
    """Sanitize text for built-in PDF fonts so special dashes/symbols never raise encoding errors."""
    s = str(text or "")
    s = (
        s.replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2022", "*")
        .replace("\u2192", "->")
        .replace("\u00a0", " ")
    )
    return s.encode("latin-1", "replace").decode("latin-1")


def compute_period_summaries(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Compute Daily, Weekly, and Monthly waste summaries from actual SQLite records."""
    cols = [
        "period",
        "entries",
        "total_kg",
        "reusable_kg",
        "recyclable_kg",
        "non_reusable_kg",
        "diversion_rate_pct",
    ]
    if df.empty:
        empty = pd.DataFrame(columns=cols)
        return {"daily": empty, "weekly": empty.copy(), "monthly": empty.copy()}

    work = df.copy()
    work["measured_weight_kg"] = work["measured_weight_kg"].astype(float)
    work["_dt"] = pd.to_datetime(work["collected_at"].str.slice(0, 10), errors="coerce")
    work = work.dropna(subset=["_dt"]).copy()
    if work.empty:
        empty = pd.DataFrame(columns=cols)
        return {"daily": empty, "weekly": empty.copy(), "monthly": empty.copy()}

    if "recovery_stream" not in work.columns:
        work["recovery_stream"] = work["waste_category"].map(
            lambda c: get_category_meta(str(c))["recovery_stream"]
        )

    work["daily_period"] = work["_dt"].dt.strftime("%Y-%m-%d")
    iso = work["_dt"].dt.isocalendar()
    work["weekly_period"] = (
        iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    )
    work["monthly_period"] = work["_dt"].dt.strftime("%Y-%m")

    def _agg_period(col_name: str, ascending: bool = False) -> pd.DataFrame:
        grouped = []
        for period_val, grp in work.groupby(col_name):
            total = round(float(grp["measured_weight_kg"].sum()), 2)
            reusable = round(
                float(grp.loc[grp["recovery_stream"] == "Reusable", "measured_weight_kg"].sum()),
                2,
            )
            recyclable = round(
                float(grp.loc[grp["recovery_stream"] == "Recyclable", "measured_weight_kg"].sum()),
                2,
            )
            non_reusable = round(
                float(
                    grp.loc[grp["recovery_stream"] == "Non-Reusable", "measured_weight_kg"].sum()
                ),
                2,
            )
            diversion = round(((reusable + recyclable) / total) * 100.0, 1) if total > 0 else 0.0
            grouped.append(
                {
                    "period": str(period_val),
                    "entries": int(len(grp)),
                    "total_kg": total,
                    "reusable_kg": reusable,
                    "recyclable_kg": recyclable,
                    "non_reusable_kg": non_reusable,
                    "diversion_rate_pct": diversion,
                }
            )
        out = pd.DataFrame(grouped, columns=cols)
        return out.sort_values("period", ascending=ascending).reset_index(drop=True)

    return {
        "daily": _agg_period("daily_period", ascending=False),
        "weekly": _agg_period("weekly_period", ascending=False),
        "monthly": _agg_period("monthly_period", ascending=False),
    }


def generate_pdf_report_bytes(
    summary: dict[str, Any],
    records_df: pd.DataFrame,
    period_summaries: dict[str, pd.DataFrame],
    include_demo: bool = True,
    period_label: str = "All Recorded Dates",
) -> bytes:
    """Render a structured industrial waste management PDF report using fpdf2."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    # Header bar
    pdf.set_fill_color(27, 94, 32)
    pdf.rect(10, 10, 190, 24, style="F")
    pdf.set_xy(14, 13)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 7, _pdf_safe(f"{APP_NAME} - Industrial Waste Report"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(14)
    pdf.set_font("Helvetica", "", 9)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pdf.cell(
        0,
        5,
        _pdf_safe(f"{CONCEPT_SCOPE} | Reporting Period: {period_label} | Generated: {generated_at}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.ln(8)
    pdf.set_text_color(31, 41, 51)
    pdf.set_font("Helvetica", "I", 9)
    scope_note = (
        f"Data Transparency: Includes {summary['demo_records']} SAMPLE_DEMO entries "
        f"({summary['demo_weight_kg']:.2f} kg) and {summary['live_records']} live/synced entries "
        f"({summary['live_weight_kg']:.2f} kg). Sample data is labelled and never represents real factory measurements."
        if include_demo
        else f"Live Entries Only: {summary['live_records']} records ({summary['live_weight_kg']:.2f} kg)."
    )
    pdf.multi_cell(0, 5, _pdf_safe(scope_note))
    pdf.ln(2)

    def _section_title(title: str) -> None:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(27, 94, 32)
        pdf.cell(0, 7, _pdf_safe(title), new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(165, 214, 167)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(2)
        pdf.set_text_color(31, 41, 51)

    def _simple_table(headers: list[str], rows: list[list[Any]], widths: list[int]) -> None:
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_fill_color(232, 245, 233)
        for h, w in zip(headers, widths):
            pdf.cell(w, 6, _pdf_safe(h), border=1, fill=True)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        if not rows:
            pdf.cell(sum(widths), 6, "No data available", border=1)
            pdf.ln()
            return
        for r in rows:
            for val, w in zip(r, widths):
                txt = _pdf_safe(val)
                if len(txt) > int(w * 0.55):
                    txt = txt[: max(3, int(w * 0.55) - 3)] + "..."
                pdf.cell(w, 6, txt, border=1)
            pdf.ln()

    # 1. KPI & Reuse / Recycling Tracker
    rr = summary["reuse_recycling"]
    _section_title("1. Waste Statistics & Reuse / Recycling Summary")
    _simple_table(
        ["Metric", "Value"],
        [
            ["Reporting Period", period_label],
            ["Total Waste Generated", f"{summary['total_weight_kg']:.2f} kg ({summary['total_records']} records)"],
            ["Recycled Waste", f"{rr['recyclable_kg']:.2f} kg ({rr['recyclable_pct']:.1f}%)"],
            ["Reusable Waste", f"{rr['reusable_kg']:.2f} kg ({rr['reusable_pct']:.1f}%)"],
            ["Non-Reusable Waste", f"{rr['non_reusable_kg']:.2f} kg ({rr['non_reusable_pct']:.1f}%)"],
            ["Combined Recovery / Diversion Rate", f"{rr['diversion_rate_pct']:.1f}%"],
            [
                "Pending Waste Collection",
                f"{summary.get('pending_pickup_count', 0)} batch(es), {summary.get('pending_pickup_kg', 0.0):.2f} kg",
            ],
        ],
        [95, 95],
    )
    pdf.ln(4)

    # 2. Department-wise Summary
    _section_title("2. Department-Wise Waste & Recycling Summary")
    dept_rows = [
        [
            r["department"],
            int(r["entries"]),
            f"{float(r['total_kg']):.2f} kg",
            f"{float(r.get('recycled_kg', 0)):.2f} kg",
            f"{float(r.get('reusable_kg', 0)):.2f} kg",
            f"{float(r.get('recycling_pct', 0)):.1f}%",
            f"{float(r.get('share_pct', 0)):.1f}%",
        ]
        for _, r in summary["by_department"].iterrows()
    ]
    _simple_table(
        ["Department", "Entries", "Total", "Recycled", "Reusable", "Recycle %", "Share %"],
        dept_rows,
        [44, 18, 28, 28, 28, 22, 22],
    )
    pdf.ln(4)

    # 3. Category & Colour Zone Breakdown
    _section_title("3. Jute Waste Categories & Colour-Coded Segregation")
    cat_rows = [
        [
            r["waste_category"],
            get_category_meta(r["waste_category"]).get("zone_name", "N/A"),
            get_category_meta(r["waste_category"])["recovery_stream"],
            int(r["entries"]),
            f"{float(r['total_kg']):.2f} kg",
        ]
        for _, r in summary["by_category"].iterrows()
    ]
    _simple_table(["Waste Category", "Zone", "Stream", "Entries", "Total Weight"], cat_rows, [56, 26, 38, 25, 45])
    pdf.ln(4)

    # 4. Daily / Weekly / Monthly Summaries
    _section_title("4. Daily, Weekly & Monthly Summaries")
    for label, key in [("Daily (Latest 7)", "daily"), ("Weekly (Latest 4)", "weekly"), ("Monthly (Latest 4)", "monthly")]:
        limit = 7 if key == "daily" else 4
        df_p = period_summaries.get(key, pd.DataFrame()).head(limit)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, _pdf_safe(label), new_x="LMARGIN", new_y="NEXT")
        p_rows = [
            [
                r["period"],
                int(r["entries"]),
                f"{float(r['total_kg']):.2f}",
                f"{float(r['reusable_kg']):.2f}",
                f"{float(r['recyclable_kg']):.2f}",
                f"{float(r['diversion_rate_pct']):.1f}%",
            ]
            for _, r in df_p.iterrows()
        ]
        _simple_table(
            ["Period", "Entries", "Total kg", "Reusable kg", "Recyclable kg", "Diversion %"],
            p_rows,
            [35, 22, 32, 34, 35, 32],
        )
        pdf.ln(2)

    # 5. Active Alerts Summary
    alerts = summary["alerts"]
    _section_title("5. Supervisor Alert Summary")
    _simple_table(
        ["Alert Category", "Count", "Rule / Details"],
        [
            ["Excessive Single Batch", len(alerts["high_waste_alerts"]), f"Entries >= {alerts['threshold_kg']:.1f} kg"],
            ["Daily Department Spikes", len(alerts.get("dept_spike_alerts", [])), f"Dept daily total >= {alerts['threshold_kg'] * 1.75:.1f} kg"],
            ["Pending Pickup Records", len(alerts["pending_pickup_alerts"]), "Records marked Pending Pickup"],
            ["Pending Offline Queue", alerts["pending_offline_count"], "Unsynced records in offline queue"],
            ["Incomplete / Missing Records", len(alerts["incomplete_alerts"]), "Missing notes/photo/operator or Needs Verification"],
        ],
        [65, 25, 100],
    )
    pdf.ln(4)

    # 6. Recent Records Snapshot
    _section_title("6. Recent Waste Records (Top 12)")
    rec_rows = [
        [
            r["record_code"],
            str(r["collected_at"])[:16],
            r["department"],
            r["waste_category"],
            f"{float(r['measured_weight_kg']):.2f}",
            r.get("collection_status", "Collected"),
            r["record_source"],
        ]
        for _, r in records_df.head(12).iterrows()
    ]
    _simple_table(
        ["Record ID", "Collected At", "Department", "Category", "Kg", "Status", "Source"],
        rec_rows,
        [27, 30, 32, 32, 18, 25, 26],
    )

    return bytes(pdf.output())

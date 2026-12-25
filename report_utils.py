"""Daily/Weekly/Monthly summary calculations and PDF report export for ECOFORGE – WasteTrack."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import pandas as pd
from fpdf import FPDF

from config import APP_NAME, CONCEPT_SCOPE, USABILITY_TASKS, get_category_meta
from db import interpret_sus_band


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


def build_usability_export_df(records_df: pd.DataFrame) -> pd.DataFrame:
    """Flatten SQLite usability feedback rows into an analysis-ready DataFrame for CSV export."""
    if records_df.empty:
        return pd.DataFrame(
            columns=[
                "Feedback ID",
                "Participant ID",
                "Participant Name",
                "Testing Date",
                "Device",
                "Tasks Completed (/5)",
                "SUS Score",
                "SUS Band",
                "Overall Experience (1-5)",
                "Ease of Navigation (1-5)",
                "Design & Readability (1-5)",
                "Mobile Usability (1-5)",
                "Problems Encountered",
                "Suggestions for Improvement",
                "Submitted At",
            ]
        )

    export_rows: list[dict[str, Any]] = []
    for _, row in records_df.iterrows():
        item: dict[str, Any] = {
            "Feedback ID": str(row["feedback_code"]),
            "Participant ID": str(row["participant_id"]),
            "Participant Name": str(row.get("participant_name", "") or "Anonymous"),
            "Testing Date": str(row["testing_date"]),
            "Device": str(row.get("device_type", "Desktop")),
            "Tasks Completed (/5)": int(row["tasks_completed_count"]),
            "SUS Score": round(float(row["sus_score"]), 1),
            "SUS Band": interpret_sus_band(float(row["sus_score"])),
            "Overall Experience (1-5)": int(row["overall_experience"]),
            "Ease of Navigation (1-5)": int(row["ease_of_navigation"]),
            "Design & Readability (1-5)": int(row["design_readability"]),
            "Mobile Usability (1-5)": int(row["mobile_usability"]),
        }
        try:
            task_entries = {str(t.get("key", "")): t for t in json.loads(str(row["tasks_json"]))}
        except json.JSONDecodeError:
            task_entries = {}
        for t_meta in USABILITY_TASKS:
            t_data = task_entries.get(t_meta["key"], {})
            lbl = t_meta["label"]
            item[f"{lbl} - Completion"] = str(t_data.get("completion", ""))
            item[f"{lbl} - Difficulty"] = str(t_data.get("difficulty", ""))
            item[f"{lbl} - Time (s)"] = int(t_data.get("time_seconds", 0) or 0)
            item[f"{lbl} - Comments"] = str(t_data.get("comments", ""))

        try:
            sus_vals = json.loads(str(row["sus_answers_json"]))
        except json.JSONDecodeError:
            sus_vals = []
        for idx in range(10):
            item[f"SUS Q{idx + 1}"] = sus_vals[idx] if idx < len(sus_vals) else ""

        item["Problems Encountered"] = str(row.get("problems_encountered", "") or "")
        item["Suggestions for Improvement"] = str(row.get("improvement_suggestions", "") or "")
        item["Submitted At"] = str(row["created_at"])
        export_rows.append(item)
    return pd.DataFrame(export_rows)


def generate_usability_pdf_bytes(
    summary: dict[str, Any],
    records_df: pd.DataFrame,
    findings_df: pd.DataFrame | None = None,
    v2_df: pd.DataFrame | None = None,
) -> bytes:
    """Render a structured ECOFORGE Usability Feedback, SUS, Findings & V2 Plan PDF report."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    pdf.set_fill_color(27, 94, 32)
    pdf.rect(10, 10, 190, 24, style="F")
    pdf.set_xy(14, 13)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 7, _pdf_safe(f"{APP_NAME} - Usability Feedback & SUS Report"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(14)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(
        0,
        5,
        _pdf_safe(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Real Participant Submissions Only"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_text_color(31, 41, 51)
    pdf.set_y(38)

    def _sec_title(title: str) -> None:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(27, 94, 32)
        pdf.cell(0, 7, _pdf_safe(title), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(31, 41, 51)

    def _tbl(headers: list[str], rows: list[list[Any]], widths: list[int]) -> None:
        pdf.set_fill_color(232, 245, 233)
        pdf.set_font("Helvetica", "B", 8.5)
        for h, w in zip(headers, widths):
            pdf.cell(w, 6.5, _pdf_safe(h), border=1, fill=True)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8.2)
        if not rows:
            pdf.cell(sum(widths), 6.5, "No recorded responses yet.", border=1)
            pdf.ln()
            return
        for row in rows:
            for val, w in zip(row, widths):
                txt = _pdf_safe(val)
                if len(txt) > int(w * 0.58) and w < 60:
                    txt = txt[: max(3, int(w * 0.58) - 2)] + ".."
                pdf.cell(w, 6, txt, border=1)
            pdf.ln()

    _sec_title("1. Usability Evaluation Summary")
    total_p = int(summary["total_participants"])
    _tbl(
        ["Metric", "Measured Value", "Notes"],
        [
            ["Total Participants Recorded", total_p, "Real SQLite submissions (no fabricated scores)"],
            ["Average SUS Score (0-100)", f"{summary['average_sus_score']:.1f}" if total_p else "N/A", str(summary["sus_band"])],
            ["SUS Score Range", f"{summary['min_sus_score']:.1f} - {summary['max_sus_score']:.1f}" if total_p else "N/A", "Brooke (1996) standard formula"],
            ["Overall Task Completion", f"{summary['overall_task_completion_pct']:.1f}%" if total_p else "N/A", "Across all 5 core workflow tasks"],
            ["Avg Experience / Navigation", f"{summary['avg_overall_experience']:.2f} / {summary['avg_ease_of_navigation']:.2f}" if total_p else "N/A", "1-5 Likert rating scale"],
            ["Avg Design / Mobile Usability", f"{summary['avg_design_readability']:.2f} / {summary['avg_mobile_usability']:.2f}" if total_p else "N/A", "1-5 Likert rating scale"],
        ],
        [58, 42, 90],
    )
    pdf.ln(3)

    _sec_title("2. Five-Task Completion Summary")
    t_df = summary["task_summary_df"]
    t_rows = [
        [
            r["task_label"],
            int(r["completed"]),
            int(r["completed_with_hint"]),
            int(r["not_completed"]),
            f"{float(r['completion_rate_pct']):.1f}%",
            f"{float(r['avg_time_seconds']):.1f}s",
            r["most_common_difficulty"],
        ]
        for _, r in t_df.iterrows()
    ]
    _tbl(
        ["Task", "Done", "Hint", "Fail", "Rate %", "Avg Time", "Typical Difficulty"],
        t_rows,
        [62, 14, 14, 14, 22, 24, 40],
    )
    pdf.ln(3)

    _sec_title("3. Participant-Wise SUS & Feedback Overview")
    p_rows = [
        [
            r["participant_id"],
            str(r.get("participant_name", "") or "Anonymous"),
            r["testing_date"],
            r.get("device_type", "Desktop"),
            f"{int(r['tasks_completed_count'])}/5",
            f"{float(r['sus_score']):.1f}",
            interpret_sus_band(float(r["sus_score"])),
        ]
        for _, r in records_df.iterrows()
    ]
    _tbl(
        ["ID", "Name", "Date", "Device", "Tasks", "SUS", "Interpretation Band"],
        p_rows,
        [20, 34, 24, 22, 16, 18, 56],
    )
    pdf.ln(3)

    _sec_title("4. Usability Issues & Improvement Suggestions")
    notes_items = summary.get("issues_and_suggestions", [])
    if not notes_items:
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(0, 6, "No problems or improvement suggestions recorded yet.", new_x="LMARGIN", new_y="NEXT")
    else:
        for item in notes_items:
            pdf.set_x(10)
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.cell(
                190,
                5.5,
                _pdf_safe(f"{item['participant_id']} ({item['testing_date']}) - {item['feedback_code']}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )
            pdf.set_font("Helvetica", "", 8.2)
            if item["problems"]:
                pdf.set_x(10)
                pdf.multi_cell(
                    190,
                    4.8,
                    _pdf_safe(f"Problems Encountered: {item['problems']}"),
                    new_x="LMARGIN",
                    new_y="NEXT",
                )
            if item["suggestions"]:
                pdf.set_x(10)
                pdf.multi_cell(
                    190,
                    4.8,
                    _pdf_safe(f"Suggestions: {item['suggestions']}"),
                    new_x="LMARGIN",
                    new_y="NEXT",
                )
            pdf.ln(1)

    pdf.ln(3)
    _sec_title("5. Usability Findings (Critical / Major / Minor)")
    f_df = findings_df if findings_df is not None else pd.DataFrame()
    f_rows = [
        [
            r["finding_code"],
            r["severity"],
            r["workflow_section"],
            int(r["affected_count"]),
            r["issue_description"],
            r["recommendation"],
        ]
        for _, r in f_df.iterrows()
    ]
    _tbl(
        ["Code", "Severity", "Section", "Aff.", "Observed Issue", "Recommendation"],
        f_rows,
        [28, 18, 30, 12, 51, 51],
    )

    pdf.ln(3)
    _sec_title("6. Version 2 Improvement Plan")
    v_df = v2_df if v2_df is not None else pd.DataFrame()
    v_rows = [
        [
            r["plan_code"],
            r["priority"],
            r["finding_code"] or "-",
            r["target_section"],
            r["improvement_action"],
            r["status"],
        ]
        for _, r in v_df.iterrows()
    ]
    _tbl(
        ["Plan ID", "Priority", "Linked", "Section", "Planned Improvement", "Status"],
        v_rows,
        [26, 20, 28, 30, 64, 22],
    )

    return bytes(pdf.output())

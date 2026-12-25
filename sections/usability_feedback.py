"""Section 6: Usability Feedback, Live SUS Scoring, Findings & Version 2 Plan."""

from __future__ import annotations

import importlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

import pandas as pd
import plotly.express as px
import streamlit as st

_PARENT_PATH = Path(__file__).resolve().parent.parent
_PARENT_DIR = str(_PARENT_PATH)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)


def _sync_parent_module(mod_name: str, required_attrs: tuple[str, ...]) -> None:
    expected = (_PARENT_PATH / f"{mod_name}.py").resolve()
    mod = importlib.import_module(mod_name)
    mod_file = getattr(mod, "__file__", None)
    if mod_file is None or Path(mod_file).resolve() != expected:
        sys.modules.pop(mod_name, None)
        importlib.import_module(mod_name)
    elif not all(hasattr(mod, attr) for attr in required_attrs):
        importlib.reload(mod)


_sync_parent_module("config", ("FINDING_SEVERITIES", "SUS_STATEMENTS", "USABILITY_FINDING_SECTIONS", "V2_PRIORITIES"))
_sync_parent_module("db", ("compute_sus_score", "insert_usability_finding", "insert_v2_improvement"))
_sync_parent_module("report_utils", ("generate_usability_pdf_bytes",))

from config import (
    FINDING_SEVERITIES,
    SUS_STATEMENTS,
    TASK_COMPLETION_OPTIONS,
    TASK_DIFFICULTY_OPTIONS,
    USABILITY_FINDING_SECTIONS,
    USABILITY_TASKS,
    V2_PRIORITIES,
    V2_STATUSES,
)
from db import (
    compute_sus_score,
    fetch_usability_findings,
    fetch_v2_improvements,
    get_usability_findings_counts,
    get_usability_summary,
    insert_usability_feedback,
    insert_usability_finding,
    insert_v2_improvement,
    interpret_sus_band,
    update_v2_improvement_status,
)
from report_utils import build_usability_export_df, generate_usability_pdf_bytes


def _reset_usability_form() -> None:
    """Reset all Collect Feedback form fields back to blank defaults."""
    st.session_state["uf_participant_id"] = ""
    st.session_state["uf_participant_name"] = ""
    st.session_state["uf_device_type"] = "Desktop"
    st.session_state["uf_overall_experience"] = None
    st.session_state["uf_ease_of_navigation"] = None
    st.session_state["uf_design_readability"] = None
    st.session_state["uf_mobile_usability"] = None
    st.session_state["uf_problems"] = ""
    st.session_state["uf_suggestions"] = ""
    for t_meta in USABILITY_TASKS:
        t_key = t_meta["key"]
        st.session_state[f"uf_task_comp_{t_key}"] = None
        st.session_state[f"uf_task_diff_{t_key}"] = None
        st.session_state[f"uf_task_time_{t_key}"] = None
        st.session_state[f"uf_task_comm_{t_key}"] = ""
    for i in range(1, 11):
        st.session_state[f"uf_sus_q{i}"] = None


def _reset_finding_form() -> None:
    """Reset Usability Finding inputs to blank defaults."""
    st.session_state["uf_find_section"] = None
    st.session_state["uf_find_severity"] = None
    st.session_state["uf_find_affected"] = 1
    st.session_state["uf_find_participants"] = ""
    st.session_state["uf_find_issue"] = ""
    st.session_state["uf_find_rec"] = ""


def _reset_v2_form() -> None:
    """Reset Version 2 Plan inputs to blank defaults."""
    st.session_state["uf_v2_priority"] = None
    st.session_state["uf_v2_section"] = None
    st.session_state["uf_v2_action"] = ""
    st.session_state["uf_v2_metric"] = ""


def _render_collect_tab() -> None:
    st.info(
        "**Blank Until Submitted:** All participant, task, feedback, and SUS score fields remain blank until filled by "
        "real test evaluators. Submitted entries are stored persistently in SQLite (`usability_feedback`)."
    )

    # 1. Participant Information
    with st.container(border=True):
        st.markdown("#### 1. Participant Information")
        p_c1, p_c2, p_c3, p_c4 = st.columns([1, 1.3, 1, 1])
        with p_c1:
            participant_id = st.text_input(
                "Participant ID *",
                placeholder="e.g., P1",
                key="uf_participant_id",
                help="Unique identifier such as P1, P2, P3. Duplicate IDs are prevented.",
            )
        with p_c2:
            participant_name = st.text_input(
                "Participant Name (Optional)",
                placeholder="Optional (leave blank for anonymous)",
                key="uf_participant_name",
            )
        with p_c3:
            testing_date = st.date_input(
                "Date of Testing *",
                value=datetime.now().date(),
                key="uf_testing_date",
            )
        with p_c4:
            device_type = st.selectbox(
                "Testing Device",
                ["Desktop", "Mobile", "Tablet"],
                key="uf_device_type",
            )

    # 2. Five Usability Testing Tasks (Observer Log)
    with st.container(border=True):
        st.markdown("#### 2. Five Usability Testing Tasks (Observer Record)")
        st.caption(
            "Select actual completion outcome, difficulty, completion time (seconds), and observer notes for each workflow task."
        )
        task_entries: dict[str, dict[str, object]] = {}
        for idx, task_meta in enumerate(USABILITY_TASKS, start=1):
            t_key = task_meta["key"]
            t_label = task_meta["label"]
            with st.container(border=True):
                st.markdown(f"**Task {idx}: {t_label}**")
                tc1, tc2, tc3 = st.columns([1.2, 1.2, 0.9])
                with tc1:
                    comp = st.selectbox(
                        "Completion Status *",
                        TASK_COMPLETION_OPTIONS,
                        index=None,
                        placeholder="Select status...",
                        key=f"uf_task_comp_{t_key}",
                    )
                with tc2:
                    diff = st.selectbox(
                        "Difficulty Experienced *",
                        TASK_DIFFICULTY_OPTIONS,
                        index=None,
                        placeholder="Select difficulty...",
                        key=f"uf_task_diff_{t_key}",
                    )
                with tc3:
                    t_sec = st.number_input(
                        "Time Taken (seconds) *",
                        min_value=0,
                        max_value=7200,
                        value=None,
                        step=5,
                        placeholder="sec",
                        key=f"uf_task_time_{t_key}",
                    )
                comm = st.text_input(
                    "Task Comments / Difficulties",
                    placeholder=f"Observer notes & quotes for {t_label}...",
                    key=f"uf_task_comm_{t_key}",
                )
                task_entries[t_key] = {
                    "key": t_key,
                    "label": t_label,
                    "completion": comp,
                    "difficulty": diff,
                    "time_seconds": int(t_sec) if t_sec is not None else None,
                    "comments": comm,
                }

    # 3. Participant Ratings, Observations & Suggestions
    with st.container(border=True):
        st.markdown("#### 3. User Observations, Ratings (1–5) & Suggestions")
        uf1, uf2 = st.columns(2)
        with uf1:
            overall_exp = st.radio(
                "Overall Experience (1 = Very Poor, 5 = Excellent) *",
                [1, 2, 3, 4, 5],
                index=None,
                horizontal=True,
                key="uf_overall_experience",
            )
            design_read = st.radio(
                "Design and Readability (1–5) *",
                [1, 2, 3, 4, 5],
                index=None,
                horizontal=True,
                key="uf_design_readability",
            )
        with uf2:
            ease_nav = st.radio(
                "Ease of Navigation (1–5) *",
                [1, 2, 3, 4, 5],
                index=None,
                horizontal=True,
                key="uf_ease_of_navigation",
            )
            mobile_use = st.radio(
                "Mobile Usability (1–5) *",
                [1, 2, 3, 4, 5],
                index=None,
                horizontal=True,
                key="uf_mobile_usability",
            )

        q_c1, q_c2 = st.columns(2)
        with q_c1:
            problems_text = st.text_area(
                "Observations & Problems Encountered",
                placeholder="Record genuine difficulties, errors, hesitations, or participant observations...",
                height=95,
                key="uf_problems",
            )
        with q_c2:
            suggestions_text = st.text_area(
                "Suggestions for Improvement",
                placeholder="Participant suggestions for workflow, labels, mobile layout, or exports...",
                height=95,
                key="uf_suggestions",
            )

    # 4. Standard 10-Question SUS Questionnaire
    with st.container(border=True):
        st.markdown("#### 4. System Usability Scale (SUS) Questionnaire (10 Standard Items)")
        st.caption("Scale: 1 = Strongly Disagree  →  5 = Strongly Agree (Brooke, 1996).")
        sus_raw: list[int | None] = []
        for q_num, statement in enumerate(SUS_STATEMENTS, start=1):
            ans = st.radio(
                f"Q{q_num}. {statement}",
                [1, 2, 3, 4, 5],
                index=None,
                horizontal=True,
                key=f"uf_sus_q{q_num}",
            )
            sus_raw.append(int(ans) if ans is not None else None)

        answered_count = sum(1 for v in sus_raw if v is not None)
        if answered_count == len(SUS_STATEMENTS):
            sus_ints = [int(v) for v in sus_raw if v is not None]
            live_sus = compute_sus_score(sus_ints)
            live_band = interpret_sus_band(live_sus)
            st.markdown(
                f"""
                <div style="background:#ECFDF5; border:1px solid #34D399; border-radius:8px; padding:0.75rem 1rem; margin-top:0.4rem;">
                    <strong style="color:#1B5E20;">Calculated SUS Score Preview: {live_sus:.1f} / 100</strong>
                    <span style="color:#374151; font-size:0.9rem;"> &bull; Interpretation Band: <strong>{live_band}</strong></span>
                    <div style="color:#4B5563; font-size:0.82rem; margin-top:0.2rem;">
                        Brooke (1996) Formula: [ Sum Odd (Score &minus; 1) + Sum Even (5 &minus; Score) ] &times; 2.5
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.info(
                f"SUS Score Preview: Blank until all 10 SUS ratings are selected ({answered_count}/10 answered)."
            )

    act1, act2 = st.columns([1.8, 0.9])
    with act1:
        submit_clicked = st.button(
            "Submit & Save Usability Feedback",
            type="primary",
            use_container_width=True,
            key="uf_submit_feedback_btn",
        )
    with act2:
        st.button(
            "Reset Feedback Form",
            on_click=_reset_usability_form,
            use_container_width=True,
            key="uf_reset_feedback_btn",
        )

    if submit_clicked:
        ok, msg, created = insert_usability_feedback(
            {
                "participant_id": participant_id,
                "participant_name": participant_name,
                "testing_date": testing_date.isoformat(),
                "device_type": device_type,
                "tasks": list(task_entries.values()),
                "overall_experience": overall_exp,
                "ease_of_navigation": ease_nav,
                "design_readability": design_read,
                "mobile_usability": mobile_use,
                "problems_encountered": problems_text,
                "improvement_suggestions": suggestions_text,
                "sus_answers": sus_raw,
            }
        )
        if ok and created:
            score_val = float(created["sus_score"])
            st.session_state["last_usability_receipt"] = {
                "feedback_code": created["feedback_code"],
                "participant_id": created["participant_id"],
                "tasks_completed_count": int(created["tasks_completed_count"]),
                "sus_score": score_val,
                "sus_band": interpret_sus_band(score_val),
            }
            st.session_state["_pending_uf_reset"] = True
            st.rerun()
        else:
            st.error(msg)


def _render_dashboard_tab(
    summary: dict[str, object], findings_df: pd.DataFrame, v2_df: pd.DataFrame
) -> None:
    records_df: pd.DataFrame = summary["records_df"]  # type: ignore[assignment]
    total_p = int(summary["total_participants"])  # type: ignore[arg-type]

    if total_p == 0:
        st.info(
            "No real usability feedback responses have been saved yet. Complete a session in the "
            "'1. Collect Feedback' tab to populate participant SUS scores, task completion statistics, "
            "common usability problems, and suggestions."
        )
    else:
        st.markdown("#### Aggregate SUS & Usability Metrics")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Total Participants", total_p)
        k2.metric(
            "Average SUS Score",
            f"{summary['average_sus_score']:.1f} / 100",
            delta=str(summary["sus_band"]),
            delta_color="off",
        )
        k3.metric("Task Completion Rate", f"{summary['overall_task_completion_pct']:.1f}%")
        k4.metric("Overall Experience", f"{summary['avg_overall_experience']:.2f} / 5.0")

        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Ease of Navigation", f"{summary['avg_ease_of_navigation']:.2f} / 5.0")
        r2.metric("Design & Readability", f"{summary['avg_design_readability']:.2f} / 5.0")
        r3.metric("Mobile Usability", f"{summary['avg_mobile_usability']:.2f} / 5.0")
        r4.metric(
            "SUS Range (Min–Max)",
            f"{summary['min_sus_score']:.1f} – {summary['max_sus_score']:.1f}",
        )

        st.divider()
        c_chart, c_task_chart = st.columns([1.0, 1.1])
        with c_chart:
            st.markdown("#### Individual Participant SUS Scores")
            sus_chart_df = records_df[["participant_id", "sus_score", "device_type"]].copy()
            fig_sus = px.bar(
                sus_chart_df.sort_values("participant_id"),
                x="participant_id",
                y="sus_score",
                color="device_type",
                text="sus_score",
                color_discrete_sequence=["#1B5E20", "#0284C7", "#CA8A04"],
                labels={"participant_id": "Participant", "sus_score": "SUS Score (0–100)", "device_type": "Device"},
            )
            fig_sus.add_hline(
                y=68.0,
                line_dash="dash",
                line_color="#B45309",
                annotation_text="Benchmark (68.0)",
            )
            fig_sus.update_traces(texttemplate="%{text:.1f}", textposition="outside")
            fig_sus.update_layout(
                yaxis_range=[0, 112],
                margin=dict(l=10, r=10, t=20, b=10),
                height=310,
            )
            st.plotly_chart(fig_sus, use_container_width=True)

        with c_task_chart:
            st.markdown("#### Task Completion Rate (%) Across 5 Tasks")
            t_raw_df = summary["task_summary_df"].copy()  # type: ignore[union-attr]
            fig_tasks = px.bar(
                t_raw_df,
                x="completion_rate_pct",
                y="task_label",
                orientation="h",
                text="completion_rate_pct",
                color="completion_rate_pct",
                color_continuous_scale=["#DC2626", "#CA8A04", "#1B5E20"],
                range_color=[0, 100],
                labels={"completion_rate_pct": "Completion Rate (%)", "task_label": "Usability Task"},
            )
            fig_tasks.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig_tasks.update_layout(
                xaxis_range=[0, 130],
                coloraxis_showscale=False,
                margin=dict(l=10, r=20, t=20, b=10),
                height=310,
            )
            st.plotly_chart(fig_tasks, use_container_width=True)

        st.divider()
        c_dim, c_hotspots = st.columns([1.0, 1.1])
        with c_dim:
            st.markdown("#### User Rating Breakdown (1–5)")
            dim_df = pd.DataFrame(
                [
                    {"Dimension": "Overall Experience", "Avg Rating": summary["avg_overall_experience"]},
                    {"Dimension": "Ease of Navigation", "Avg Rating": summary["avg_ease_of_navigation"]},
                    {"Dimension": "Design & Readability", "Avg Rating": summary["avg_design_readability"]},
                    {"Dimension": "Mobile Usability", "Avg Rating": summary["avg_mobile_usability"]},
                ]
            )
            fig_dim = px.bar(
                dim_df,
                x="Avg Rating",
                y="Dimension",
                orientation="h",
                text="Avg Rating",
                color_discrete_sequence=["#2E7D32"],
            )
            fig_dim.update_traces(texttemplate="%{text:.2f} / 5", textposition="outside")
            fig_dim.update_layout(
                xaxis_range=[0, 5.8],
                margin=dict(l=10, r=10, t=20, b=10),
                height=265,
            )
            st.plotly_chart(fig_dim, use_container_width=True)

        with c_hotspots:
            st.markdown("#### Common Usability Problems")
            hotspots = summary.get("common_problem_tasks", [])  # type: ignore[assignment]
            if not hotspots:
                st.success(
                    "No task failures, hint-assisted completions, or difficult task ratings reported."
                )
            else:
                for hp in hotspots:
                    with st.container(border=True):
                        st.markdown(
                            f"**{hp['task_label']}** — "
                            f"Not Completed: **{hp['not_completed']}** | "
                            f"With Hint: **{hp['completed_with_hint']}** | "
                            f"Rated Difficult: **{hp['difficult_count']}**"
                        )

        st.divider()
        st.markdown("#### Task Completion Statistics Table")
        t_df = summary["task_summary_df"].rename(  # type: ignore[union-attr]
            columns={
                "task_label": "Usability Task",
                "completed": "Done",
                "completed_with_hint": "With Hint",
                "not_completed": "Not Done",
                "completion_rate_pct": "Completion %",
                "avg_time_seconds": "Avg Time (s)",
                "most_common_difficulty": "Typical Difficulty",
            }
        )
        st.dataframe(t_df, use_container_width=True, hide_index=True)

        st.markdown("#### Individual Participant Scores & Feedback")
        disp_df = records_df[
            [
                "feedback_code",
                "participant_id",
                "participant_name",
                "testing_date",
                "device_type",
                "tasks_completed_count",
                "sus_score",
                "overall_experience",
                "ease_of_navigation",
                "design_readability",
                "mobile_usability",
            ]
        ].copy()
        disp_df["participant_name"] = disp_df["participant_name"].replace("", "Anonymous")
        disp_df["sus_band"] = disp_df["sus_score"].map(lambda s: interpret_sus_band(float(s)))
        disp_df = disp_df.rename(
            columns={
                "feedback_code": "Feedback ID",
                "participant_id": "Participant",
                "participant_name": "Name",
                "testing_date": "Test Date",
                "device_type": "Device",
                "tasks_completed_count": "Tasks (/5)",
                "sus_score": "SUS Score",
                "sus_band": "SUS Band",
                "overall_experience": "Overall",
                "ease_of_navigation": "Nav",
                "design_readability": "Design",
                "mobile_usability": "Mobile",
            }
        )
        st.dataframe(disp_df, use_container_width=True, hide_index=True)

        p_labels = [
            f"{r['participant_id']} ({r['testing_date']}) — SUS {float(r['sus_score']):.1f}"
            for _, r in records_df.iterrows()
        ]
        selected_idx = st.selectbox(
            "Inspect Individual Session Log",
            options=list(range(len(records_df))),
            format_func=lambda idx: p_labels[idx],
            key="uf_inspect_participant",
        )
        sel_row = records_df.iloc[int(selected_idx)]
        with st.container(border=True):
            try:
                t_list = json.loads(str(sel_row["tasks_json"]))
            except json.JSONDecodeError:
                t_list = []
            if t_list:
                t_detail_df = pd.DataFrame(t_list)[
                    ["label", "completion", "difficulty", "time_seconds", "comments"]
                ].rename(
                    columns={
                        "label": "Task",
                        "completion": "Completion",
                        "difficulty": "Difficulty",
                        "time_seconds": "Time (s)",
                        "comments": "Comments",
                    }
                )
                st.dataframe(t_detail_df, use_container_width=True, hide_index=True)

            try:
                sus_q = json.loads(str(sel_row["sus_answers_json"]))
            except json.JSONDecodeError:
                sus_q = []
            if sus_q:
                q_summary = " | ".join(f"Q{i + 1}: {v}" for i, v in enumerate(sus_q))
                st.caption(f"**Individual SUS Ratings (1–5):** {q_summary}")

        st.divider()
        st.markdown("#### Observations & Participant Suggestions")
        issues_items = summary["issues_and_suggestions"]  # type: ignore[assignment]
        if not issues_items:
            st.caption("No qualitative problems or suggestions were entered in saved sessions.")
        else:
            for item in issues_items:
                with st.container(border=True):
                    who = item["participant_name"] or "Anonymous"
                    st.markdown(
                        f"**{item['participant_id']}** ({who}) &bull; {item['testing_date']} "
                        f"&bull; `{item['feedback_code']}`"
                    )
                    if item["problems"]:
                        st.markdown(f"- **Observations / Problems:** {item['problems']}")
                    if item["suggestions"]:
                        st.markdown(f"- **Suggestions:** {item['suggestions']}")

    st.divider()
    st.markdown("#### Export Complete Feedback Reports (CSV & PDF)")
    export_df = build_usability_export_df(records_df)
    csv_bytes = export_df.to_csv(index=False).encode("utf-8")
    pdf_bytes = generate_usability_pdf_bytes(
        summary, records_df, findings_df=findings_df, v2_df=v2_df
    )
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Usability Feedback CSV",
            data=csv_bytes,
            file_name=f"ecoforge_usability_feedback_{stamp}.csv",
            mime="text/csv",
            use_container_width=True,
            key="uf_download_csv",
        )
    with d2:
        st.download_button(
            "Download Usability Report PDF",
            data=pdf_bytes,
            file_name=f"ecoforge_usability_report_{stamp}.pdf",
            mime="application/pdf",
            use_container_width=True,
            key="uf_download_pdf",
        )


def _render_findings_tab(records_df: pd.DataFrame) -> None:
    counts = get_usability_findings_counts()
    findings_df = fetch_usability_findings()

    st.markdown("#### Usability Findings Severity Summary")
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Critical (Blocker)", counts["Critical"])
    s2.metric("Major (High Friction)", counts["Major"])
    s3.metric("Minor (Low Friction)", counts["Minor"])
    s4.metric("Total Findings", counts["total"])

    with st.expander("Severity Rating Criteria (Critical / Major / Minor)", expanded=False):
        st.markdown(
            """
            - **Critical:** Blocks task completion, causes unrecoverable workflow errors, or prevents participants from completing core steps without facilitator intervention.
            - **Major:** Causes noticeable delay, wrong navigation path, repeated validation errors, or visible confusion before recovery.
            - **Minor:** Cosmetic alignment, minor label wording ambiguity, or slight preference friction without blocking completion.
            """
        )

    with st.container(border=True):
        st.markdown("#### Log Genuine Usability Finding")
        fc1, fc2, fc3, fc4 = st.columns([1.2, 0.9, 0.8, 1.1])
        with fc1:
            find_section = st.selectbox(
                "Workflow Section *",
                USABILITY_FINDING_SECTIONS,
                index=None,
                placeholder="Select section...",
                key="uf_find_section",
            )
        with fc2:
            find_severity = st.selectbox(
                "Severity Level *",
                FINDING_SEVERITIES,
                index=None,
                placeholder="Select severity...",
                key="uf_find_severity",
            )
        with fc3:
            find_affected = st.number_input(
                "Participants Affected *",
                min_value=1,
                max_value=50,
                value=1,
                step=1,
                key="uf_find_affected",
            )
        with fc4:
            participant_opts = (
                records_df["participant_id"].tolist() if not records_df.empty else []
            )
            find_participants = st.text_input(
                "Participant ID(s) Observed",
                placeholder=", ".join(participant_opts[:3]) if participant_opts else "e.g., P1, P2",
                key="uf_find_participants",
            )

        ft1, ft2 = st.columns(2)
        with ft1:
            find_issue = st.text_area(
                "Observed Usability Issue & Evidence *",
                placeholder="Describe exact participant difficulty observed during testing...",
                height=85,
                key="uf_find_issue",
            )
        with ft2:
            find_rec = st.text_area(
                "Concrete UI / Workflow Recommendation *",
                placeholder="Specific change recommended to eliminate this usability issue...",
                height=85,
                key="uf_find_rec",
            )

        if st.button(
            "Save Usability Finding",
            type="primary",
            use_container_width=True,
            key="uf_save_finding_btn",
        ):
            ok_f, msg_f, created_f = insert_usability_finding(
                {
                    "workflow_section": find_section or "",
                    "severity": find_severity or "",
                    "affected_count": int(find_affected),
                    "linked_participants": find_participants,
                    "issue_description": find_issue,
                    "recommendation": find_rec,
                }
            )
            if ok_f and created_f:
                st.session_state["last_finding_notice"] = (
                    f"Logged {created_f['severity']} finding {created_f['finding_code']} ({created_f['workflow_section']})."
                )
                st.session_state["_pending_find_reset"] = True
                st.rerun()
            else:
                st.error(msg_f)

    if st.session_state.get("last_finding_notice"):
        st.success(st.session_state.pop("last_finding_notice"))

    st.divider()
    st.markdown("#### Recorded Usability Findings")
    if findings_df.empty:
        st.info(
            "No usability findings have been logged yet. Review submitted participant feedback above and log real Critical, Major, or Minor findings here."
        )
    else:
        show_f = findings_df[
            [
                "finding_code",
                "severity",
                "workflow_section",
                "affected_count",
                "linked_participants",
                "issue_description",
                "recommendation",
                "created_at",
            ]
        ].rename(
            columns={
                "finding_code": "Finding ID",
                "severity": "Severity",
                "workflow_section": "Workflow Section",
                "affected_count": "Affected",
                "linked_participants": "Participants",
                "issue_description": "Observed Issue",
                "recommendation": "Recommendation",
                "created_at": "Logged At",
            }
        )
        st.dataframe(show_f, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Usability Findings CSV",
            data=show_f.to_csv(index=False).encode("utf-8"),
            file_name=f"ecoforge_usability_findings_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
            key="uf_download_findings_csv",
        )


def _render_v2_plan_tab(records_df: pd.DataFrame, findings_df: pd.DataFrame) -> None:
    v2_df = fetch_v2_improvements()
    has_evidence = (not records_df.empty) or (not findings_df.empty)

    if not has_evidence:
        st.warning(
            "**Evidence-Based Rule:** Submit real participant feedback (`1. Collect Feedback`) or log verified findings "
            "(`3. Usability Findings`) first so Version 2 improvements stay grounded in actual user data."
        )
    else:
        st.success(
            f"Linked Evidence Available: **{len(records_df)}** participant session(s) and "
            f"**{len(findings_df)}** logged usability finding(s)."
        )

    finding_choices = ["Feedback-Based (No Finding Code)"]
    if not findings_df.empty:
        finding_choices.extend(
            f"{r['finding_code']} ({r['severity']} · {r['workflow_section']})"
            for _, r in findings_df.iterrows()
        )

    with st.container(border=True):
        st.markdown("#### Add Version 2 Improvement Item")
        vc1, vc2, vc3 = st.columns([0.9, 1.1, 1.2])
        with vc1:
            v2_priority = st.selectbox(
                "Priority Level *",
                V2_PRIORITIES,
                index=None,
                placeholder="Select priority...",
                key="uf_v2_priority",
            )
        with vc2:
            v2_section = st.selectbox(
                "Target Section *",
                USABILITY_FINDING_SECTIONS,
                index=None,
                placeholder="Select section...",
                key="uf_v2_section",
            )
        with vc3:
            v2_finding_sel = st.selectbox(
                "Linked Usability Finding / Source",
                finding_choices,
                key="uf_v2_finding",
            )

        va1, va2 = st.columns(2)
        with va1:
            v2_action = st.text_area(
                "Planned Version 2 Improvement *",
                placeholder="Describe the concrete V2 enhancement driven by actual participant feedback...",
                height=85,
                key="uf_v2_action",
            )
        with va2:
            v2_metric = st.text_area(
                "Verification Metric & Target Outcome *",
                placeholder="e.g., Reduce task completion time < 30s; eliminate navigation error in P1–P3 retest.",
                height=85,
                key="uf_v2_metric",
            )

        if st.button(
            "Add to Version 2 Improvement Plan",
            type="primary",
            use_container_width=True,
            key="uf_save_v2_btn",
        ):
            if not has_evidence:
                st.error(
                    "Cannot add a Version 2 plan item yet: please submit at least one real participant response or usability finding first."
                )
            else:
                linked_code = (
                    v2_finding_sel.split(" ", 1)[0]
                    if v2_finding_sel.startswith("UFND-")
                    else "User Feedback"
                )
                ok_v, msg_v, created_v = insert_v2_improvement(
                    {
                        "finding_code": linked_code,
                        "priority": v2_priority or "",
                        "target_section": v2_section or "",
                        "improvement_action": v2_action,
                        "verification_metric": v2_metric,
                        "status": "Planned",
                    }
                )
                if ok_v and created_v:
                    st.session_state["last_v2_notice"] = (
                        f"Added {created_v['plan_code']} ({created_v['priority']}) to Version 2 Improvement Plan."
                    )
                    st.session_state["_pending_v2_reset"] = True
                    st.rerun()
                else:
                    st.error(msg_v)

    if st.session_state.get("last_v2_notice"):
        st.success(st.session_state.pop("last_v2_notice"))

    st.divider()
    st.markdown("#### Version 2 Improvement Roadmap")
    if v2_df.empty:
        st.info("No Version 2 improvements planned yet. Add items grounded in verified feedback above.")
    else:
        show_v2 = v2_df[
            [
                "plan_code",
                "priority",
                "finding_code",
                "target_section",
                "improvement_action",
                "verification_metric",
                "status",
                "updated_at",
            ]
        ].rename(
            columns={
                "plan_code": "Plan ID",
                "priority": "Priority",
                "finding_code": "Linked Source",
                "target_section": "Target Section",
                "improvement_action": "Planned V2 Improvement",
                "verification_metric": "Verification Metric",
                "status": "Status",
                "updated_at": "Updated At",
            }
        )
        st.dataframe(show_v2, use_container_width=True, hide_index=True)

        # Inline status updater
        with st.container(border=True):
            st.markdown("**Update Improvement Status**")
            u1, u2, u3 = st.columns([1.6, 1.0, 0.9])
            plan_labels = [
                f"{r['plan_code']} — {r['target_section']} ({r['status']})"
                for _, r in v2_df.iterrows()
            ]
            with u1:
                sel_p_idx = st.selectbox(
                    "Select Version 2 Item",
                    options=list(range(len(v2_df))),
                    format_func=lambda idx: plan_labels[idx],
                    key="uf_v2_status_select",
                )
            with u2:
                new_st = st.selectbox("New Status", V2_STATUSES, key="uf_v2_new_status")
            with u3:
                st.write("")
                st.write("")
                if st.button("Update Status", key="uf_v2_update_status_btn", use_container_width=True):
                    target_id = int(v2_df.iloc[int(sel_p_idx)]["id"])
                    ok_u, msg_u = update_v2_improvement_status(target_id, new_st)
                    if ok_u:
                        st.session_state["last_v2_notice"] = msg_u
                        st.rerun()
                    else:
                        st.error(msg_u)

        st.download_button(
            "Download Version 2 Improvement Plan CSV",
            data=show_v2.to_csv(index=False).encode("utf-8"),
            file_name=f"ecoforge_v2_improvement_plan_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
            key="uf_download_v2_csv",
        )


def render_usability_feedback(navigate_to: Callable[[str], None]) -> None:
    """Render Section 6: Usability Feedback, SUS Scoring, Findings & Version 2 Plan."""
    if st.session_state.pop("_pending_uf_reset", False):
        _reset_usability_form()
    if st.session_state.pop("_pending_find_reset", False):
        _reset_finding_form()
    if st.session_state.pop("_pending_v2_reset", False):
        _reset_v2_form()

    st.subheader("6. Usability Feedback")
    st.caption(
        "Collect genuine moderated testing feedback across all 5 workflows, compute Brooke (1996) SUS scores automatically, "
        "categorize Critical/Major/Minor findings, plan Version 2 improvements, and export CSV/PDF reports."
    )

    receipt = st.session_state.get("last_usability_receipt")
    if receipt:
        with st.container(border=True):
            st.success(
                f"Saved evaluation **{receipt['feedback_code']}** for Participant **{receipt['participant_id']}** "
                f"| Tasks Completed: **{receipt['tasks_completed_count']}/5** "
                f"| Calculated SUS Score: **{receipt['sus_score']:.1f} / 100** ({receipt['sus_band']})"
            )
            r_c1, r_c2 = st.columns([1.4, 0.8])
            with r_c1:
                st.caption("Open '2. Feedback Dashboard' below to review charts, findings, and export CSV/PDF reports.")
            with r_c2:
                if st.button("Dismiss Notice", key="uf_dismiss_receipt", use_container_width=True):
                    st.session_state.pop("last_usability_receipt", None)
                    st.rerun()

    summary = get_usability_summary()
    records_df: pd.DataFrame = summary["records_df"]
    findings_df = fetch_usability_findings()
    v2_df = fetch_v2_improvements()

    tab_collect, tab_dash, tab_findings, tab_v2 = st.tabs(
        [
            "📝 1. Collect Feedback",
            "📊 2. Feedback Dashboard",
            "🔍 3. Usability Findings",
            "🚀 4. Version 2 Plan",
        ]
    )

    with tab_collect:
        _render_collect_tab()
    with tab_dash:
        _render_dashboard_tab(summary, findings_df, v2_df)
    with tab_findings:
        _render_findings_tab(records_df)
    with tab_v2:
        _render_v2_plan_tab(records_df, findings_df)

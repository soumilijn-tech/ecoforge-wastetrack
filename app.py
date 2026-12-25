"""ECOFORGE – WasteTrack: Streamlit entry point."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import streamlit as st

_ROOT_DIR = str(Path(__file__).resolve().parent)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)


def _ensure_fresh_local_modules() -> None:
    """Reload local submodules if Streamlit Cloud pulled code into a warm worker."""
    root_path = Path(_ROOT_DIR).resolve()
    reloaded = False

    def _sync_mod(mod_name: str, required_attrs: tuple[str, ...]) -> None:
        nonlocal reloaded
        expected_file = (root_path / f"{mod_name}.py").resolve()
        mod = importlib.import_module(mod_name)
        mod_file = getattr(mod, "__file__", None)
        wrong_origin = mod_file is None or Path(mod_file).resolve() != expected_file
        if wrong_origin:
            sys.modules.pop(mod_name, None)
            importlib.import_module(mod_name)
            reloaded = True
        elif not all(hasattr(mod, attr) for attr in required_attrs):
            importlib.reload(mod)
            reloaded = True

    _sync_mod("config", ("SUS_STATEMENTS", "FINDING_SEVERITIES", "V2_PRIORITIES", "WEIGHT_UNITS"))
    _sync_mod("db", ("compute_sus_score", "insert_usability_finding", "insert_v2_improvement"))
    _sync_mod("report_utils", ("generate_usability_pdf_bytes",))

    if reloaded:
        for mod_name in (
            "sections.qr_scanner",
            "sections.waste_weighing",
            "sections.waste_recording",
            "sections.waste_records",
            "sections.supervisor_dashboard",
            "sections.usability_feedback",
        ):
            if mod_name in sys.modules:
                importlib.reload(sys.modules[mod_name])


_ensure_fresh_local_modules()

from config import (
    APP_NAME,
    APP_TAGLINE,
    CONCEPT_SCOPE,
    WORKFLOW_SECTIONS,
    get_display_db_path,
)
from db import get_dashboard_summary, list_pending_sync
from sections.qr_scanner import render_qr_scanner
from sections.supervisor_dashboard import render_supervisor_dashboard
from sections.usability_feedback import render_usability_feedback
from sections.waste_recording import render_waste_recording
from sections.waste_records import render_waste_records
from sections.waste_weighing import render_waste_weighing
from seed_data import seed_database

st.set_page_config(
    page_title=APP_NAME,
    page_icon="♻️",
    layout="wide",
    initial_sidebar_state="expanded",
)

_CUSTOM_CSS = """
<style>
    .stApp {
        background-color: #F5F8F5;
        color: #1F2933;
    }
    .ecoforge-banner {
        background: linear-gradient(135deg, #1B5E20 0%, #2E7D32 65%, #37474F 100%);
        color: #FFFFFF;
        padding: 1.05rem 1.35rem;
        border-radius: 12px;
        margin-bottom: 0.75rem;
        box-shadow: 0 2px 8px rgba(27, 94, 32, 0.14);
    }
    .ecoforge-banner h2 {
        margin: 0;
        color: #FFFFFF;
        font-size: 1.45rem;
        font-weight: 700;
    }
    .ecoforge-banner p {
        margin: 0.25rem 0 0 0;
        color: #E8F5E9;
        font-size: 0.92rem;
    }
    .ecoforge-pill {
        display: inline-block;
        background: rgba(255, 255, 255, 0.18);
        border: 1px solid rgba(255, 255, 255, 0.35);
        color: #FFFFFF;
        padding: 0.16rem 0.6rem;
        border-radius: 999px;
        font-size: 0.76rem;
        font-weight: 600;
        margin-top: 0.45rem;
    }
    .ecoforge-card {
        background-color: #FFFFFF;
        border: 1px solid #D1E3D3;
        border-left: 5px solid #2E7D32;
        border-radius: 10px;
        padding: 0.95rem 1.1rem;
        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
    }
    .ecoforge-badge {
        display: inline-block;
        background-color: #E8F5E9;
        color: #1B5E20;
        border: 1px solid #A5D6A7;
        padding: 0.15rem 0.55rem;
        border-radius: 6px;
        font-size: 0.78rem;
        font-weight: 700;
    }
    [data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #DCE7DD;
        border-radius: 10px;
        padding: 0.65rem 0.85rem;
    }
    [data-testid="stMetricValue"] {
        font-size: 1.45rem;
    }
    [data-testid="stBaseButton-secondary"],
    [data-testid="stBaseButton-primary"] {
        white-space: normal !important;
        line-height: 1.2 !important;
        padding: 0.42rem 0.5rem !important;
    }
    [data-testid="stBaseButton-secondary"] p,
    [data-testid="stBaseButton-primary"] p {
        font-size: 0.86rem !important;
        white-space: normal !important;
        line-height: 1.2 !important;
    }
    .ecoforge-demo-strip {
        background-color: #FFFFFF;
        border: 1px solid #A5D6A7;
        border-left: 5px solid #1B5E20;
        border-radius: 10px;
        padding: 0.75rem 1rem;
        margin-bottom: 0.75rem;
    }
    .ecoforge-step-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-top: 0.45rem;
    }
    .ecoforge-step-done {
        background-color: #E8F5E9;
        color: #1B5E20;
        border: 1px solid #81C784;
        border-radius: 999px;
        padding: 0.16rem 0.65rem;
        font-size: 0.78rem;
        font-weight: 700;
    }
    .ecoforge-step-active {
        background-color: #1B5E20;
        color: #FFFFFF;
        border: 1px solid #1B5E20;
        border-radius: 999px;
        padding: 0.16rem 0.65rem;
        font-size: 0.78rem;
        font-weight: 700;
    }
    .ecoforge-step-pending {
        background-color: #F3F4F6;
        color: #4B5563;
        border: 1px solid #D1D5DB;
        border-radius: 999px;
        padding: 0.16rem 0.65rem;
        font-size: 0.78rem;
        font-weight: 600;
    }
    @media (max-width: 768px) {
        .stApp {
            overflow-x: hidden;
        }
        .ecoforge-banner {
            padding: 0.85rem 1rem;
        }
        .ecoforge-banner h2 {
            font-size: 1.2rem;
        }
        .stButton > button {
            min-height: 2.65rem;
        }
    }
</style>
"""


def navigate_to(section_name: str) -> None:
    """Safely switch active workflow section before the sidebar radio renders."""
    if section_name in WORKFLOW_SECTIONS:
        st.session_state["_pending_section"] = section_name
        st.rerun()


def _init_app_state() -> None:
    if not st.session_state.get("_db_initialized"):
        seed_database()
        st.session_state["_db_initialized"] = True

    if "_pending_section" in st.session_state:
        st.session_state["active_section"] = st.session_state.pop("_pending_section")

    if "active_section" not in st.session_state:
        st.session_state["active_section"] = WORKFLOW_SECTIONS[0]

    if "offline_mode" not in st.session_state:
        st.session_state["offline_mode"] = False

    if "demo_mode" not in st.session_state:
        st.session_state["demo_mode"] = False


def _reset_demo_walkthrough() -> None:
    """Reset transient workflow session state to restart the guided walkthrough cleanly."""
    for key in [
        "scanned_point",
        "scan_method",
        "last_raw_qr",
        "weighed_payload",
        "last_submission_receipt",
        "draft_tx_id",
        "_last_synced_qr_for_recording",
    ]:
        st.session_state.pop(key, None)
    st.session_state["offline_mode"] = False
    navigate_to(WORKFLOW_SECTIONS[0])


def _render_sidebar() -> str:
    with st.sidebar:
        st.markdown(f"### ♻️ {APP_NAME}")
        st.caption(APP_TAGLINE)
        st.divider()

        selected_section = st.radio(
            "Main Workflow Sections",
            options=WORKFLOW_SECTIONS,
            key="active_section",
            format_func=lambda name: f"{WORKFLOW_SECTIONS.index(name) + 1}. {name}",
        )

        st.divider()
        st.markdown("**Connectivity Mode (Prototype Simulation)**")
        offline = st.toggle(
            "Simulate Offline Mode",
            key="offline_mode",
            help="Demonstrates the unexpected offline scenario using a simulated pending-record queue.",
        )
        pending_count = len(list_pending_sync(status_filter="PENDING"))
        if offline:
            st.warning(f"OFFLINE SIMULATION ON • Pending Queue: {pending_count}")
            st.caption(
                "Prototype note: Uses an in-app pending queue table rather than genuine native offline storage."
            )
        else:
            st.success(f"ONLINE • SQLite Ready (Pending Queue: {pending_count})")

        st.divider()
        st.markdown("**Walkthrough Controls**")
        st.toggle(
            "Guided Demonstration Mode",
            key="demo_mode",
            help="Displays a guided 5-step workflow bar and live completion tracker.",
        )

        st.divider()
        with st.expander("System Capabilities & Scope"):
            st.markdown(
                """
                - **Workflow:** QR Scan → Weighing → Recording → SQLite Storage → Supervisor Review
                - **Offline Continuity:** In-app pending queue with sync & duplicate transaction checks
                - **Modules:** OpenCV QR decode, sample QR PNG/ZIP downloads, manual fallback, colour-coded waste segregation, reuse & recycling percentages, 4-department analytics, supervisor alerts, photo evidence upload, authorised audit edit history, Plotly charts, PDF & CSV daily/weekly/monthly reports
                - **External Integrations:** Live scale RS-232/Bluetooth hardware APIs and enterprise ERP/SSO connectors are excluded from this standalone deployment
                - **Supervisor PIN:** Configured via `ECOFORGE_SUPERVISOR_PIN` (Streamlit Secrets or env var)
                """
            )
        st.caption(f"SQLite Store: `{get_display_db_path()}`")
    return selected_section


def _render_compact_home_overview(active_section: str) -> None:
    summary = get_dashboard_summary(include_demo=True)
    recent_df = summary["recent_records"]
    latest_value = "None"
    latest_delta = None
    if not recent_df.empty:
        top = recent_df.iloc[0]
        latest_value = f"{float(top['measured_weight_kg']):.2f} kg"
        latest_delta = str(top["record_code"])

    st.markdown(
        f"""
        <div class="ecoforge-banner">
            <h2>♻️ {APP_NAME}</h2>
            <p style="font-size:1rem; font-weight:600; color:#FFFFFF; margin-top:0.2rem;">{APP_TAGLINE}</p>
            <p>{CONCEPT_SCOPE} &bull; Workflow: QR Scanning &rarr; Waste Weighing &rarr; Mobile Recording &rarr; Data Storage &rarr; Supervisor Review</p>
            <span class="ecoforge-pill">INDUSTRIAL OPERATIONS PLATFORM &bull; SAMPLE DEMONSTRATION DATA LABELLED</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    rr = summary["reuse_recycling"]
    alerts = summary["alerts"]
    m1.metric(
        "Total Recorded Waste",
        f"{summary['total_weight_kg']:,.2f} kg",
        delta=f"{rr['diversion_rate_pct']:.1f}% Reusable/Recyclable",
        delta_color="off",
    )
    m2.metric("Saved SQLite Entries", summary["total_records"])
    m3.metric(
        "Pending Sync / Alerts",
        f"{summary['pending_sync_count']} / {alerts['total_alerts']}",
    )
    m4.metric("Latest Entry", latest_value, delta=latest_delta, delta_color="off")

    if len(WORKFLOW_SECTIONS) == 6:
        nav_cols = st.columns([1.0, 0.92, 0.95, 0.88, 1.28, 1.20])
    else:
        nav_cols = st.columns(len(WORKFLOW_SECTIONS))
    for idx, section_name in enumerate(WORKFLOW_SECTIONS):
        is_current = section_name == active_section
        btn_type = "primary" if is_current else "secondary"
        if nav_cols[idx].button(
            f"{idx + 1}. {section_name}",
            key=f"top_nav_{idx}",
            type=btn_type,
            use_container_width=True,
        ):
            navigate_to(section_name)

    st.divider()


_DEMO_TALKING_POINTS = {
    "QR Code Scanner": "Step 1 — Decode a Kolkata/Howrah collection point QR via OpenCV or Manual Fallback. Highlight that QR identifies the collection point only, not waste weight.",
    "Waste Weighing": "Step 2 — Enter the actual weight read from a mill weighing scale (> 0 kg) and select one of the 5 jute waste categories.",
    "Waste Recording": "Step 3 — Submit directly to SQLite, or toggle Simulate Offline Mode in the sidebar to demonstrate the pending queue and duplicate prevention.",
    "Waste Records": "Step 4 — Verify persistent SQLite storage, filter clearly labelled SAMPLE_DEMO vs LIVE_ENTRY rows, and show audit-logged corrections.",
    "Supervisor Dashboard": "Step 5 — Review total recorded kg, department & category Plotly charts, recent entries, and downloadable CSV reports.",
    "Usability Feedback": "Step 6 — Record real participant testing observations across all 5 workflows, gather feedback, compute SUS scores automatically, and export CSV/PDF reports.",
}


def _render_guided_demo_bar(active_section: str) -> None:
    if not st.session_state.get("demo_mode"):
        return

    has_scan = bool(st.session_state.get("scanned_point"))
    has_weight = bool(st.session_state.get("weighed_payload"))
    has_receipt = bool(st.session_state.get("last_submission_receipt"))
    completion_map = {
        "QR Code Scanner": has_scan,
        "Waste Weighing": has_weight,
        "Waste Recording": has_receipt,
        "Waste Records": has_receipt,
        "Supervisor Dashboard": active_section in ("Supervisor Dashboard", "Usability Feedback") and has_receipt,
        "Usability Feedback": bool(st.session_state.get("last_usability_receipt")),
    }
    labels = [
        ("1. QR Scan", "QR Code Scanner"),
        ("2. Waste Weighing", "Waste Weighing"),
        ("3. Waste Recording", "Waste Recording"),
        ("4. Database Storage", "Waste Records"),
        ("5. Supervisor Dashboard", "Supervisor Dashboard"),
        ("6. Usability Feedback", "Usability Feedback"),
    ]

    pills_html = []
    for short_label, sec_key in labels:
        if sec_key == active_section:
            cls = "ecoforge-step-active"
            prefix = "▶ "
        elif completion_map.get(sec_key):
            cls = "ecoforge-step-done"
            prefix = "✓ "
        else:
            cls = "ecoforge-step-pending"
            prefix = ""
        pills_html.append(f'<span class="{cls}">{prefix}{short_label}</span>')

    st.markdown(
        f"""
        <div class="ecoforge-demo-strip">
            <strong style="color:#1B5E20;">Guided Demonstration Mode</strong>
            <span style="font-size:0.86rem; color:#374151;"> &mdash; {_DEMO_TALKING_POINTS[active_section]}</span>
            <div class="ecoforge-step-row">{''.join(pills_html)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c_next, c_reset = st.columns([1.2, 1.0])
    current_idx = WORKFLOW_SECTIONS.index(active_section)
    with c_next:
        if current_idx < len(WORKFLOW_SECTIONS) - 1:
            next_sec = WORKFLOW_SECTIONS[current_idx + 1]
            if st.button(f"Next Workflow Step: {current_idx + 2}. {next_sec} →", use_container_width=True):
                navigate_to(next_sec)
        else:
            if st.button("Walkthrough Complete — Restart at Step 1", use_container_width=True):
                navigate_to(WORKFLOW_SECTIONS[0])
    with c_reset:
        if st.button("Reset Demo Workflow State", use_container_width=True):
            _reset_demo_walkthrough()


def main() -> None:
    st.markdown(_CUSTOM_CSS, unsafe_allow_html=True)
    _init_app_state()
    active_section = _render_sidebar()
    _render_compact_home_overview(active_section)
    _render_guided_demo_bar(active_section)

    if active_section == "QR Code Scanner":
        render_qr_scanner(navigate_to)
    elif active_section == "Waste Weighing":
        render_waste_weighing(navigate_to)
    elif active_section == "Waste Recording":
        render_waste_recording(navigate_to)
    elif active_section == "Waste Records":
        render_waste_records(navigate_to)
    elif active_section == "Supervisor Dashboard":
        render_supervisor_dashboard(navigate_to)
    elif active_section == "Usability Feedback":
        render_usability_feedback(navigate_to)


if __name__ == "__main__":
    main()

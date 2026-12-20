"""Configuration, constants, and demonstration collection points for ECOFORGE – WasteTrack."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
SAMPLE_QR_DIR = ASSETS_DIR / "sample_qrs"
DEFAULT_DB_PATH = BASE_DIR / "data" / "wastetrack.db"
DEFAULT_UPLOADS_DIR = BASE_DIR / "data" / "uploads"

APP_NAME = "ECOFORGE – WasteTrack"
APP_TAGLINE = "Smart Industrial Waste Management & Monitoring System"
CONCEPT_SCOPE = "Jute Manufacturing Waste Operations • Kolkata & Howrah, West Bengal"

WORKFLOW_SECTIONS = [
    "QR Code Scanner",
    "Waste Weighing",
    "Waste Recording",
    "Waste Records",
    "Supervisor Dashboard",
]

WASTE_CATEGORIES = [
    "Short Jute Fibres",
    "Jute Caddies",
    "Broken Yarn",
    "Fabric Cuttings",
    "Rejected Products",
]

CATEGORY_ALIASES = {
    "Short Fibres": "Short Jute Fibres",
}

WASTE_CATEGORY_META = {
    "Short Jute Fibres": {
        "color": "#1B5E20",
        "bg": "#E8F5E9",
        "border": "#81C784",
        "recovery_stream": "Recyclable",
        "handling_hint": "Fibre recovery & re-carding",
    },
    "Jute Caddies": {
        "color": "#B45309",
        "bg": "#FEF3C7",
        "border": "#F59E0B",
        "recovery_stream": "Recyclable",
        "handling_hint": "Briquetting, boiler fuel or felt pulp",
    },
    "Broken Yarn": {
        "color": "#0369A1",
        "bg": "#E0F2FE",
        "border": "#38BDF8",
        "recovery_stream": "Reusable",
        "handling_hint": "Direct re-spinning / weft reuse",
    },
    "Fabric Cuttings": {
        "color": "#0F766E",
        "bg": "#CCFBF1",
        "border": "#2DD4BF",
        "recovery_stream": "Reusable",
        "handling_hint": "Secondary sacking, patches & craft reuse",
    },
    "Rejected Products": {
        "color": "#B91C1C",
        "bg": "#FEE2E2",
        "border": "#F87171",
        "recovery_stream": "Non-Reusable",
        "handling_hint": "Quality hold / scrap disposal unless downgraded",
    },
}

RECOVERY_STREAMS = ["Reusable", "Recyclable", "Non-Reusable"]
RECOVERY_STREAM_COLORS = {
    "Reusable": "#0284C7",
    "Recyclable": "#2E7D32",
    "Non-Reusable": "#DC2626",
}

DEPARTMENTS = ["Fibre Preparation", "Spinning", "Weaving", "Cutting"]
DEPARTMENT_ALIASES = {
    "Preparing & Carding": "Fibre Preparation",
    "Batching & Selection": "Fibre Preparation",
    "Beaming & Winding": "Spinning",
    "Finishing & Inspection": "Cutting",
}

COLLECTION_STATUSES = ["Collected", "Pending Pickup", "Needs Verification"]

CITIES = ["Kolkata", "Howrah"]

SHIFTS = ["Shift A (06:00–14:00)", "Shift B (14:00–22:00)", "Shift C (22:00–06:00)"]

STORAGE_DESTINATIONS = [
    "Fibre Recovery Bay (Recycling)",
    "Caddies Briquetting / Boiler Fuel Shed",
    "Re-Spinning / Reprocessing Bin",
    "Authorized Recycled Felt & Paper Vendor Bay",
    "Quality Hold & Rejection Cage",
]

MAX_SINGLE_WEIGHT_KG = 2500.0
HIGH_WEIGHT_WARNING_KG = 500.0
DEFAULT_HIGH_BATCH_ALERT_KG = 60.0


def normalize_waste_category(category: str) -> str:
    """Normalize legacy category names to current segregation labels."""
    cleaned = (category or "").strip()
    return CATEGORY_ALIASES.get(cleaned, cleaned)


def normalize_department(department: str) -> str:
    """Normalize legacy department labels to the four standard mill departments."""
    cleaned = (department or "").strip()
    return DEPARTMENT_ALIASES.get(cleaned, cleaned)


def get_category_meta(category: str) -> dict[str, str]:
    """Return colour and recovery stream metadata for a waste category."""
    normalized = normalize_waste_category(category)
    return WASTE_CATEGORY_META.get(
        normalized,
        {
            "color": "#374151",
            "bg": "#F3F4F6",
            "border": "#D1D5DB",
            "recovery_stream": "Non-Reusable",
            "handling_hint": "General handling",
        },
    )


def render_category_badge_html(category: str) -> str:
    """Render an inline HTML colour-coded badge for a waste category."""
    normalized = normalize_waste_category(category)
    meta = get_category_meta(normalized)
    return (
        f'<span style="display:inline-block; background:{meta["bg"]}; color:{meta["color"]}; '
        f'border:1px solid {meta["border"]}; border-radius:999px; padding:0.15rem 0.65rem; '
        f'font-size:0.78rem; font-weight:700;">{normalized} &bull; {meta["recovery_stream"]}</span>'
    )


def _read_config_value(key: str) -> str:
    """Read configuration from OS environment variables first, then Streamlit secrets."""
    env_val = os.environ.get(key, "").strip()
    if env_val:
        return env_val
    try:
        import streamlit as st

        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return ""


def get_supervisor_pin() -> str | None:
    """Resolve supervisor authorisation PIN from ECOFORGE_SUPERVISOR_PIN or st.secrets."""
    val = _read_config_value("ECOFORGE_SUPERVISOR_PIN")
    return val or None


def is_supervisor_pin_configured() -> bool:
    """Return True when ECOFORGE_SUPERVISOR_PIN is configured via env or Streamlit secrets."""
    return get_supervisor_pin() is not None

# Clearly labelled synthetic demonstration collection points across Kolkata & Howrah.
DEMO_COLLECTION_POINTS = [
    {
        "qr_id": "JM-KOL-01",
        "mill_name": "[Demo] Kolkata Jute Unit A – Cossipore Zone",
        "city": "Kolkata",
        "collection_point_name": "CP-01 Carding Line Bin",
        "department": "Fibre Preparation",
        "production_stage": "Carding & Drawing",
        "default_waste_category": "Short Jute Fibres",
        "default_storage_destination": "Fibre Recovery Bay (Recycling)",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-KOL-02",
        "mill_name": "[Demo] Kolkata Jute Unit B – Garden Reach Zone",
        "city": "Kolkata",
        "collection_point_name": "CP-02 Spinning Frame Aisle",
        "department": "Spinning",
        "production_stage": "Spinning & Twisting",
        "default_waste_category": "Broken Yarn",
        "default_storage_destination": "Re-Spinning / Reprocessing Bin",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-KOL-03",
        "mill_name": "[Demo] Kolkata Jute Unit C – Budge Budge Zone",
        "city": "Kolkata",
        "collection_point_name": "CP-03 Loom Floor Hopper",
        "department": "Weaving",
        "production_stage": "Loom Weaving",
        "default_waste_category": "Jute Caddies",
        "default_storage_destination": "Caddies Briquetting / Boiler Fuel Shed",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-KOL-04",
        "mill_name": "[Demo] Kolkata Jute Unit D – Chitpur Zone",
        "city": "Kolkata",
        "collection_point_name": "CP-04 Cutting & Finishing Table",
        "department": "Cutting",
        "production_stage": "Calendering, Cutting & Baling",
        "default_waste_category": "Fabric Cuttings",
        "default_storage_destination": "Authorized Recycled Felt & Paper Vendor Bay",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-01",
        "mill_name": "[Demo] Howrah Jute Unit A – Shibpur Zone",
        "city": "Howrah",
        "collection_point_name": "CP-05 Batching & Softening Point",
        "department": "Fibre Preparation",
        "production_stage": "Raw Jute Batching & Softening",
        "default_waste_category": "Short Jute Fibres",
        "default_storage_destination": "Fibre Recovery Bay (Recycling)",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-02",
        "mill_name": "[Demo] Howrah Jute Unit B – Bally Zone",
        "city": "Howrah",
        "collection_point_name": "CP-06 Winding & Beaming Frame",
        "department": "Spinning",
        "production_stage": "Warp Winding & Beaming",
        "default_waste_category": "Broken Yarn",
        "default_storage_destination": "Re-Spinning / Reprocessing Bin",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-03",
        "mill_name": "[Demo] Howrah Jute Unit C – Salkia Zone",
        "city": "Howrah",
        "collection_point_name": "CP-07 Sack Cutting & Rejection Point",
        "department": "Cutting",
        "production_stage": "Calendering, Cutting & Baling",
        "default_waste_category": "Rejected Products",
        "default_storage_destination": "Quality Hold & Rejection Cage",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-04",
        "mill_name": "[Demo] Howrah Jute Unit D – Uluberia Zone",
        "city": "Howrah",
        "collection_point_name": "CP-08 Broadloom Dust & Caddies Pit",
        "department": "Weaving",
        "production_stage": "Loom Weaving",
        "default_waste_category": "Jute Caddies",
        "default_storage_destination": "Caddies Briquetting / Boiler Fuel Shed",
        "is_demo": 1,
    },
]


def get_db_path() -> Path:
    """Resolve SQLite path from ECOFORGE_DB_PATH/st.secrets or writable local data/wastetrack.db."""
    configured = _read_config_value("ECOFORGE_DB_PATH")
    if configured:
        return Path(configured)
    try:
        DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        return DEFAULT_DB_PATH
    except OSError:
        fallback_dir = Path(tempfile.gettempdir()) / "ecoforge_wastetrack"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        return fallback_dir / "wastetrack.db"


def get_display_db_path() -> str:
    """Return a clean, machine-independent database path label for UI display."""
    path = get_db_path()
    try:
        return path.resolve().relative_to(BASE_DIR.resolve()).as_posix()
    except ValueError:
        return path.name


def get_uploads_dir() -> Path:
    """Resolve writable directory for uploaded waste photo evidence."""
    configured = _read_config_value("ECOFORGE_UPLOADS_DIR")
    if configured:
        path = Path(configured)
        path.mkdir(parents=True, exist_ok=True)
        return path
    try:
        DEFAULT_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        return DEFAULT_UPLOADS_DIR
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "ecoforge_wastetrack" / "uploads"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_high_batch_alert_kg() -> float:
    """Return supervisor alert threshold (kg) for unusually high waste entries."""
    raw = _read_config_value("ECOFORGE_HIGH_ALERT_KG")
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_HIGH_BATCH_ALERT_KG

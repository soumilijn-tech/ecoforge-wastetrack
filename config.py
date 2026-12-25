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
    "Usability Feedback",
]

USABILITY_TASKS = [
    {"key": "qr_scanner", "label": "QR Code Scanner"},
    {"key": "waste_weighing", "label": "Waste Weighing"},
    {"key": "waste_recording", "label": "Waste Recording"},
    {"key": "waste_records", "label": "Waste Records Search and Filtering"},
    {"key": "supervisor_dashboard", "label": "Supervisor Dashboard and Report Export"},
]

TASK_COMPLETION_OPTIONS = ["Completed", "Completed With Hint", "Not Completed"]
TASK_DIFFICULTY_OPTIONS = ["Very Easy", "Easy", "Neutral", "Difficult", "Very Difficult"]

FINDING_SEVERITIES = ["Critical", "Major", "Minor"]
V2_PRIORITIES = ["P1 - High", "P2 - Medium", "P3 - Low"]
V2_STATUSES = ["Planned", "In Progress", "Verified"]
USABILITY_FINDING_SECTIONS = [
    "1. QR Code Scanner",
    "2. Waste Weighing",
    "3. Waste Recording",
    "4. Waste Records",
    "5. Supervisor Dashboard",
    "6. Usability Feedback",
    "General / Mobile Layout",
]

SUS_STATEMENTS = [
    "I think that I would like to use this system frequently.",
    "I found the system unnecessarily complex.",
    "I thought the system was easy to use.",
    "I think that I would need the support of a technical person to be able to use this system.",
    "I found the various functions in this system were well integrated.",
    "I thought there was too much inconsistency in this system.",
    "I would imagine that most people would learn to use this system very quickly.",
    "I found the system very awkward to use.",
    "I felt very confident using the system.",
    "I needed to learn a lot of things before I could get going with this system.",
]

WASTE_CATEGORIES = [
    "Jute Caddies",
    "Short Jute Fibres",
    "Broken Yarn",
    "Gunny Cuttings",
    "Dust and Fine Waste",
    "Reusable Jute Waste",
]

CATEGORY_ALIASES = {
    "Short Fibres": "Short Jute Fibres",
    "Fabric Cuttings": "Gunny Cuttings",
    "Rejected Products": "Dust and Fine Waste",
}

WASTE_CATEGORY_META = {
    "Jute Caddies": {
        "zone_name": "Yellow",
        "zone_icon": "🟡",
        "color": "#B45309",
        "bg": "#FEF3C7",
        "border": "#F59E0B",
        "recovery_stream": "Recyclable",
        "handling_hint": "Coarse loom-floor fluff & droppings routed to briquetting, boiler fuel, or felt pulp.",
    },
    "Short Jute Fibres": {
        "zone_name": "Green",
        "zone_icon": "🟢",
        "color": "#15803D",
        "bg": "#DCFCE7",
        "border": "#4ADE80",
        "recovery_stream": "Recyclable",
        "handling_hint": "Short fibres shed during batching/carding; collected for fibre recovery & re-carding.",
    },
    "Broken Yarn": {
        "zone_name": "Blue",
        "zone_icon": "🔵",
        "color": "#0369A1",
        "bg": "#E0F2FE",
        "border": "#38BDF8",
        "recovery_stream": "Reusable",
        "handling_hint": "Torn warp/weft yarn from spinning & winding frames routed for direct re-spinning.",
    },
    "Gunny Cuttings": {
        "zone_name": "Blue",
        "zone_icon": "🔵",
        "color": "#1D4ED8",
        "bg": "#DBEAFE",
        "border": "#60A5FA",
        "recovery_stream": "Reusable",
        "handling_hint": "Clean hessian & gunny fabric trimmings reused for bag patching, straps, or pulp.",
    },
    "Dust and Fine Waste": {
        "zone_name": "Red",
        "zone_icon": "🔴",
        "color": "#B91C1C",
        "bg": "#FEE2E2",
        "border": "#F87171",
        "recovery_stream": "Non-Reusable",
        "handling_hint": "Fine particulate dust & contaminated mill sweepings isolated in sealed red containment bins.",
    },
    "Reusable Jute Waste": {
        "zone_name": "Green",
        "zone_icon": "🟢",
        "color": "#166534",
        "bg": "#ECFDF5",
        "border": "#34D399",
        "recovery_stream": "Reusable",
        "handling_hint": "Clean, uncontaminated jute strands & usable bale offcuts for direct factory reuse.",
    },
}

SEGREGATION_ZONES = [
    {
        "zone": "Green",
        "icon": "🟢",
        "color": "#15803D",
        "bg": "#DCFCE7",
        "border": "#4ADE80",
        "categories": "Short Jute Fibres, Reusable Jute Waste",
        "description": "Clean recoverable fibres & reusable jute strands for direct factory reuse or re-carding.",
    },
    {
        "zone": "Blue",
        "icon": "🔵",
        "color": "#0369A1",
        "bg": "#E0F2FE",
        "border": "#38BDF8",
        "categories": "Broken Yarn, Gunny Cuttings",
        "description": "Clean yarn and woven gunny trimmings routed to re-spinning, patching, or secondary bags.",
    },
    {
        "zone": "Yellow",
        "icon": "🟡",
        "color": "#B45309",
        "bg": "#FEF3C7",
        "border": "#F59E0B",
        "categories": "Jute Caddies",
        "description": "Coarse entangled loom waste directed to secondary processing, felt, or biomass briquetting.",
    },
    {
        "zone": "Red",
        "icon": "🔴",
        "color": "#B91C1C",
        "bg": "#FEE2E2",
        "border": "#F87171",
        "categories": "Dust and Fine Waste",
        "description": "Fine particulate dust & non-reusable sweepings isolated in sealed red bins for safe disposal.",
    },
]

RECOVERY_STREAMS = ["Reusable", "Recyclable", "Non-Reusable"]
RECOVERY_STREAM_COLORS = {
    "Reusable": "#0284C7",
    "Recyclable": "#15803D",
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
    "Fibre Recovery Bay (Green Zone)",
    "Clean Jute Reuse Rack (Green Zone)",
    "Re-Spinning & Gunny Patching Bin (Blue Zone)",
    "Caddies Briquetting / Boiler Fuel Shed (Yellow Zone)",
    "Sealed Red-Bin Dust & Containment Bay (Red Zone)",
]

DESTINATION_ALIASES = {
    "Fibre Recovery Bay (Recycling)": "Fibre Recovery Bay (Green Zone)",
    "Re-Spinning / Reprocessing Bin": "Re-Spinning & Gunny Patching Bin (Blue Zone)",
    "Authorized Recycled Felt & Paper Vendor Bay": "Re-Spinning & Gunny Patching Bin (Blue Zone)",
    "Caddies Briquetting / Boiler Fuel Shed": "Caddies Briquetting / Boiler Fuel Shed (Yellow Zone)",
    "Quality Hold & Rejection Cage": "Sealed Red-Bin Dust & Containment Bay (Red Zone)",
}

MAX_SINGLE_WEIGHT_KG = 2500.0
HIGH_WEIGHT_WARNING_KG = 500.0
DEFAULT_HIGH_BATCH_ALERT_KG = 60.0
WEIGHT_UNITS = ["kg", "g"]


def convert_weight_to_kg(value: float, unit: str = "kg") -> float:
    """Convert a scale reading in 'kg' or 'g' into kilograms (kg)."""
    cleaned_unit = (unit or "kg").strip().lower()
    raw = float(value)
    if cleaned_unit == "g":
        return round(raw / 1000.0, 3)
    return round(raw, 3)


def normalize_waste_category(category: str) -> str:
    """Normalize legacy category names to current segregation labels."""
    cleaned = (category or "").strip()
    return CATEGORY_ALIASES.get(cleaned, cleaned)


def normalize_department(department: str) -> str:
    """Normalize legacy department labels to the four standard mill departments."""
    cleaned = (department or "").strip()
    return DEPARTMENT_ALIASES.get(cleaned, cleaned)


def normalize_storage_destination(destination: str) -> str:
    """Normalize legacy storage destination labels to current zone-labelled bays."""
    cleaned = (destination or "").strip()
    return DESTINATION_ALIASES.get(cleaned, cleaned)


def get_category_meta(category: str) -> dict[str, str]:
    """Return colour, zone, and recovery stream metadata for a waste category."""
    normalized = normalize_waste_category(category)
    return WASTE_CATEGORY_META.get(
        normalized,
        {
            "zone_name": "Red",
            "zone_icon": "🔴",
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
        f'font-size:0.78rem; font-weight:700;">{meta["zone_icon"]} {normalized} '
        f'({meta["zone_name"]} &bull; {meta["recovery_stream"]})</span>'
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
        "default_storage_destination": "Fibre Recovery Bay (Green Zone)",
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
        "default_storage_destination": "Re-Spinning & Gunny Patching Bin (Blue Zone)",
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
        "default_storage_destination": "Caddies Briquetting / Boiler Fuel Shed (Yellow Zone)",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-KOL-04",
        "mill_name": "[Demo] Kolkata Jute Unit D – Chitpur Zone",
        "city": "Kolkata",
        "collection_point_name": "CP-04 Cutting & Finishing Table",
        "department": "Cutting",
        "production_stage": "Calendering, Cutting & Baling",
        "default_waste_category": "Gunny Cuttings",
        "default_storage_destination": "Re-Spinning & Gunny Patching Bin (Blue Zone)",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-01",
        "mill_name": "[Demo] Howrah Jute Unit A – Shibpur Zone",
        "city": "Howrah",
        "collection_point_name": "CP-05 Batching & Softening Point",
        "department": "Fibre Preparation",
        "production_stage": "Raw Jute Batching & Softening",
        "default_waste_category": "Reusable Jute Waste",
        "default_storage_destination": "Clean Jute Reuse Rack (Green Zone)",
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
        "default_storage_destination": "Re-Spinning & Gunny Patching Bin (Blue Zone)",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-03",
        "mill_name": "[Demo] Howrah Jute Unit C – Salkia Zone",
        "city": "Howrah",
        "collection_point_name": "CP-07 Sack Cutting & Dust Bay",
        "department": "Cutting",
        "production_stage": "Calendering, Cutting & Baling",
        "default_waste_category": "Dust and Fine Waste",
        "default_storage_destination": "Sealed Red-Bin Dust & Containment Bay (Red Zone)",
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
        "default_storage_destination": "Caddies Briquetting / Boiler Fuel Shed (Yellow Zone)",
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

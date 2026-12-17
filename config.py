"""Configuration, constants, and demonstration collection points for ECOFORGE – WasteTrack."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
SAMPLE_QR_DIR = ASSETS_DIR / "sample_qrs"
DEFAULT_DB_PATH = BASE_DIR / "data" / "wastetrack.db"

APP_NAME = "ECOFORGE – WasteTrack"
APP_TAGLINE = "QR Code-Based Industrial Waste Tracking System"
CONCEPT_SCOPE = "Assignment 4 Concept: Jute Mills in Kolkata & Howrah, West Bengal"

WORKFLOW_SECTIONS = [
    "QR Code Scanner",
    "Waste Weighing",
    "Waste Recording",
    "Waste Records",
    "Supervisor Dashboard",
]

WASTE_CATEGORIES = [
    "Short Fibres",
    "Jute Caddies",
    "Broken Yarn",
    "Fabric Cuttings",
    "Rejected Products",
]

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
        "department": "Preparing & Carding",
        "production_stage": "Carding & Drawing",
        "default_waste_category": "Short Fibres",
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
        "collection_point_name": "CP-04 Finishing Table Station",
        "department": "Finishing & Inspection",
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
        "department": "Batching & Selection",
        "production_stage": "Raw Jute Batching & Softening",
        "default_waste_category": "Short Fibres",
        "default_storage_destination": "Fibre Recovery Bay (Recycling)",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-02",
        "mill_name": "[Demo] Howrah Jute Unit B – Bally Zone",
        "city": "Howrah",
        "collection_point_name": "CP-06 Beaming & Winding Bay",
        "department": "Beaming & Winding",
        "production_stage": "Warp Winding & Beaming",
        "default_waste_category": "Broken Yarn",
        "default_storage_destination": "Re-Spinning / Reprocessing Bin",
        "is_demo": 1,
    },
    {
        "qr_id": "JM-HWH-03",
        "mill_name": "[Demo] Howrah Jute Unit C – Salkia Zone",
        "city": "Howrah",
        "collection_point_name": "CP-07 Sack Stitching Rejection Point",
        "department": "Finishing & Inspection",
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

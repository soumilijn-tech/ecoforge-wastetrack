"""Section 2: Waste Weighing (Actual Scale Measurement & Category Selection)."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import streamlit as st

from config import (
    HIGH_WEIGHT_WARNING_KG,
    MAX_SINGLE_WEIGHT_KG,
    SEGREGATION_ZONES,
    WASTE_CATEGORIES,
    WEIGHT_UNITS,
    convert_weight_to_kg,
    get_category_meta,
    normalize_waste_category,
    render_category_badge_html,
)
from db import list_collection_points


def render_waste_weighing(navigate_to: Callable[[str], None]) -> None:
    """Render Section 2: Waste Weighing."""
    st.subheader("2. Waste Weighing")
    st.caption(
        "Enter the actual measured waste weight read from the mill weighing scale in kilograms (kg). "
        "QR codes never measure weight automatically."
    )

    scanned = st.session_state.get("scanned_point")
    points = list_collection_points()

    if not scanned:
        st.warning(
            "No collection point has been scanned in Step 1 yet. "
            "Go back to QR Code Scanner or select a registered point below to continue."
        )
        col_back, col_pick = st.columns([1, 2])
        with col_back:
            if st.button("← Back to QR Code Scanner", use_container_width=True):
                navigate_to("QR Code Scanner")
        with col_pick:
            point_map = {
                f"{p['qr_id']} — {p['city']} ({p['collection_point_name']})": p
                for p in points
            }
            chosen = st.selectbox(
                "Quick Select Collection Point",
                options=list(point_map.keys()),
                key="weighing_fallback_point",
            )
            if st.button("Use Selected Collection Point"):
                st.session_state["scanned_point"] = point_map[chosen]
                st.session_state["scan_method"] = "Step 2 Quick Selection"
                st.rerun()
        return

    st.markdown(
        f"""
        <div class="ecoforge-card">
            <div class="ecoforge-badge">Active Point &bull; {scanned['qr_id']} ({scanned['city']})</div>
            <p style="margin:0.4rem 0 0.1rem 0;">
                <strong>{scanned['mill_name']}</strong> &mdash; {scanned['collection_point_name']}
            </p>
            <p style="margin:0; font-size:0.9rem; color:#374151;">
                Department: <strong>{scanned['department']}</strong> |
                Production Stage: <strong>{scanned['production_stage']}</strong>
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    previous_weight_data = st.session_state.get("weighed_payload") or {}
    default_category = normalize_waste_category(
        previous_weight_data.get(
            "waste_category", scanned.get("default_waste_category", WASTE_CATEGORIES[0])
        )
    )
    if default_category not in WASTE_CATEGORIES:
        default_category = WASTE_CATEGORIES[0]

    default_weight = float(previous_weight_data.get("measured_weight_kg") or 0.0)

    badges_html = " ".join(render_category_badge_html(cat) for cat in WASTE_CATEGORIES)
    zone_cards_html = "".join(
        f'<div style="background:{z["bg"]}; border:1px solid {z["border"]}; border-left:4px solid {z["color"]}; '
        f'border-radius:8px; padding:0.45rem 0.65rem; font-size:0.8rem;">'
        f'<strong style="color:{z["color"]};">{z["icon"]} {z["zone"]} Zone</strong> '
        f'({z["categories"]}): <span style="color:#1F2933;">{z["description"]}</span></div>'
        for z in SEGREGATION_ZONES
    )
    st.markdown(
        f"""
        <div style="margin:0.65rem 0 0.45rem 0;">
            <div style="font-size:0.84rem; font-weight:700; color:#1F2933; margin-bottom:0.3rem;">
                4-Colour Waste Segregation Guide (Green / Blue / Yellow / Red):
            </div>
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:0.45rem; margin-bottom:0.5rem;">
                {zone_cards_html}
            </div>
            <div style="display:flex; flex-wrap:wrap; gap:0.35rem;">{badges_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.write("")
    default_unit = str(previous_weight_data.get("entered_unit") or "kg")
    unit_idx = WEIGHT_UNITS.index(default_unit) if default_unit in WEIGHT_UNITS else 0
    weight_unit = st.radio(
        "Weighing Scale Unit",
        options=WEIGHT_UNITS,
        index=unit_idx,
        horizontal=True,
        key="weighing_unit_select",
        help="Read weight directly in kilograms (kg) or smaller gram-scale samples (g), stored consistently in kg.",
    )
    unit_max = float(MAX_SINGLE_WEIGHT_KG * 1000.0) if weight_unit == "g" else float(MAX_SINGLE_WEIGHT_KG)
    unit_step = 50.0 if weight_unit == "g" else 0.5
    unit_fmt = "%.0f" if weight_unit == "g" else "%.2f"
    unit_default_val = (
        round(default_weight * 1000.0, 0) if weight_unit == "g" else default_weight
    )

    with st.form("waste_weighing_form"):
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            waste_category = st.selectbox(
                "Waste Category",
                options=WASTE_CATEGORIES,
                index=WASTE_CATEGORIES.index(default_category),
                help="Select one of the colour-coded jute mill waste streams.",
            )
            cat_meta = get_category_meta(waste_category)
            st.caption(
                f"Segregation Stream: **{cat_meta['recovery_stream']}** — {cat_meta['handling_hint']}"
            )
        with c2:
            measured_weight = st.number_input(
                f"Actual Measured Weight from Scale ({weight_unit})",
                min_value=0.0,
                max_value=unit_max,
                value=float(unit_default_val),
                step=unit_step,
                format=unit_fmt,
                help=f"Must be greater than 0 {weight_unit} (up to {MAX_SINGLE_WEIGHT_KG:.0f} kg) and verified on a physical weighing scale.",
            )
            if weight_unit == "g":
                st.caption(f"Stored SQLite equivalent: **{convert_weight_to_kg(measured_weight, 'g'):.3f} kg**")

        scale_verified = st.checkbox(
            "I confirm this weight was read directly from a physical weighing scale (not estimated from the QR code).",
            value=bool(previous_weight_data.get("scale_verified", False)),
        )

        submitted = st.form_submit_button(
            "Confirm Weight & Proceed to Step 3: Waste Recording →",
            type="primary",
            use_container_width=True,
        )

    if submitted:
        weight_kg = convert_weight_to_kg(measured_weight, weight_unit)
        if measured_weight <= 0 or weight_kg <= 0:
            st.error("Measured weight must be greater than 0.00 kg (minimum 1 g).")
            return
        if not scale_verified:
            st.error("Please confirm that the weight was read directly from a physical weighing scale.")
            return

        if weight_kg > HIGH_WEIGHT_WARNING_KG:
            st.warning(
                f"High single-entry weight ({weight_kg:.2f} kg) recorded. "
                "Please double-check tare weight in Step 3 before saving."
            )

        st.session_state["weighed_payload"] = {
            "qr_id": scanned["qr_id"],
            "waste_category": waste_category,
            "measured_weight_kg": weight_kg,
            "entered_weight": round(float(measured_weight), 3),
            "entered_unit": weight_unit,
            "scale_verified": True,
            "verified_at": datetime.now().isoformat(timespec="seconds"),
        }
        # Fresh draft transaction ID for idempotent submission & offline sync deduplication.
        st.session_state.pop("draft_tx_id", None)
        navigate_to("Waste Recording")

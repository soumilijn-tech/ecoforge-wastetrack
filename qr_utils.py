"""OpenCV QRCodeDetector utilities and sample QR generator for ECOFORGE – WasteTrack."""

from __future__ import annotations

import json
import re
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import qrcode
from PIL import Image, ImageDraw

from config import SAMPLE_QR_DIR
from db import get_collection_point


def build_qr_payload(point: dict[str, Any]) -> str:
    """Serialize collection point metadata into a compact, camera-friendly QR payload."""
    payload = {
        "system": "ECOFORGE-WASTETRACK",
        "qr_id": point["qr_id"],
        "city": point["city"],
        "collection_point": point["collection_point_name"],
        "department": point["department"],
        "production_stage": point["production_stage"],
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


def generate_qr_png_bytes(point: dict[str, Any]) -> bytes:
    """Render a high-contrast QR code PNG with an external label strip for testing or printing."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(build_qr_payload(point))
    qr.make(fit=True)

    qr_img = qr.make_image(fill_color="#000000", back_color="#FFFFFF").convert("RGB")
    width, height = qr_img.size

    gap = 12
    footer_height = 54
    canvas = Image.new("RGB", (width, height + gap + footer_height), "#FFFFFF")
    canvas.paste(qr_img, (0, 0))

    draw = ImageDraw.Draw(canvas)
    footer_top = height + gap
    draw.rectangle([(0, footer_top), (width, height + gap + footer_height)], fill="#1B5E20")
    line_1 = f"{point['qr_id']} | {point['city']} [DEMO]"
    line_2 = f"{point['department']} - {point['collection_point_name']}"
    draw.text((12, footer_top + 8), line_1[:46], fill="#FFFFFF")
    draw.text((12, footer_top + 28), line_2[:46], fill="#E8F5E9")

    buf = BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def ensure_sample_qr_files(
    points: list[dict[str, Any]], output_dir: Path = SAMPLE_QR_DIR, force_refresh: bool = False
) -> list[Path]:
    """Ensure downloadable/uploadable sample QR PNG files exist for all points."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    for point in points:
        target = output_dir / f"{point['qr_id']}.png"
        if force_refresh or not target.exists():
            target.write_bytes(generate_qr_png_bytes(point))
        generated.append(target)
    return generated


def build_sample_qrs_zip_bytes(points: list[dict[str, Any]]) -> bytes:
    """Bundle downloadable sample QR code PNGs for all points into a ZIP archive."""
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for point in points:
            zf.writestr(f"{point['qr_id']}.png", generate_qr_png_bytes(point))
    return buf.getvalue()


def decode_qr_from_bytes(image_bytes: bytes) -> tuple[str | None, str | None]:
    """Decode a QR code from raw image bytes using OpenCV QRCodeDetector."""
    if not image_bytes:
        return None, "Empty image payload received."

    np_arr = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if image is None:
        return None, "Unable to decode the uploaded or captured image file."

    detector = cv2.QRCodeDetector()

    # Try original, grayscale, Otsu binary, and resized variants to tolerate camera shots.
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    candidates = [image, gray, otsu]
    h, w = gray.shape[:2]
    if max(h, w) < 900:
        candidates.append(
            cv2.resize(gray, None, fx=1.75, fy=1.75, interpolation=cv2.INTER_CUBIC)
        )
    if h > w:
        candidates.append(gray[:w, :])

    for candidate in candidates:
        data, _bbox, _ = detector.detectAndDecode(candidate)
        if data and data.strip():
            return data.strip(), None

        ok, multi_data, _bbox_m, _ = detector.detectAndDecodeMulti(candidate)
        if ok and multi_data:
            for item in multi_data:
                if item and item.strip():
                    return item.strip(), None

    return None, "No readable QR code was detected. Try a clearer image or use manual QR ID entry."


def extract_qr_id(raw_text: str) -> str | None:
    """Extract a QR ID from structured JSON, key-value text, or a plain QR ID string."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None

    if cleaned.startswith("{"):
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and parsed.get("qr_id"):
                return str(parsed["qr_id"]).strip().upper()
        except json.JSONDecodeError:
            pass

    match = re.search(r"(JM-(?:KOL|HWH)-\d{2})", cleaned.upper())
    if match:
        return match.group(1)

    return cleaned.upper()


def resolve_collection_point_from_qr(
    raw_text: str, db_path: Path | str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """Identify a registered jute mill collection point from decoded QR text or manual QR ID."""
    qr_id = extract_qr_id(raw_text)
    if not qr_id:
        return None, "Empty QR input."

    point = get_collection_point(qr_id, db_path=db_path)
    if not point:
        return None, f"QR ID '{qr_id}' is not registered in the Kolkata/Howrah collection point registry."

    return point, f"Verified collection point {point['qr_id']} ({point['city']})."

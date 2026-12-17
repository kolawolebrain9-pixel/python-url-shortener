"""Standards-compliant QR code generation backed by segno."""

from __future__ import annotations

import io
import re

import segno

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _normalize_color(value: str | None, default: str) -> str:
    if value and HEX_COLOR_RE.fullmatch(value.strip()):
        return value.strip()
    return default


def render_qr_svg(
    data: str,
    *,
    dark: str = "#09090B",
    light: str = "#FFFFFF",
    scale: int = 8,
    border: int = 2,
) -> bytes:
    """Render an ISO/IEC 18004 QR code SVG using segno."""
    qr = segno.make(data, error="M")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="svg",
        scale=max(2, min(scale, 16)),
        border=max(1, min(border, 6)),
        dark=_normalize_color(dark, "#09090B"),
        light=_normalize_color(light, "#FFFFFF"),
        xmldecl=False,
    )
    return buf.getvalue()


def render_qr_png(
    data: str,
    *,
    dark: str = "#09090B",
    light: str = "#FFFFFF",
    scale: int = 10,
    border: int = 2,
) -> bytes:
    """Render an ISO/IEC 18004 QR code PNG using segno."""
    qr = segno.make(data, error="M")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="png",
        scale=max(2, min(scale, 20)),
        border=max(1, min(border, 6)),
        dark=_normalize_color(dark, "#09090B"),
        light=_normalize_color(light, "#FFFFFF"),
    )
    return buf.getvalue()

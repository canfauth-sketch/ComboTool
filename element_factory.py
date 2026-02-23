"""Backend element generators: text, mana symbols, arrows. All return PIL RGBA images."""

from __future__ import annotations

import io
import math
import re
from typing import Tuple

import requests
import streamlit as st
from PIL import Image, ImageDraw, ImageFont


# ---------------------------------------------------------------------------
# Text (transparenter Hintergrund, wählbare Schrift)
# ---------------------------------------------------------------------------

# Schriftauswahl: (Anzeigename, Pfad); erste verfügbare wird als Standard genutzt
FONT_CHOICES = [
    ("DejaVu Sans", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("DejaVu Serif", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
    ("Liberation Sans", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("Liberation Serif", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
    ("Arial", "C:\\Windows\\Fonts\\arialbd.ttf"),
    ("Helvetica", "/System/Library/Fonts/Helvetica.ttc"),
    ("Ubuntu", "/usr/share/fonts/truetype/ubuntu/Ubuntu-Bold.ttf"),
    ("FreeSans", "/usr/share/fonts/truetype/freefont/FreeSansBold.otf"),
]


def get_available_fonts() -> list[tuple[str, str]]:
    """Liste (Anzeigename, font_key) für alle verfügbaren Schriften."""
    result = []
    for name, path in FONT_CHOICES:
        try:
            ImageFont.truetype(path, 12)
            result.append((name, path))
        except (OSError, IOError):
            continue
    return result if result else [("Standard", "")]


def _get_font(
    font_size: int,
    font_path: str | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a font for text rendering; font_path from FONT_CHOICES or first available."""
    if font_path:
        try:
            return ImageFont.truetype(font_path, font_size)
        except (OSError, IOError):
            pass
    for _name, path in FONT_CHOICES:
        try:
            return ImageFont.truetype(path, font_size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def create_text_image(
    text: str,
    font_size: int = 48,
    color: Tuple[int, int, int] = (255, 255, 255),
    font_path: str | None = None,
) -> Image.Image:
    """Draw text on a fully transparent RGBA image (no background); ausreichend Padding, damit nichts angeschnitten wird."""
    if not text.strip():
        text = " "
    font = _get_font(font_size, font_path)
    tmp = Image.new("RGBA", (1, 1))
    draw = ImageDraw.Draw(tmp)
    bbox = draw.textbbox((0, 0), text, font=font)
    # Extra Padding oben/unten und links/rechts, damit Ascender/Descender nicht abgeschnitten werden
    pad_x = 8
    pad_y = 8
    tw = max(1, bbox[2] - bbox[0] + 2 * pad_x)
    th = max(1, bbox[3] - bbox[1] + 2 * pad_y)
    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.text((pad_x - bbox[0], pad_y - bbox[1]), text, font=font, fill=(*color, 255))
    return img


# ---------------------------------------------------------------------------
# Mana symbols (Scryfall Symbology API)
# ---------------------------------------------------------------------------

SYMBOLOGY_URL = "https://api.scryfall.com/symbology"


@st.cache_data(ttl=86400)
def _fetch_symbology() -> list:
    """Fetch all card symbols from Scryfall; cached 24h."""
    try:
        r = requests.get(SYMBOLOGY_URL, timeout=10)
        r.raise_for_status()
        data = r.json()
        return data.get("data", [])
    except Exception:
        return []


def _parse_mana_string(symbol_str: str) -> list[str]:
    """Parse e.g. '{U}{B}' or 'UB' into list of symbol strings ['{U}', '{B}']."""
    symbol_str = symbol_str.strip()
    if not symbol_str:
        return []
    # Match {...} tokens
    tokens = re.findall(r"\{[^}]+\}", symbol_str)
    if tokens:
        return tokens
    # Single chars as mana: WUBRG, C, 0-20, etc.
    if len(symbol_str) <= 3 and symbol_str.isalnum():
        return [f"{{{symbol_str}}}"] if symbol_str else []
    return [symbol_str] if symbol_str else []


def cairosvg_available() -> bool:
    """Return True if cairosvg can be imported and used for SVG→PNG."""
    try:
        import cairosvg  # noqa: F401
        return True
    except Exception:
        return False


def _svg_to_pil_rgba(svg_bytes: bytes) -> Image.Image | None:
    """Convert SVG bytes to PIL RGBA. Uses cairosvg if available."""
    try:
        import cairosvg
        png_bytes = cairosvg.svg2png(bytestring=svg_bytes)
        return Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    except Exception:
        return None


def _placeholder_mana_image(size: int = 64) -> Image.Image:
    """Return a simple placeholder image when Mana-Symbole cannot be rendered."""
    img = Image.new("RGBA", (size, size), (60, 60, 80, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", max(12, size // 4)
        )
    except (OSError, IOError):
        font = ImageFont.load_default()
    text = "?"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (size - tw) // 2
    y = (size - th) // 2
    draw.text((x, y), text, font=font, fill=(200, 200, 200, 255))
    return img


@st.cache_data(ttl=86400)
def _fetch_symbol_image(svg_uri: str) -> bytes | None:
    """Download SVG from Scryfall; cached per URI."""
    try:
        r = requests.get(svg_uri, timeout=10)
        r.raise_for_status()
        return r.content
    except Exception:
        return None


def fetch_mana_symbol(
    symbol_str: str, size: int = 64
) -> tuple[Image.Image | None, bool]:
    """
    Parse symbol_str (e.g. '{U}{B}'), fetch symbol images from Scryfall, composite side-by-side.
    Returns (PIL RGBA image or None, is_placeholder).
    If cairosvg is not available and symbols cannot be rendered, returns (placeholder_image, True).
    On API/parse failure returns (None, False).
    """
    if not cairosvg_available():
        return (_placeholder_mana_image(size), True)
    symbols = _fetch_symbology()
    if not symbols:
        return (None, False)
    symbol_map = {s["symbol"]: s.get("svg_uri") for s in symbols if s.get("svg_uri")}
    tokens = _parse_mana_string(symbol_str)
    if not tokens:
        return (None, False)
    images: list[Image.Image] = []
    for tok in tokens:
        uri = symbol_map.get(tok)
        if not uri:
            continue
        svg_bytes = _fetch_symbol_image(uri)
        if not svg_bytes:
            continue
        pil_img = _svg_to_pil_rgba(svg_bytes)
        if pil_img is not None:
            pil_img = pil_img.resize((size, size), Image.LANCZOS)
            images.append(pil_img)
    if not images:
        return (None, False)
    if len(images) == 1:
        return (images[0], False)
    # Block: Symbole ohne Rotation, überlappend; linkes vorne, symmetrischer Block
    n = len(images)
    overlap = max(10, int(size * 0.55))  # gleicher Überlapp für alle
    step = size - overlap
    total_w = (n - 1) * step + size
    total_h = size
    out = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    center_y = total_h // 2
    # Von hinten nach vorne (rechts zuerst), damit linkes Symbol obendrauf liegt
    for i in range(n - 1, -1, -1):
        im = images[i]
        x = i * step
        y = center_y - im.height // 2
        out.paste(im, (int(x), int(y)), im)
    return (out, False)


# ---------------------------------------------------------------------------
# Arrows: gerade + gebogen pro Richtung, klare Form mit Rand (Referenz: 3D-rot)
# ---------------------------------------------------------------------------

ARROW_SIZE = 140
_ARROW_SHAFT_W = 8
_ARROW_HEAD_LEN = 32
_ARROW_HEAD_W = 24
_OUTLINE_W = 3
_OUTLINE_COLOR = (0, 0, 0, 200)
_CURVE_POINTS = 60
# Kurvenstaerke: Abstand des Kontrollpunkts von der Sehne (kleiner = weicher Bogen, kein Knick)
_CURVE_OFFSET = 14


def _arrow_line(draw: ImageDraw.Draw, pts: list, fill: tuple, outline: tuple, width: int) -> None:
    """Linie mit dunklem Rand."""
    draw.line(pts, fill=outline, width=width + _OUTLINE_W * 2)
    draw.line(pts, fill=fill, width=width)


def _bezier_quad(t: float, p0: tuple, p1: tuple, p2: tuple) -> tuple:
    """Quadratic Bezier: B(t) = (1-t)^2 P0 + 2(1-t)t P1 + t^2 P2."""
    x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
    y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
    return (x, y)


def _bezier_quad_tangent(t: float, p0: tuple, p1: tuple, p2: tuple) -> tuple:
    """Tangent at t: B'(t)."""
    dx = 2 * (1 - t) * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0])
    dy = 2 * (1 - t) * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1])
    return (dx, dy)


def _thick_curve_polygon(p0: tuple, p1_ctrl: tuple, p2: tuple, half_w: float, n: int = _CURVE_POINTS) -> list:
    """Polygon-Umriss einer dicken Kurve (quadrat. Bezier); half_w = halbe Strichstaerke."""
    top_pts = []
    bot_pts = []
    for i in range(n + 1):
        t = i / n
        pt = _bezier_quad(t, p0, p1_ctrl, p2)
        tx, ty = _bezier_quad_tangent(t, p0, p1_ctrl, p2)
        length = math.hypot(tx, ty) or 1
        nx = -ty / length * half_w
        ny = tx / length * half_w
        top_pts.append((pt[0] + nx, pt[1] + ny))
        bot_pts.append((pt[0] - nx, pt[1] - ny))
    return top_pts + list(reversed(bot_pts))


def _draw_curved_shaft(
    draw: ImageDraw.Draw,
    p0: tuple,
    p1_ctrl: tuple,
    p2: tuple,
    fill: tuple,
    outline: tuple,
) -> None:
    """Zeichnet einen gebogenen Schaft mit Rand (Bezier-Kurve)."""
    poly = _thick_curve_polygon(p0, p1_ctrl, p2, _ARROW_SHAFT_W / 2 + _OUTLINE_W)
    draw.polygon(poly, fill=outline, outline=outline)
    poly_inner = _thick_curve_polygon(p0, p1_ctrl, p2, _ARROW_SHAFT_W / 2)
    draw.polygon(poly_inner, fill=fill, outline=fill)


def _draw_arrowhead(
    draw: ImageDraw.Draw,
    tip: tuple,
    base_left: tuple,
    base_right: tuple,
    fill: tuple,
    outline: tuple,
) -> None:
    """Pfeilspitze mit Outline."""
    draw.polygon([tip, base_left, base_right], fill=outline, outline=outline)
    draw.polygon([tip, base_left, base_right], fill=fill, outline=fill)


def _arrow_straight(
    draw: ImageDraw.Draw,
    direction: str,
    s: int,
    cx: int,
    cy: int,
    margin: int,
    L: int,
    W: int,
    fill: tuple,
) -> None:
    """Gerader Pfeil (Schaft + Spitze) fuer eine Richtung."""
    if direction == "right":
        x0, x1 = margin, s - margin - L
        _arrow_line(draw, [(x0, cy), (x1, cy)], fill, _OUTLINE_COLOR, _ARROW_SHAFT_W)
        tip, left, right = (s - margin, cy), (x1, cy - W), (x1, cy + W)
    elif direction == "left":
        x0, x1 = margin + L, s - margin
        _arrow_line(draw, [(x0, cy), (x1, cy)], fill, _OUTLINE_COLOR, _ARROW_SHAFT_W)
        tip, left, right = (margin, cy), (x0, cy - W), (x0, cy + W)
    elif direction == "up":
        y0, y1 = cy, margin + L
        _arrow_line(draw, [(cx, y0), (cx, y1)], fill, _OUTLINE_COLOR, _ARROW_SHAFT_W)
        tip, left, right = (cx, margin), (cx - W, y1), (cx + W, y1)
    else:  # down
        y0, y1 = margin, cy
        _arrow_line(draw, [(cx, y0), (cx, y1)], fill, _OUTLINE_COLOR, _ARROW_SHAFT_W)
        tip, left, right = (cx, s - margin), (cx - W, y0 + L), (cx + W, y0 + L)
    draw.polygon([tip, left, right], fill=_OUTLINE_COLOR, outline=_OUTLINE_COLOR)
    draw.polygon([tip, left, right], fill=fill, outline=fill)


def _control_point_for_arc(p0: tuple, p2: tuple, offset: float, side: int = 1) -> tuple:
    """Kontrollpunkt fuer weichen Bogen: Mittelsenkrechte der Sehne p0-p2, offset nach einer Seite. side=1 oder -1."""
    mx = (p0[0] + p2[0]) / 2
    my = (p0[1] + p2[1]) / 2
    dx = p2[0] - p0[0]
    dy = p2[1] - p0[1]
    length = math.hypot(dx, dy) or 1
    nx = -dy / length * offset * side
    ny = dx / length * offset * side
    return (mx + nx, my + ny)


def _arrow_curved(
    draw: ImageDraw.Draw,
    direction: str,
    s: int,
    cx: int,
    cy: int,
    margin: int,
    L: int,
    W: int,
    fill: tuple,
) -> None:
    """Gebogener Pfeil: weicher Bogen ueber Mittelsenkrechte (kein Knick)."""
    if direction == "right":
        p0 = (margin, cy - 10)
        p2 = (s - margin - L, cy + 10)
        p1 = _control_point_for_arc(p0, p2, _CURVE_OFFSET, side=1)
        tip = (s - margin, cy)
        base_y = p2[1]
        left = (p2[0], base_y - W)
        right = (p2[0], base_y + W)
    elif direction == "left":
        p0 = (s - margin, cy + 10)
        p2 = (margin + L, cy - 10)
        p1 = _control_point_for_arc(p0, p2, _CURVE_OFFSET, side=-1)
        tip = (margin, cy)
        base_y = p2[1]
        left = (p2[0], base_y - W)
        right = (p2[0], base_y + W)
    elif direction == "up":
        p0 = (cx + 10, s - margin)
        p2 = (cx - 10, margin + L)
        p1 = _control_point_for_arc(p0, p2, _CURVE_OFFSET, side=-1)
        tip = (cx, margin)
        base_x = p2[0]
        left = (base_x - W, p2[1])
        right = (base_x + W, p2[1])
    else:  # down
        p0 = (cx - 10, margin)
        p2 = (cx + 10, s - margin - L)
        p1 = _control_point_for_arc(p0, p2, _CURVE_OFFSET, side=1)
        tip = (cx, s - margin)
        base_x = p2[0]
        left = (base_x - W, p2[1])
        right = (base_x + W, p2[1])
    _draw_curved_shaft(draw, p0, p1, p2, fill, _OUTLINE_COLOR)
    _draw_arrowhead(draw, tip, left, right, fill, _OUTLINE_COLOR)


def create_arrow_image(
    color: Tuple[int, int, int] = (255, 255, 255),
    direction: str = "right",
    curved: bool = False,
) -> Image.Image:
    """Pfeil fuer eine Richtung; curved=True zeichnet einen gebogenen Bogen (wie Referenz)."""
    s = ARROW_SIZE
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx, cy = s // 2, s // 2
    margin = 14
    L = _ARROW_HEAD_LEN
    W = _ARROW_HEAD_W // 2
    fill = (*color, 255)

    if curved:
        _arrow_curved(draw, direction, s, cx, cy, margin, L, W, fill)
    else:
        _arrow_straight(draw, direction, s, cx, cy, margin, L, W, fill)
    return img

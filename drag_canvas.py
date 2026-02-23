"""Drag-and-drop canvas -- custom Streamlit bi-directional component."""

import base64
import io
import os

import streamlit.components.v1 as components
from PIL import Image

CARD_ASPECT = 745 / 1040

_COMPONENT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "drag_canvas_frontend")
_component_func = components.declare_component("drag_canvas", path=_COMPONENT_DIR)


def _bg_to_b64(img: Image.Image, width: int, height: int) -> str:
    """Resize background to cover canvas, return base64 data URL."""
    sw, sh = img.size
    scale = max(width / sw, height / sh)
    new_w, new_h = int(sw * scale), int(sh * scale)
    resized = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - width) // 2
    top = (new_h - height) // 2
    cropped = resized.crop((left, top, left + width, top + height))
    buf = io.BytesIO()
    cropped.convert("RGB").save(buf, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _pil_to_b64(img: Image.Image, width: int, height: int, use_alpha: bool = False) -> str:
    """Encode as JPEG (opaque) or PNG (transparency preserved)."""
    w, h = max(1, width), max(1, height)
    thumb = img.resize((w, h), Image.LANCZOS)
    buf = io.BytesIO()
    if use_alpha and thumb.mode == "RGBA":
        thumb.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    thumb = thumb.convert("RGB")
    thumb.save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def drag_canvas(
    cards: dict,
    canvas_width: int = 540,
    canvas_height: int = 960,
    max_display_height: int = 0,
    selected_id: str | None = None,
    background_image: Image.Image | None = None,
    key: str = "drag_canvas",
) -> dict | None:
    """Render an interactive drag-and-drop canvas with card images.

    Returns ``{positions: [{id, x, y}], selected: str|None}`` after
    interaction, or *None*.
    """
    cards_data = []
    for cid, card in cards.items():
        w, h = card["width"], card["height"]
        el_type = card.get("type", "card")
        img = card["image"]
        use_alpha = el_type == "text" or (img.mode == "RGBA")
        cards_data.append({
            "id": cid,
            "name": card["name"],
            "x": card["x"],
            "y": card["y"],
            "width": w,
            "height": h,
            "rotation": card.get("rotation", 0.0),
            "image_b64": _pil_to_b64(img, w, h, use_alpha=use_alpha),
            "element_type": el_type,
        })

    bg_b64 = ""
    if background_image is not None:
        bg_b64 = _bg_to_b64(background_image, canvas_width, canvas_height)

    return _component_func(
        cards=cards_data,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        max_display_height=max_display_height,
        selected_id=selected_id or "",
        background_b64=bg_b64,
        key=key,
        default=None,
    )

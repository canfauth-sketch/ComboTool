"""MoviePy rendering engine for MTG combo videos.

Supports fade, slide-in (4 directions), and zoom-to-text animations.
Compatible with MoviePy 2.x.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from moviepy import ColorClip, CompositeVideoClip, ImageClip, vfx

# Bestes Resampling (Pillow 9.1+), Fallback fuer aeltere Versionen
_RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS
_BICUBIC = getattr(Image, "Resampling", Image).BICUBIC if hasattr(Image, "Resampling") else Image.BICUBIC

# M15 frame text-box region on a 745x1040 Scryfall PNG
M15_TX, M15_TY, M15_TW, M15_TH = 60, 600, 625, 285

SLIDE_DURATION = 0.5


def _resize_background_to_cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize image to cover target size (crop overflow)."""
    sw, sh = img.size
    scale = max(target_w / sw, target_h / sh)
    new_w, new_h = int(sw * scale), int(sh * scale)
    resized = img.resize((new_w, new_h), _RESAMPLE)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))
FADE_DURATION = 0.5


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def render_video(
    cards_data: dict,
    output_path: str,
    fps: int = 30,
    canvas_size: tuple[int, int] = (1080, 1920),
    background_image: Image.Image | None = None,
) -> str | None:
    """Render the card layout to an MP4 file.

    Parameters
    ----------
    cards_data : dict
        card_id -> {name, image (PIL RGBA), x, y, width, height,
                    start_time, end_time, animation, highlight}
    output_path : str
        Destination file path.
    fps : int
        Frames per second for the output video.
    canvas_size : tuple[int, int]
        (width, height) of the output video.
    """
    if not cards_data:
        return None

    cw, ch = canvas_size
    total_duration = max(c["end_time"] for c in cards_data.values())
    total_duration = max(total_duration, 0.5)

    if background_image is not None:
        bg_img = _resize_background_to_cover(background_image.convert("RGB"), cw, ch)
        bg_arr = np.array(bg_img)
        bg = ImageClip(bg_arr).with_duration(total_duration)
    else:
        bg = ColorClip(size=(cw, ch), color=(20, 20, 30)).with_duration(total_duration)
    clips: list = [bg]

    # Reihenfolge von cards_data.values() = Dict-Insertion-Order, muss mit Preview übereinstimmen
    for card in cards_data.values():
        result = _make_card_clip(card, cw, ch)
        if result is None:
            continue
        if isinstance(result, list):
            clips.extend(result)
        else:
            clips.append(result)

    final = CompositeVideoClip(clips, size=(cw, ch))

    try:
        final.write_videofile(
            output_path,
            fps=fps,
            codec="libx264",
            audio=False,
            logger="bar",
        )
        return output_path
    except Exception as exc:
        print(f"[video_engine] render error: {exc}")
        return None


# ---------------------------------------------------------------------------
# Element image preparation (with rotation and card-only highlight)
# ---------------------------------------------------------------------------

def _sharpen_after_resize(img: Image.Image) -> Image.Image:
    """Leichte Schaerfung nach Skalierung fuer bessere Video-Qualitaet."""
    return img.filter(ImageFilter.UnsharpMask(radius=1, percent=80, threshold=2))


def _prepare_element_image(card: dict) -> tuple[Image.Image, int, int] | None:
    """Return (PIL image, pos_x, pos_y) for MoviePy; applies rotation with expand and center offset."""
    img: Image.Image | None = card.get("image")
    if img is None:
        return None
    w, h = card["width"], card["height"]
    resized = img.resize((w, h), _RESAMPLE)
    resized = _sharpen_after_resize(resized)
    if card.get("type", "card") == "card" and card.get("highlight"):
        resized = _burn_highlight(resized, w, h)
    x, y = card["x"], card["y"]
    angle = card.get("rotation", 0.0)
    if angle != 0:
        rotated = resized.rotate(-angle, resample=_BICUBIC, expand=True)
        rw, rh = rotated.size
        pos_x = int(x + w / 2 - rw / 2)
        pos_y = int(y + h / 2 - rh / 2)
        return (rotated, pos_x, pos_y)
    return (resized, x, y)


def _card_to_array(card: dict) -> tuple[np.ndarray, int, int] | None:
    """Return (RGB or RGBA array, pos_x, pos_y) for use in clips.

    For type arrow, text, mana the image is returned as RGBA so MoviePy
    uses the alpha channel as mask (transparent background).
    """
    prep = _prepare_element_image(card)
    if prep is None:
        return None
    pil_img, pos_x, pos_y = prep
    el_type = card.get("type", "card")
    if el_type in ("arrow", "text", "mana"):
        # RGBA → MoviePy nutzt Alpha als Maske (Pfeil/Text/Mana ohne Hintergrund)
        return (np.array(pil_img.convert("RGBA")), pos_x, pos_y)
    return (np.array(pil_img.convert("RGB")), pos_x, pos_y)


def _burn_highlight(img: Image.Image, w: int, h: int) -> Image.Image:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    sx, sy = w / 745, h / 1040
    x0, y0 = int(M15_TX * sx), int(M15_TY * sy)
    x1, y1 = x0 + int(M15_TW * sx), y0 + int(M15_TH * sy)
    draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 0, 80))
    return Image.alpha_composite(img.convert("RGBA"), overlay)


# ---------------------------------------------------------------------------
# Clip factory
# ---------------------------------------------------------------------------

def _make_card_clip(card: dict, canvas_w: int, canvas_h: int):
    result = _card_to_array(card)
    if result is None:
        return None
    arr, pos_x, pos_y = result

    start = card["start_time"]
    end = card["end_time"]
    duration = max(end - start, 0.1)
    anim = card.get("animation", "fade")
    el_type = card.get("type", "card")

    if anim == "fade":
        return _anim_fade(arr, pos_x, pos_y, start, duration)
    if anim.startswith("slide_in"):
        direction = anim.replace("slide_in_", "")
        return _anim_slide(arr, pos_x, pos_y, start, duration, direction, canvas_w, canvas_h)
    # zoom_to_text nur für Karten (M15-Textbox-Region); andere Typen nutzen fade/slide
    if el_type == "card" and anim == "zoom_to_text":
        return _anim_zoom_to_text(card, arr, pos_x, pos_y, start, duration)

    return (
        ImageClip(arr)
        .with_duration(duration)
        .with_start(start)
        .with_position((pos_x, pos_y))
    )


# ---------------------------------------------------------------------------
# Animation implementations
# ---------------------------------------------------------------------------

def _anim_fade(arr, x, y, start, duration):
    fd = min(FADE_DURATION, duration / 3)
    return (
        ImageClip(arr)
        .with_duration(duration)
        .with_start(start)
        .with_position((x, y))
        .with_effects([vfx.CrossFadeIn(fd), vfx.CrossFadeOut(fd)])
    )


def _anim_slide(arr, x, y, start, duration, direction, canvas_w, canvas_h):
    h_img, w_img = arr.shape[:2]
    sd = min(SLIDE_DURATION, duration / 2)

    origins = {
        "left":   (-w_img, y),
        "right":  (canvas_w, y),
        "top":    (x, -h_img),
        "bottom": (x, canvas_h),
    }
    ox, oy = origins.get(direction, (-w_img, y))

    def _pos(t):
        if t < sd:
            p = t / sd
            return (ox + (x - ox) * p, oy + (y - oy) * p)
        return (x, y)

    return (
        ImageClip(arr)
        .with_duration(duration)
        .with_start(start)
        .with_position(_pos)
    )


def _anim_zoom_to_text(card, full_arr, x, y, start, duration):
    """Two-phase animation: full card -> crossfade -> text-box zoom."""
    img: Image.Image | None = card.get("image")
    if img is None:
        return None

    w, h = card["width"], card["height"]
    sx, sy = w / 745, h / 1040
    tx, ty = int(M15_TX * sx), int(M15_TY * sy)
    tw, th = int(M15_TW * sx), int(M15_TH * sy)
    tw, th = max(tw, 1), max(th, 1)

    resized = img.resize((w, h), _RESAMPLE)
    resized = _sharpen_after_resize(resized)
    text_crop = resized.crop((tx, ty, tx + tw, ty + th))
    text_zoomed = text_crop.resize((w, h), _RESAMPLE)
    text_zoomed = _sharpen_after_resize(text_zoomed)
    text_arr = np.array(text_zoomed.convert("RGB"))

    half = duration / 2
    overlap = min(0.4, half / 2)

    full_clip = (
        ImageClip(full_arr)
        .with_duration(half + overlap)
        .with_start(start)
        .with_position((x, y))
        .with_effects([vfx.CrossFadeOut(overlap)])
    )

    zoom_clip = (
        ImageClip(text_arr)
        .with_duration(half + overlap)
        .with_start(start + half - overlap)
        .with_position((x, y))
        .with_effects([vfx.CrossFadeIn(overlap)])
    )

    return [full_clip, zoom_clip]

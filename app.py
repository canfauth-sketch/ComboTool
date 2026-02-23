"""MTG Combo Video Editor -- Streamlit App (NLE-style layout).

Cards are searched via Scryfall, placed on a 9:16 drag canvas,
timed on a visual timeline, configured via a contextual properties
panel, and exported as MP4.
"""

import os
import uuid

import streamlit as st
from PIL import Image, ImageDraw
from streamlit_searchbox import st_searchbox

from api_handler import (
    bytes_to_image,
    download_card_image,
    fetch_card,
    search_autocomplete,
)
from ai_interpreter import parse_ai_matrix
from element_factory import (
    create_arrow_image,
    create_text_image,
    fetch_mana_symbol,
    get_available_fonts,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CANVAS_FULL_W, CANVAS_FULL_H = 1080, 1920
DISPLAY_SCALE = 0.75
CANVAS_DISP_W = int(CANVAS_FULL_W * DISPLAY_SCALE)
CANVAS_DISP_H = int(CANVAS_FULL_H * DISPLAY_SCALE)

CARD_ASPECT = 745 / 1040
DEFAULT_CARD_H = 450
DEFAULT_CARD_W = int(DEFAULT_CARD_H * CARD_ASPECT)

M15_TX, M15_TY, M15_TW, M15_TH = 60, 600, 625, 285

FADE_DUR = 0.5
SLIDE_DUR = 0.5

ANIMATION_OPTIONS = [
    "fade",
    "slide_in_left",
    "slide_in_right",
    "slide_in_top",
    "slide_in_bottom",
    "zoom_to_text",
]

HANDLE_COLORS = [
    "#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4",
    "#FFEAA7", "#DDA0DD", "#98D8C8", "#F7DC6F",
    "#BB8FCE", "#85C1E9", "#F0B27A", "#82E0AA",
]

PREVIEW_DIR = "previews"

# ---------------------------------------------------------------------------
# Session state helpers
# ---------------------------------------------------------------------------


def _init_state():
    for k, v in {
        "cards": {},
        "selected_card": None,
        "playhead": 0.0,
        "canvas_background": None,
    }.items():
        if k not in st.session_state:
            st.session_state[k] = v
    os.makedirs(PREVIEW_DIR, exist_ok=True)


def _next_color() -> str:
    return HANDLE_COLORS[len(st.session_state.cards) % len(HANDLE_COLORS)]


def _add_card(name: str, card_data: dict, card_image: Image.Image):
    cid = uuid.uuid4().hex[:8]
    n = len(st.session_state.cards)
    st.session_state.cards[cid] = {
        "name": name,
        "image": card_image,
        "oracle_text": card_data.get("oracle_text", ""),
        "x": 40 + (n % 3) * 170,
        "y": 40 + (n // 3) * 240,
        "width": DEFAULT_CARD_W,
        "height": DEFAULT_CARD_H,
        "start_time": 0.0,
        "end_time": 3.0,
        "animation": "fade",
        "highlight": False,
        "color": _next_color(),
        "type": "card",
        "rotation": 0.0,
        "hidden": False,
    }


def _add_element(
    name: str,
    image: Image.Image,
    el_type: str,
    width: int | None = None,
    height: int | None = None,
    **extra,
):
    """Add a generic element (text, mana, arrow, custom) to the canvas. Optional keys (e.g. text_content, text_font_path) stored in card."""
    cid = uuid.uuid4().hex[:8]
    n = len(st.session_state.cards)
    iw, ih = image.size
    if width is None:
        width = min(iw, 400)
    if height is None:
        height = min(ih, 400)
    st.session_state.cards[cid] = {
        "name": name,
        "image": image,
        "x": 40 + (n % 3) * 170,
        "y": 40 + (n // 3) * 240,
        "width": width,
        "height": height,
        "start_time": 0.0,
        "end_time": 3.0,
        "animation": "fade",
        "highlight": False,
        "color": _next_color(),
        "type": el_type,
        "rotation": 0.0,
        "hidden": False,
        **extra,
    }


def _remove_element(cid: str):
    st.session_state.cards.pop(cid, None)
    if st.session_state.get("selected_card") == cid:
        st.session_state["selected_card"] = None


# ---------------------------------------------------------------------------
# Image helpers
# ---------------------------------------------------------------------------


def _apply_highlight(img: Image.Image, card_w: int, card_h: int) -> Image.Image:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    sx, sy = card_w / 745, card_h / 1040
    x0, y0 = int(M15_TX * sx), int(M15_TY * sy)
    x1, y1 = x0 + int(M15_TW * sx), y0 + int(M15_TH * sy)
    draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 0, 80))
    return Image.alpha_composite(img.convert("RGBA"), overlay)


def _resize_background_to_cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize image to cover target size (crop overflow)."""
    sw, sh = img.size
    scale = max(target_w / sw, target_h / sh)
    new_w, new_h = int(sw * scale), int(sh * scale)
    resized = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _paste_card(bg, img, x, y, w, h, opacity=1.0, highlight=False):
    resized = img.resize((w, h), Image.LANCZOS).convert("RGBA")
    if highlight:
        resized = _apply_highlight(resized, w, h)
    if opacity < 1.0:
        alpha = resized.split()[3]
        alpha = alpha.point(lambda a: int(a * opacity))
        resized.putalpha(alpha)
    bg.paste(resized, (x, y), resized)


# ---------------------------------------------------------------------------
# Time-aware preview rendering (PIL)
# ---------------------------------------------------------------------------


def _build_preview_at_time(t: float, full_res: bool = True) -> Image.Image:
    if full_res:
        scale = 1.0 / DISPLAY_SCALE
        w, h = CANVAS_FULL_W, CANVAS_FULL_H
    else:
        scale = 1.0
        w, h = CANVAS_DISP_W, CANVAS_DISP_H

    bg_img = st.session_state.get("canvas_background")
    if bg_img is not None:
        bg = _resize_background_to_cover(bg_img.convert("RGBA"), w, h).copy()
    else:
        bg = Image.new("RGBA", (w, h), (20, 20, 30, 255))

    for card in st.session_state.cards.values():
        img = card.get("image")
        if img is None:
            continue
        start, end = card["start_time"], card["end_time"]
        duration = end - start
        if duration <= 0 or t < start or t > end:
            continue

        rel_t = t - start
        anim = card.get("animation", "fade")
        el_type = card.get("type", "card")
        fx, fy = int(card["x"] * scale), int(card["y"] * scale)
        fw, fh = int(card["width"] * scale), int(card["height"] * scale)
        opacity, pos_x, pos_y, use_img = 1.0, fx, fy, img

        if anim == "fade":
            fd = min(FADE_DUR, duration / 3)
            if rel_t < fd:
                opacity = max(0.05, rel_t / fd)
            elif rel_t > duration - fd:
                opacity = max(0.05, (duration - rel_t) / fd)
        elif anim.startswith("slide_in_"):
            direction = anim.replace("slide_in_", "")
            sd = min(SLIDE_DUR, duration / 2)
            if rel_t < sd:
                p = rel_t / sd
                origins = {"left": (-fw, fy), "right": (w, fy),
                           "top": (fx, -fh), "bottom": (fx, h)}
                ox, oy = origins.get(direction, (-fw, fy))
                pos_x, pos_y = int(ox + (fx - ox) * p), int(oy + (fy - oy) * p)
        elif el_type == "card" and anim == "zoom_to_text":
            half = duration / 2
            if rel_t >= half:
                resized_for_crop = img.resize((fw, fh), Image.LANCZOS)
                csx, csy = fw / 745, fh / 1040
                tx, ty = int(M15_TX * csx), int(M15_TY * csy)
                tw = max(int(M15_TW * csx), 1)
                th = max(int(M15_TH * csy), 1)
                text_crop = resized_for_crop.crop((tx, ty, tx + tw, ty + th))
                use_img = text_crop.resize((fw, fh), Image.LANCZOS)

        # Resize to display size, then apply rotation (expand + center offset)
        use_img = use_img.resize((fw, fh), Image.LANCZOS)
        rot_angle = card.get("rotation", 0.0)
        if rot_angle != 0:
            use_img = use_img.rotate(-rot_angle, resample=Image.BICUBIC, expand=True)
            rw, rh = use_img.size
            pos_x = int(fx + fw / 2 - rw / 2)
            pos_y = int(fy + fh / 2 - rh / 2)
            fw, fh = rw, rh
        _paste_card(bg, use_img, pos_x, pos_y, fw, fh,
                    opacity=opacity, highlight=el_type == "card" and card.get("highlight", False))

    return bg.convert("RGB")


# ---------------------------------------------------------------------------
# Video helpers
# ---------------------------------------------------------------------------


def _prepare_cards_for_video(scale: float = 2.0,
                              canvas_size: tuple[int, int] = (1080, 1920)):
    out = {}
    for cid, c in st.session_state.cards.items():
        out[cid] = {
            "name": c["name"], "image": c["image"],
            "x": int(c["x"] * scale), "y": int(c["y"] * scale),
            "width": int(c["width"] * scale), "height": int(c["height"] * scale),
            "start_time": c["start_time"], "end_time": c["end_time"],
            "animation": c.get("animation", "fade"), "highlight": c.get("highlight", False),
            "type": c.get("type", "card"), "rotation": c.get("rotation", 0.0),
        }
    return out


# ---------------------------------------------------------------------------
# UI -- Search bar (main area)
# ---------------------------------------------------------------------------


def _search_scryfall(searchterm: str) -> list[str]:
    if not searchterm or len(searchterm) < 2:
        return []
    return search_autocomplete(searchterm)


def _render_action_buttons():
    """Vorschau und Export in Eigenschaften-Spalte."""
    if not st.session_state.cards:
        return
    st.caption("Video")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Vorschau", type="secondary", key="btn_preview"):
            _generate_preview()
            st.rerun()
    with c2:
        if st.button("Export", type="primary"):
            _export_video()


def _render_search_bar():
    """Kurze Suchleiste unter den Eigenschaften."""
    selected = st_searchbox(
        _search_scryfall,
        placeholder="Karte suchen ...",
        label="Karte suchen",
        key="card_search",
        clear_on_submit=True,
        debounce=200,
    )
    if selected and selected != st.session_state.get("_last_added"):
        st.session_state["_last_added"] = selected
        _load_and_add_card(selected)
    elif not selected:
        st.session_state.pop("_last_added", None)


def _load_and_add_card(name: str):
    card_data = fetch_card(name)
    if card_data is None:
        st.error(f"Karte '{name}' nicht gefunden.")
        return
    url = card_data["image_url_png"] or card_data["image_url_large"]
    img_bytes = download_card_image(url)
    if img_bytes is None:
        st.error("Bild konnte nicht geladen werden.")
        return
    _add_card(name, card_data, bytes_to_image(img_bytes))


# ---------------------------------------------------------------------------
# UI -- Canvas column (drag canvas) + Handy-Vorschau
# ---------------------------------------------------------------------------


def _render_preview_block():
    """Handy-Vorschau-Bereich statisch: Caption immer, darunter Video oder Platzhalter."""
    st.caption("Handy-Vorschau (9:16)")
    if not st.session_state.cards:
        st.caption("Elemente hinzufügen für Vorschau")
        return
    preview_path = os.path.join(PREVIEW_DIR, "preview.mp4")
    if os.path.exists(preview_path):
        st.video(preview_path)
    else:
        st.caption("Video → Vorschau zum Erzeugen")


def _render_canvas_col():
    from drag_canvas import drag_canvas

    if not st.session_state.cards:
        return

    visible_cards = {k: v for k, v in st.session_state.cards.items() if not v.get("hidden")}
    sel = st.session_state.get("selected_card")
    if sel and st.session_state.cards.get(sel, {}).get("hidden"):
        sel = None
    result = drag_canvas(
        visible_cards,
        canvas_width=CANVAS_DISP_W,
        canvas_height=CANVAS_DISP_H,
        max_display_height=MAX_CANVAS_PREVIEW_H,
        selected_id=sel,
        background_image=st.session_state.get("canvas_background"),
        key="layout_canvas",
    )
    if result:
        for pos in result.get("positions", []):
            cid = pos["id"]
            if cid in st.session_state.cards:
                st.session_state.cards[cid]["x"] = pos["x"]
                st.session_state.cards[cid]["y"] = pos["y"]
                if "rotation" in pos:
                    st.session_state.cards[cid]["rotation"] = pos["rotation"]
        sel = result.get("selected")
        st.session_state["selected_card"] = sel


# ---------------------------------------------------------------------------
# UI -- Background upload
# ---------------------------------------------------------------------------


def _render_add_elements():
    """Add Elements: text, mana, arrow, custom upload."""
    with st.expander("Elemente hinzufügen", expanded=False):
        # Text (transparenter Hintergrund, Schrift wählbar)
        st.caption("Text")
        text_val = st.text_input("Text", placeholder="Text eingeben", key="add_text_input", label_visibility="collapsed")
        text_col = st.color_picker("Farbe", value="#FFFFFF", key="add_text_color")
        text_font = st.slider("Schriftgröße", 12, 96, 48, key="add_text_font")
        fonts = get_available_fonts()
        font_names = [f[0] for f in fonts]
        font_name = st.selectbox("Schrift", font_names, key="add_text_font_choice")
        text_font_path = next((p for n, p in fonts if n == font_name), "")
        if st.button("Text hinzufügen", key="btn_add_text") and text_val:
            r, g, b = int(text_col[1:3], 16), int(text_col[3:5], 16), int(text_col[5:7], 16)
            img = create_text_image(text_val, font_size=text_font, color=(r, g, b), font_path=text_font_path or None)
            _add_element(
                name=f"Text: {text_val[:20]}",
                image=img,
                el_type="text",
                text_content=text_val,
                text_color=(r, g, b),
                text_font_size=text_font,
                text_font_path=text_font_path,
            )
            st.rerun()

        st.divider()
        # Mana: 6 klickbare Symbole (nur eines auswählbar), Anzahl, dann als Block hinzufügen
        st.caption("Mana-Symbole")
        MANA_SYMBOLS = [("{W}", "W"), ("{U}", "U"), ("{B}", "B"), ("{R}", "R"), ("{G}", "G"), ("{C}", "C")]
        if "_mana_selected" not in st.session_state:
            st.session_state["_mana_selected"] = None
        cols = st.columns(6)
        for i, (sym, label) in enumerate(MANA_SYMBOLS):
            with cols[i]:
                is_selected = st.session_state["_mana_selected"] == sym
                if st.button(label, key=f"mana_btn_{sym}", type="primary" if is_selected else "secondary"):
                    st.session_state["_mana_selected"] = sym
                    st.rerun()
        mana_count = st.number_input("Anzahl", min_value=1, max_value=20, value=1, key="add_mana_count")
        if st.session_state.pop("_mana_placeholder_hint", False):
            st.info(
                "Platzhalter verwendet — cairosvg ist nicht verfügbar. "
                "Für echte Mana-Symbole: `pip install cairosvg` (unter Linux ggf. `libcairo2` installieren)."
            )
        sel = st.session_state.get("_mana_selected")
        if st.button("Mana hinzufügen", key="btn_add_mana"):
            if not sel:
                st.warning("Bitte zuerst ein Symbol auswählen (W, U, B, R, G oder C).")
            else:
                mana_val = sel * mana_count
                img, is_placeholder = fetch_mana_symbol(mana_val)
                if img is not None:
                    _add_element(name=f"Mana {sel}×{mana_count}", image=img, el_type="mana")
                    if is_placeholder:
                        st.session_state["_mana_placeholder_hint"] = True
                    st.rerun()
                else:
                    st.error(
                        "Mana-Symbole konnten nicht geladen werden. Mögliche Ursachen: "
                        "Scryfall API nicht erreichbar oder Rate-Limit. "
                        "Ohne Mana-Symbole: `pip install cairosvg` (und ggf. System-Cairo) prüfen."
                    )

        st.divider()
        # Arrow: Richtung + gerade/gebogen
        st.caption("Pfeil")
        arrow_dir = st.selectbox(
            "Richtung",
            options=["right", "left", "up", "down"],
            format_func=lambda x: {"right": "Rechts", "left": "Links", "up": "Hoch", "down": "Runter"}[x],
            key="add_arrow_dir",
            label_visibility="collapsed",
        )
        arrow_shape = st.radio("Form", ["Gerade", "Gebogen"], horizontal=True, key="add_arrow_shape", label_visibility="collapsed")
        curved = arrow_shape == "Gebogen"
        arrow_mirrored = st.checkbox("Spiegeln", value=False, key="add_arrow_mirrored")
        arrow_col = st.color_picker("Farbe", value="#FFFFFF", key="add_arrow_color", label_visibility="collapsed")
        r, g, b = int(arrow_col[1:3], 16), int(arrow_col[3:5], 16), int(arrow_col[5:7], 16)
        if st.button("Pfeil hinzufügen", key="btn_add_arrow"):
            img = create_arrow_image(color=(r, g, b), direction=arrow_dir, curved=curved)
            if arrow_mirrored:
                img = img.transpose(Image.FLIP_TOP_BOTTOM)
            _add_element(
                name="Pfeil",
                image=img,
                el_type="arrow",
                arrow_direction=arrow_dir,
                arrow_curved=curved,
                arrow_color=(r, g, b),
                arrow_mirrored=arrow_mirrored,
            )
            st.rerun()

        st.divider()
        # Custom
        st.caption("Eigenes Bild")
        custom_upload = st.file_uploader("Bild", type=["png", "jpg", "jpeg", "webp"], key="add_custom_upload", label_visibility="collapsed")
        if custom_upload is not None:
            img = bytes_to_image(custom_upload.read())
            img = img.convert("RGBA")
            iw, ih = img.size
            if max(iw, ih) > 2000:
                scale = 2000 / max(iw, ih)
                img = img.resize((int(iw * scale), int(ih * scale)), Image.LANCZOS)
            _add_element(name="Custom", image=img, el_type="custom")
            st.rerun()


def _render_background_upload():
    st.caption("Hintergrund")
    uploaded = st.file_uploader(
        "Bild laden",
        type=["png", "jpg", "jpeg", "webp"],
        key="bg_upload",
        label_visibility="collapsed",
    )
    if uploaded is not None:
        st.session_state["canvas_background"] = bytes_to_image(uploaded.read())
    if st.session_state.get("canvas_background") is not None:
        if st.button("Hintergrund entfernen", key="bg_remove"):
            st.session_state["canvas_background"] = None
            st.rerun()


# ---------------------------------------------------------------------------
# UI -- AI Combo Importer
# ---------------------------------------------------------------------------


def _render_ai_importer():
    """UI zum Einfügen einer AI-Combo-Matrix (JSON)."""
    with st.expander("🤖 AI Combo Importer", expanded=False):
        st.caption("JSON-Matrix aus einem LLM hier einfügen.")
        json_text = st.text_area(
            "AI Combo JSON",
            key="ai_combo_json",
            height=160,
            label_visibility="collapsed",
        )
        col_btn, col_hint = st.columns([1, 1])
        with col_btn:
            if st.button("Build Combo", key="btn_ai_build"):
                if not json_text or not json_text.strip():
                    st.warning("Bitte zuerst gültiges JSON einfügen.")
                else:
                    existing_keys = list(st.session_state.cards.keys())
                    cards_dict, message = parse_ai_matrix(
                        json_text,
                        existing_keys=existing_keys,
                        canvas_w=CANVAS_DISP_W,
                        canvas_h=CANVAS_DISP_H,
                    )
                    if cards_dict is None:
                        if message:
                            st.error(message)
                    else:
                        st.session_state.cards.update(cards_dict)
                        if message:
                            st.warning(message)
                        else:
                            st.success(f"{len(cards_dict)} Elemente importiert.")
                        st.rerun()
        with col_hint:
            st.markdown(
                "<div style='font-size:11px;color:#888'>"
                "Erwartet ein JSON-Array von Elementen (type: card/text/arrow) "
                "mit Zeiten und layout_position."
                "</div>",
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------------------
# UI -- Properties panel (contextual for selected element)
# ---------------------------------------------------------------------------


def _render_properties():
    sel = st.session_state.get("selected_card")
    if not sel or sel not in st.session_state.cards:
        st.markdown(
            "<div style='color:#888;text-align:center;padding:8px 4px;font-size:11px'>"
            "Element waehlen</div>",
            unsafe_allow_html=True,
        )
        return

    card = st.session_state.cards[sel]
    el_type = card.get("type", "card")
    # Thumbnail (all types): begrenztes Seitenverhältnis, damit schmale/hohe Bilder lesbar bleiben
    thumb_img = card["image"]
    tw, th = thumb_img.size
    if th > 0 and tw > 0:
        thumb_h = 56
        thumb_w = max(1, min(120, int(56 * tw / th)))  # max Breite 120, Höhe 56
        if int(56 * tw / th) > 120:
            thumb_h = max(24, int(120 * th / tw))
            thumb_w = 120
        thumb = thumb_img.resize((thumb_w, thumb_h), Image.LANCZOS)
    else:
        thumb = thumb_img.resize((56, 56), Image.LANCZOS)
    col_thumb, col_name = st.columns([1, 2])
    with col_thumb:
        st.image(thumb)
    with col_name:
        st.markdown(f"**{card['name'][:14]}**" + (".." if len(card["name"]) > 14 else ""))

    # Rotation (all elements)
    rot = st.slider("Rotation", -180, 180, int(card.get("rotation", 0.0)), key=f"prop_rot_{sel}")
    card["rotation"] = float(rot)

    if el_type == "text":
        # Text bearbeiten: Inhalt, Farbe, Größe, Schrift (Hintergrund bleibt transparent)
        text_content = card.get("text_content", (card["name"][6:] if card["name"].startswith("Text: ") else ""))
        text_color = card.get("text_color", (255, 255, 255))
        text_hex = "#{:02x}{:02x}{:02x}".format(*text_color)
        new_content = st.text_input("Inhalt", value=text_content, key=f"prop_text_content_{sel}")
        new_hex = st.color_picker("Farbe", value=text_hex, key=f"prop_text_color_{sel}")
        new_color = (int(new_hex[1:3], 16), int(new_hex[3:5], 16), int(new_hex[5:7], 16))
        new_font_size = st.slider("Schriftgröße", 12, 96, card.get("text_font_size", 48), key=f"prop_text_font_size_{sel}")
        fonts = get_available_fonts()
        font_names = [f[0] for f in fonts]
        current_path = card.get("text_font_path", "")
        current_idx = next((i for i, (_, p) in enumerate(fonts) if p == current_path), 0)
        new_font_name = st.selectbox("Schrift", font_names, index=min(current_idx, len(font_names) - 1), key=f"prop_text_font_{sel}")
        new_font_path = next((p for n, p in fonts if n == new_font_name), "")
        if (
            (new_content or " ") != (card.get("text_content") or " ")
            or new_color != tuple(card.get("text_color", (255, 255, 255)))
            or new_font_size != card.get("text_font_size", 48)
            or new_font_path != current_path
        ):
            card["text_content"] = new_content or " "
            card["text_color"] = new_color
            card["text_font_size"] = new_font_size
            card["text_font_path"] = new_font_path
            new_img = create_text_image(
                new_content or " ", font_size=new_font_size, color=new_color, font_path=new_font_path or None
            )
            card["image"] = new_img
            card["width"] = new_img.width
            card["height"] = new_img.height
            card["name"] = f"Text: {(new_content or ' ')[:20]}"
            st.rerun()

    if el_type == "arrow":
        if "arrow_color" not in card:
            card["arrow_color"] = (255, 255, 255)
        if "arrow_direction" not in card:
            card["arrow_direction"] = "right"
        if "arrow_curved" not in card:
            card["arrow_curved"] = False
        if "arrow_mirrored" not in card:
            card["arrow_mirrored"] = False
        arrow_color = card.get("arrow_color", (255, 255, 255))
        arrow_hex = "#{:02x}{:02x}{:02x}".format(*arrow_color)
        new_arrow_hex = st.color_picker("Farbe", value=arrow_hex, key=f"prop_arrow_color_{sel}")
        new_arrow_color = (int(new_arrow_hex[1:3], 16), int(new_arrow_hex[3:5], 16), int(new_arrow_hex[5:7], 16))
        new_arrow_mirrored = st.checkbox("Spiegeln", value=card.get("arrow_mirrored", False), key=f"prop_arrow_mirrored_{sel}")
        if new_arrow_color != tuple(arrow_color) or new_arrow_mirrored != card.get("arrow_mirrored", False):
            card["arrow_color"] = new_arrow_color
            card["arrow_mirrored"] = new_arrow_mirrored
            direction = card.get("arrow_direction", "right")
            curved = card.get("arrow_curved", False)
            new_img = create_arrow_image(color=new_arrow_color, direction=direction, curved=curved)
            if new_arrow_mirrored:
                new_img = new_img.transpose(Image.FLIP_TOP_BOTTOM)
            card["image"] = new_img
            card["width"] = new_img.width
            card["height"] = new_img.height
            st.rerun()

    if el_type == "card":
        new_h = st.slider("Groesse", 56, CANVAS_DISP_H // 2, card["height"], key=f"prop_size_{sel}")
        card["height"] = new_h
        card["width"] = int(new_h * CARD_ASPECT)
        anim = card.get("animation", "fade")
        idx = ANIMATION_OPTIONS.index(anim) if anim in ANIMATION_OPTIONS else 0
        card["animation"] = st.selectbox("Animation", ANIMATION_OPTIONS, index=idx, key=f"prop_anim_{sel}")
        label = "ohne Highlight" if card.get("highlight", False) else "Highlight"
        if st.button(label, key=f"prop_hl_{sel}"):
            card["highlight"] = not card.get("highlight", False)
            st.rerun()
    else:
        new_w = st.slider("Breite", 20, CANVAS_DISP_W, card["width"], key=f"prop_w_{sel}")
        new_h = st.slider("Hoehe", 20, CANVAS_DISP_H // 2, card["height"], key=f"prop_h_{sel}")
        card["width"] = new_w
        card["height"] = new_h
        # Bei Text: wenn Anzeigegröße von der Bildgröße abweicht, Bild mit angepasster Schriftgröße neu rendern
        cur_img = card.get("image")
        if el_type == "text" and cur_img and (new_w != cur_img.size[0] or new_h != cur_img.size[1]):
            text_content = card.get("text_content", (card["name"][6:] if card["name"].startswith("Text: ") else "")) or " "
            text_color = card.get("text_color", (255, 255, 255))
            text_font_size = card.get("text_font_size", 48)
            text_font_path = card.get("text_font_path", "")
            old_h = card.get("image").size[1] if card.get("image") else new_h
            if old_h and old_h != new_h:
                text_font_size = max(12, min(96, int(text_font_size * new_h / old_h)))
            new_img = create_text_image(
                text_content, font_size=text_font_size, color=text_color, font_path=text_font_path or None
            )
            card["image"] = new_img
            card["text_font_size"] = text_font_size
            st.rerun()
        anim = card.get("animation", "fade")
        # zoom_to_text nur für Karten; bei anderen Typen nur fade/slide anbieten
        options_non_card = [o for o in ANIMATION_OPTIONS if o != "zoom_to_text"]
        idx = options_non_card.index(anim) if anim in options_non_card else 0
        card["animation"] = st.selectbox("Animation", options_non_card, index=idx, key=f"prop_anim_{sel}")

    if card.get("hidden"):
        if st.button("Einblenden", key=f"prop_show_{sel}"):
            card["hidden"] = False
            st.rerun()
    else:
        if st.button("Ausblenden", key=f"prop_hide_{sel}"):
            card["hidden"] = True
            st.rerun()
    if st.button("Entfernen", key=f"prop_rm_{sel}"):
        _remove_element(sel)
        st.rerun()


# ---------------------------------------------------------------------------
# UI -- Timeline (visual bars)
# ---------------------------------------------------------------------------


def _render_timeline():
    if not st.session_state.cards:
        return

    from timeline_editor import timeline_editor

    max_time = 45.0

    result = timeline_editor(
        st.session_state.cards,
        max_time=max_time,
        playhead=st.session_state.get("playhead", 0.0),
        selected_id=st.session_state.get("selected_card"),
        key="timeline",
    )
    if result:
        for c in result.get("cards", []):
            cid = c["id"]
            if cid in st.session_state.cards:
                st.session_state.cards[cid]["start_time"] = c["start"]
                st.session_state.cards[cid]["end_time"] = c["end"]
        if "playhead" in result:
            st.session_state["playhead"] = result["playhead"]
        new_sel = result.get("selected")
        if new_sel is not None:
            old_sel = st.session_state.get("selected_card")
            st.session_state["selected_card"] = new_sel
            if new_sel != old_sel:
                st.rerun()


def _generate_preview():
    from video_engine import render_video

    cards = _prepare_cards_for_video(scale=1.0,
                                      canvas_size=(CANVAS_DISP_W, CANVAS_DISP_H))
    path = os.path.join(PREVIEW_DIR, "preview.mp4")
    with st.spinner("Vorschau wird gerendert ..."):
        ok = render_video(cards, path, fps=15,
                          canvas_size=(CANVAS_DISP_W, CANVAS_DISP_H),
                          background_image=st.session_state.get("canvas_background"))
    if ok:
        st.success("Vorschau fertig!")
    else:
        st.error("Fehler beim Rendern der Vorschau.")


def _export_video():
    from video_engine import render_video

    cards = _prepare_cards_for_video(scale=1.0 / DISPLAY_SCALE,
                                      canvas_size=(CANVAS_FULL_W, CANVAS_FULL_H))
    path = os.path.join(PREVIEW_DIR, "output.mp4")
    with st.spinner("Full-HD Video wird gerendert ..."):
        ok = render_video(cards, path, fps=30,
                          canvas_size=(CANVAS_FULL_W, CANVAS_FULL_H),
                          background_image=st.session_state.get("canvas_background"))
    if ok:
        with open(path, "rb") as fh:
            st.download_button("Video herunterladen", fh,
                               file_name="combo_video.mp4", mime="video/mp4")
    else:
        st.error("Fehler beim Rendern.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


# Max. 10 Karten in der Timeline: Hoehe = ruler(28) + 10*track(28) + padding
TIMELINE_MAX_HEIGHT = 28 + 10 * 28 + 2 + 4
# Max-Hoehe Canvas-Container: gross genug zum Arbeiten, aber begrenzt damit kein Scrollen noetig ist
MAX_CANVAS_PREVIEW_H = min(880, max(650, int(CANVAS_DISP_H * 0.9)))

def main():
    st.set_page_config(
        page_title="MTG Combo Video Editor",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(f"""
    <style>
    /* Canvas und Handy-Vorschau gleich gross, max Hoehe damit Timeline sichtbar */
    div[data-testid="stVerticalBlock"] video {{ max-height: {MAX_CANVAS_PREVIEW_H}px !important; }}
    </style>
    """, unsafe_allow_html=True)
    _init_state()

    col_canvas, col_preview, col_props = st.columns([5, 2, 1])
    with col_canvas:
        _render_canvas_col()
    with col_preview:
        col_settings, col_video = st.columns([1, 2])
        with col_settings:
            st.markdown("**Einstellungen für ausgewähltes Objekt**")
            _render_properties()
        with col_video:
            _render_preview_block()
    with col_props:
        st.markdown("**Eigenschaften**")
        _render_ai_importer()
        _render_add_elements()
        _render_background_upload()
        st.caption("Karte suchen")
        _render_search_bar()
        _render_action_buttons()

    _render_timeline()


if __name__ == "__main__":
    main()

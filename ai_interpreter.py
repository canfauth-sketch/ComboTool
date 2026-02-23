"""AI Combo Matrix Interpreter.

Parst eine von einem LLM gelieferte JSON-\"Combo Sequence Matrix\" und wandelt
sie in das Karten-Dictionary-Format um, das in ``st.session_state.cards``
verwendet wird.

WICHTIG:
- Dieses Modul kennt Streamlit nicht und greift NICHT direkt auf
  ``st.session_state`` zu.
- Alle Konstanten zu Canvas-Groesse werden von aussen uebergeben
  (canvas_w, canvas_h), damit es keine doppelten Quellen der Wahrheit gibt.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Tuple

from PIL import Image

from api_handler import bytes_to_image, download_card_image, fetch_card
from element_factory import create_arrow_image, create_text_image, fetch_mana_symbol


# Karten-Seitenverhaeltnis der Scryfall-PNGs (745x1040)
CARD_ASPECT = 745 / 1040

# Erlaubte Felder-Werte aus dem Schema
_ALLOWED_TYPES = {"card", "text", "arrow", "mana"}
_ALLOWED_LAYOUTS = {"left", "center", "right", "top", "bottom"}
_ALLOWED_ANIMATIONS = {
    "fade",
    "slide_in_left",
    "slide_in_right",
    "slide_in_top",
    "slide_in_bottom",
    "zoom_to_text",
}

# Anteil der Canvas-Hoehe, der in etwa der bisherigen Standard-Kartenhoehe entspricht
_DEFAULT_CARD_HEIGHT_FACTOR = 450.0 / 1920.0


def parse_ai_matrix(
    json_string: str,
    existing_keys: list[str],
    canvas_w: int,
    canvas_h: int,
) -> Tuple[Dict[str, Dict[str, Any]] | None, str | None]:
    """Parse die AI-Combo-Matrix und erzeuge Karten-Dicts.

    Parameters
    ----------
    json_string:
        JSON-String, der ein Array von Element-Objekten enthaelt.
    existing_keys:
        Bereits verwendete Keys in ``st.session_state.cards``; werden genutzt,
        um ID-Kollisionen zu vermeiden.
    canvas_w, canvas_h:
        Aktuelle Canvas-Abmessungen (Display-Canvas), um Positionen und
        sinnvolle Default-Groessen zu berechnen.

    Returns
    -------
    (cards_dict, message):
        - cards_dict: Dict[id -> card_dict] bei Erfolg oder None bei fatalem Fehler.
        - message: Optionale Warn-/Fehlermeldung (z. B. fuer korrigierte Werte).
    """
    try:
        data = json.loads(json_string)
    except json.JSONDecodeError as exc:
        return None, f"Ungültiges JSON: {exc}"

    if not isinstance(data, list):
        return None, "Die AI-Combo-Matrix muss ein JSON-Array sein."

    used_ids: set[str] = set(existing_keys)
    new_cards: Dict[str, Dict[str, Any]] = {}
    warnings: list[str] = []

    for idx, raw_el in enumerate(data):
        if not isinstance(raw_el, dict):
            return None, f"Element an Position {idx} ist kein Objekt."

        required_keys = ["id", "type", "name", "start_time", "end_time", "layout_position"]
        missing = [k for k in required_keys if k not in raw_el]
        if missing:
            ident = raw_el.get("id", f"index {idx}")
            missing_str = ", ".join(missing)
            return None, f"Element '{ident}' fehlt die Pflichtfelder: {missing_str}."

        raw_id = str(raw_el.get("id"))
        el_type = str(raw_el.get("type")).lower()
        if el_type not in _ALLOWED_TYPES:
            return None, f"Ungültiger type '{raw_el.get('type')}' für Element '{raw_id}'. Erlaubt: card, text, arrow, mana."

        name = str(raw_el.get("name") or "").strip()
        if not name:
            return None, f"Element '{raw_id}' hat keinen gültigen Namen/Text."

        if el_type == "mana":
            mana_raw = raw_el.get("mana")
            if mana_raw is None or not str(mana_raw).strip():
                return None, f"Element '{raw_id}' hat type 'mana' – Pflichtfeld 'mana' (z.B. 'U', 'UUU', 'WUBRG') fehlt."

        try:
            start_time = float(raw_el.get("start_time"))
            end_time = float(raw_el.get("end_time"))
        except (TypeError, ValueError):
            return None, f"Ungültige Zeiten für Element '{raw_id}'. 'start_time' und 'end_time' müssen Zahlen sein."

        if end_time <= start_time:
            end_time = start_time + 1.0
            warnings.append(
                f"end_time wurde für Element '{raw_id}' auf {end_time:.2f}s angepasst (war <= start_time)."
            )

        layout = str(raw_el.get("layout_position") or "center").lower()
        if layout not in _ALLOWED_LAYOUTS:
            warnings.append(
                f"layout_position '{layout}' für Element '{raw_id}' ist ungültig. Verwende 'center'."
            )
            layout = "center"

        raw_anim = raw_el.get("animation")
        default_anim = "slide_in_right" if el_type == "card" else "fade"
        if isinstance(raw_anim, str) and raw_anim.strip():
            animation = raw_anim.strip()
        else:
            animation = default_anim
        if animation not in _ALLOWED_ANIMATIONS:
            warnings.append(
                f"animation '{animation}' für Element '{raw_id}' ist unbekannt. Verwende '{default_anim}'."
            )
            animation = default_anim

        cid = _make_unique_id(raw_id, used_ids)

        try:
            if el_type == "card":
                card_dict = _build_card_element(
                    name=name,
                    start_time=start_time,
                    end_time=end_time,
                    layout=layout,
                    animation=animation,
                    canvas_w=canvas_w,
                    canvas_h=canvas_h,
                )
            elif el_type == "text":
                card_dict = _build_text_element(
                    text=name,
                    start_time=start_time,
                    end_time=end_time,
                    layout=layout,
                    animation=animation,
                    canvas_w=canvas_w,
                    canvas_h=canvas_h,
                )
            elif el_type == "mana":
                mana_str = str(raw_el.get("mana", "")).strip()
                card_dict = _build_mana_element(
                    mana_str=mana_str,
                    name=name,
                    start_time=start_time,
                    end_time=end_time,
                    layout=layout,
                    animation=animation,
                    canvas_w=canvas_w,
                    canvas_h=canvas_h,
                )
            else:  # arrow
                target_id = raw_el.get("target_id")
                card_dict = _build_arrow_element(
                    name=name,
                    start_time=start_time,
                    end_time=end_time,
                    layout=layout,
                    animation=animation,
                    canvas_w=canvas_w,
                    canvas_h=canvas_h,
                    target_id=str(target_id) if target_id is not None else None,
                )
        except Exception as exc:
            return None, f"Fehler beim Erzeugen von Element '{raw_id}': {exc}"

        new_cards[cid] = card_dict

    message = " ".join(warnings) if warnings else None
    return new_cards, message


def _make_unique_id(raw_id: str, used: set[str]) -> str:
    """Sanitiziere und de-dupliziere eine ID gegen bereits verwendete Keys."""
    base = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_id or "el")
    if not base:
        base = "el"
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f"{base}_{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _layout_to_xy(
    layout: str,
    w: int,
    h: int,
    canvas_w: int,
    canvas_h: int,
) -> Tuple[int, int]:
    """Mappe eine semantische Position auf ungefaehre Canvas-Koordinaten."""
    margin_x = max(20, canvas_w // 16)
    margin_y = max(40, canvas_h // 24)

    center_x = max(0, (canvas_w - w) // 2)
    center_y = max(0, (canvas_h - h) // 2)

    x, y = center_x, center_y

    if layout == "left":
        x = margin_x
    elif layout == "right":
        x = max(margin_x, canvas_w - w - margin_x)
    elif layout == "center":
        x = center_x

    if layout == "top":
        y = margin_y
    elif layout == "bottom":
        y = max(margin_y, canvas_h - h - margin_y)

    x = max(0, min(x, max(0, canvas_w - w)))
    y = max(0, min(y, max(0, canvas_h - h)))
    return x, y


def _build_card_element(
    name: str,
    start_time: float,
    end_time: float,
    layout: str,
    animation: str,
    canvas_w: int,
    canvas_h: int,
) -> Dict[str, Any]:
    """Erzeuge ein Karten-Element (inkl. Scryfall-Fetch)."""
    card_data = fetch_card(name)
    if card_data is None:
        raise ValueError(f"Karte '{name}' nicht gefunden.")

    url = (
        card_data.get("image_url_png")
        or card_data.get("image_url_large")
        or card_data.get("image_url_normal")
        or card_data.get("image_url_small")
    )
    if not url:
        raise ValueError(f"Keine Bild-URL für Karte '{name}'.")

    img_bytes = download_card_image(url)
    if img_bytes is None:
        raise ValueError(f"Bild für Karte '{name}' konnte nicht geladen werden.")

    img = bytes_to_image(img_bytes).convert("RGBA")

    target_h = max(56, int(canvas_h * _DEFAULT_CARD_HEIGHT_FACTOR))
    target_w = max(20, int(target_h * CARD_ASPECT))

    x, y = _layout_to_xy(layout, target_w, target_h, canvas_w, canvas_h)

    return {
        "name": name,
        "image": img,
        "oracle_text": card_data.get("oracle_text", ""),
        "x": x,
        "y": y,
        "width": target_w,
        "height": target_h,
        "start_time": start_time,
        "end_time": end_time,
        "animation": animation,
        "highlight": False,
        "color": "#666666",
        "type": "card",
        "rotation": 0.0,
        "hidden": False,
    }


def _build_text_element(
    text: str,
    start_time: float,
    end_time: float,
    layout: str,
    animation: str,
    canvas_w: int,
    canvas_h: int,
) -> Dict[str, Any]:
    """Erzeuge ein Text-Element (transparenter Hintergrund)."""
    font_size = 48
    color = (255, 255, 255)
    img = create_text_image(text, font_size=font_size, color=color, font_path=None)
    w, h = img.size

    x, y = _layout_to_xy(layout, w, h, canvas_w, canvas_h)

    return {
        "name": f"Text: {text[:20]}",
        "image": img,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "start_time": start_time,
        "end_time": end_time,
        "animation": animation,
        "highlight": False,
        "color": "#666666",
        "type": "text",
        "rotation": 0.0,
        "hidden": False,
        "text_content": text,
        "text_color": color,
        "text_font_size": font_size,
        "text_font_path": "",
    }


def _mana_string_to_scryfall(mana_str: str) -> str:
    """Konvertiere LLM-Mana-String (z.B. 'UUU', 'WUBRG', '2U') in Scryfall-Format '{U}{U}{U}'."""
    s = (mana_str or "").strip().upper()
    if not s:
        return ""
    # Erlaubt: W, U, B, R, G, C und Ziffern 0-9
    allowed = set("WUBRGC0123456789")
    result = []
    for c in s:
        if c in allowed:
            result.append(f"{{{c}}}")
    return "".join(result) if result else ""


def _build_mana_element(
    mana_str: str,
    name: str,
    start_time: float,
    end_time: float,
    layout: str,
    animation: str,
    canvas_w: int,
    canvas_h: int,
) -> Dict[str, Any]:
    """Erzeuge ein Mana-Symbol-Element (echte Symbole, kein Text)."""
    symbol_str = _mana_string_to_scryfall(mana_str)
    if not symbol_str:
        raise ValueError(
            f"Mana-String '{mana_str}' ist leer oder enthält keine gültigen Symbole (W, U, B, R, G, C, 0-9)."
        )

    size = 64
    img, is_placeholder = fetch_mana_symbol(symbol_str, size=size)
    if img is None:
        raise ValueError(
            f"Mana-Symbole für '{mana_str}' konnten nicht geladen werden (API oder Symbology)."
        )

    w, h = img.size
    x, y = _layout_to_xy(layout, w, h, canvas_w, canvas_h)

    return {
        "name": name or f"Mana {mana_str}",
        "image": img,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "start_time": start_time,
        "end_time": end_time,
        "animation": animation,
        "highlight": False,
        "color": "#666666",
        "type": "mana",
        "rotation": 0.0,
        "hidden": False,
    }


def _build_arrow_element(
    name: str,
    start_time: float,
    end_time: float,
    layout: str,
    animation: str,
    canvas_w: int,
    canvas_h: int,
    target_id: str | None = None,
) -> Dict[str, Any]:
    """Erzeuge ein Pfeil-Element mit Standard-Parametern."""
    direction = "right"
    curved = False
    mirrored = False
    color = (255, 255, 255)

    img = create_arrow_image(color=color, direction=direction, curved=curved)
    if mirrored:
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
    w, h = img.size

    x, y = _layout_to_xy(layout, w, h, canvas_w, canvas_h)

    card: Dict[str, Any] = {
        "name": name or "Pfeil",
        "image": img,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "start_time": start_time,
        "end_time": end_time,
        "animation": animation,
        "highlight": False,
        "color": "#666666",
        "type": "arrow",
        "rotation": 0.0,
        "hidden": False,
        "arrow_direction": direction,
        "arrow_curved": curved,
        "arrow_color": color,
        "arrow_mirrored": mirrored,
    }
    if target_id:
        card["target_id"] = target_id
    return card


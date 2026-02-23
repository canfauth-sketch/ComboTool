"""Scryfall API communication module for MTG card search and image retrieval."""

import io
from typing import Optional

import requests
import scrython
import streamlit as st
from PIL import Image


@st.cache_data(ttl=3600, show_spinner=False)
def search_autocomplete(query: str) -> list[str]:
    """Return up to 20 card name suggestions for a partial query."""
    if len(query) < 2:
        return []
    try:
        result = scrython.cards.Autocomplete(q=query)
        return result.data
    except Exception:
        return []


@st.cache_data(ttl=3600, show_spinner="Karte wird geladen...")
def fetch_card(name: str) -> Optional[dict]:
    """Fetch full card data by exact name. Returns a dict with relevant fields."""
    try:
        card = scrython.cards.Named(exact=name)

        try:
            image_uris = card.image_uris
        except Exception:
            image_uris = {}
            if hasattr(card, "card_faces") and card.card_faces:
                face = card.card_faces[0]
                if isinstance(face, dict):
                    image_uris = face.get("image_uris", {})

        oracle_text = ""
        try:
            oracle_text = card.oracle_text
        except Exception:
            pass

        return {
            "name": card.name,
            "oracle_text": oracle_text,
            "type_line": card.type_line,
            "mana_cost": getattr(card, "mana_cost", ""),
            "image_url_png": image_uris.get("png", ""),
            "image_url_large": image_uris.get("large", ""),
            "image_url_normal": image_uris.get("normal", ""),
            "image_url_small": image_uris.get("small", ""),
        }
    except Exception:
        return None


@st.cache_data(ttl=86400, show_spinner=False)
def download_card_image(image_url: str) -> Optional[bytes]:
    """Download a card image and return raw bytes (cacheable by Streamlit)."""
    if not image_url:
        return None
    try:
        resp = requests.get(image_url, timeout=15)
        resp.raise_for_status()
        return resp.content
    except Exception:
        return None


def bytes_to_image(raw: bytes) -> Image.Image:
    """Convert raw image bytes to a PIL Image (RGBA)."""
    return Image.open(io.BytesIO(raw)).convert("RGBA")

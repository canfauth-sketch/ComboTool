"""Visual timeline editor -- custom Streamlit bi-directional component."""

import os

import streamlit.components.v1 as components

_COMPONENT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "timeline_frontend")
_component_func = components.declare_component("timeline_editor", path=_COMPONENT_DIR)


def timeline_editor(
    cards: dict,
    max_time: float = 45.0,
    playhead: float = 0.0,
    selected_id: str | None = None,
    key: str = "timeline_editor",
) -> dict | None:
    """Render a visual timeline with draggable / resizable bars.

    Returns ``{cards: [{id, start, end}], playhead: float, selected: str|None}``
    after user interaction, or *None*.
    """
    cards_data = []
    for cid, card in cards.items():
        cards_data.append({
            "id": cid,
            "name": card["name"],
            "start": card["start_time"],
            "end": card["end_time"],
            "color": card.get("color", "#666"),
        })

    return _component_func(
        cards=cards_data,
        max_time=max_time,
        playhead=playhead,
        selected_id=selected_id or "",
        key=key,
        default=None,
    )

# MTG Combo Video Editor -- Agent Handoff

## MVP (Minimum Viable Product) – Stand

Der aktuelle Stand wird als **MVP** deklariert: Kernfunktionen für das Erstellen von MTG-Combo-Videos (Karten/Elemente platzieren, timen, animieren, als 9:16-Video exportieren) sind umgesetzt und nutzbar. Nachfolgende Änderungen bauen darauf auf oder erweitern gezielt.

---

## Letzter Stand (MVP)

### UI-Layout
- **Drei Spalten** `[5, 2, 1]`: **Canvas** (links, groß) | **Mitte** (Objekt-Einstellungen + Handy-Vorschau) | **Eigenschaften** (rechts).
- **Mittlere Spalte:** Zwei Bereiche nebeneinander: links **„Einstellungen für ausgewähltes Objekt“** (Rotation, Größe, Animation, Typ-spezifisch: Text/ Karte/ Pfeil etc., Entfernen), rechts **„Handy-Vorschau (9:16)“** (statisch: Caption + Video oder Platzhalter).
- **Rechte Spalte:** Eigenschaften-Überschrift, Elemente hinzufügen (Expander), Hintergrund-Upload, Kartensuche, Vorschau/Export.
- **Timeline:** 45 s, unten über die volle Breite.

### Canvas
- **Anzeige:** `DISPLAY_SCALE = 0.75` → 810×1440 px; Max-Höhe dynamisch `min(880, max(650, CANVAS_DISP_H*0.9))` (kein Scrollen nötig).
- Drag/Position, **Rotation-Handle** nur bei ausgewähltem Element, AABB-Clamping, 250 ms Render-Ignore, Touch-Cooldown. Keine Beschriftungen unter Elementen; `element_type` ans Frontend (Text als PNG mit Transparenz).

### Elemente (Session State)
- Generische „Elements“: `type` (card | text | mana | arrow | custom), `rotation`, `name`, `image` (PIL RGBA), Position, Timeline-Daten.
- **Karten:** Default-Größe 450 px Höhe (Breite aus 745:1040). Scryfall PNG (745×1040).
- **Text:** `text_content`, `text_color`, `text_font_size`, `text_font_path`; Schrift wählbar, transparent; in Einstellungen: Inhalt, Farbe, Schriftgröße, Schrift.
- **Mana:** 6 Symbole (W,U,B,R,G,C), Anzahl 1–20, Block ohne Rotation, überlappend; cairosvg optional (Platzhalter + Hinweis).
- **Pfeil:** `arrow_direction` (right|left|up|down), `arrow_curved` (gerade/gebogen), `arrow_color` (RGB), `arrow_mirrored` (vertikal gespiegelt). Gerade + gebogene Varianten; weiche Bezier-Kurve (kein Knick). In Einstellungen: Farbe, Spiegeln; beim Hinzufügen: Richtung, Form, Spiegeln, Farbe.
- **Custom:** Eigenes Bild-Upload.

### Video / Qualität
- **Vorschau:** CANVAS_DISP (810×1440), 15 fps. **Export:** Full-HD 1080×1920, 30 fps.
- Karten-Assets: LANCZOS-Resampling, leichte UnsharpMask-Scharfung nach Skalierung; Reihenfolge = Dict-Insertion-Order; zoom_to_text nur für `type == "card"` (M15-Textbox).

### Koordinaten / Technik
- Display: 810×1440 (0.75× Full). Full-Res: 1080×1920. Karten-Seitenverhältnis 745:1040.
- Timeline-Payload: `cards: [{id, start, end}]`, `playhead`, `selected`. Canvas: `positions: [{id, x, y, rotation?}]`, `selected`.

---

## Bekannte Bugs / offene Punkte (für Nachfolger)

- **Mana:** Scryfall Edge-Cases (Phyrexian, Hybrid), Rate-Limits ggf. prüfen; ohne cairosvg Platzhalter + Hinweis.
- **zoom_to_text:** nur für Karten, Thumbnail-Seitenverhältnis begrenzt.
- **Alte Sessions:** `.get("type","card")`, `.get("rotation",0.0)`, bei Pfeilen `.get("arrow_direction","right")` etc. für Abwärtskompatibilität.

---

## Projekt-Pfad

`/home/can/Schreibtisch/ComboTool 2`

## Starten

```bash
cd "/home/can/Schreibtisch/ComboTool 2"
source venv/bin/activate
streamlit run app.py --server.headless true --server.port 8501
```

App: `http://localhost:8501`

---

## Dateien

| Datei | Zweck |
|-------|--------|
| `app.py` | Streamlit UI: NLE-Layout (3 Spalten, Objekteinstellungen in Mitte), Session State, Elemente hinzufügen (Text/Mana/Pfeil/Custom), Eigenschaften, Canvas/Timeline, Vorschau/Export |
| `drag_canvas.py` | cards → cards_data inkl. `rotation`, `element_type`; RGBA/Text als PNG; positions (id, x, y, rotation) |
| `drag_canvas_frontend/index.html` | Drag + Rotation-Handle (nur bei selected), AABB-Clamping, 250 ms Ignore, Touch-Cooldown |
| `timeline_editor.py` / `timeline_frontend/index.html` | Timeline (name, start_time, end_time, color), 300 ms Render-Ignore |
| `element_factory.py` | Text (FONT_CHOICES, get_available_fonts), Mana (Scryfall, cairosvg), **Pfeil** (gerade/gebogen, Bezier, Farbe) |
| `api_handler.py` | Scryfall: Autocomplete, Card Fetch, Image Download (PNG bevorzugt) |
| `video_engine.py` | MoviePy: Rotation, Highlight/zoom_to_text (nur Karten), LANCZOS + UnsharpMask |
| `requirements.txt` | Dependencies (inkl. cairosvg) |
| `previews/` | Gerenderte Videos (preview.mp4, output.mp4) |
| **`GEMINI_REFERENCE.md`** | **Einzige Referenz für AI/LLM (Gemini): JSON-Schema (Combo Sequence Matrix), erlaubte Werte, typspezifische Regeln, Beispiele, zukünftige Felder. Parser: `ai_interpreter.parse_ai_matrix`.** |

---

## Was im MVP funktioniert

- [x] Kartensuche, Karten laden, Drag-Canvas (Verschieben, Rotation, AABB-Clamping)
- [x] Layout: Canvas groß links, Objekteinstellungen + Handy-Vorschau Mitte, Eigenschaften rechts; Timeline 45 s unten
- [x] Elemente: Karten (Default 450), Text (Schrift/Farbe), Mana (6 Symbole, Block), **Pfeil** (4 Richtungen, gerade/gebogen, Farbe, Spiegeln), Custom-Upload
- [x] Einstellungen für ausgewähltes Objekt in der Mitte (Farbe bei Text/Pfeil, Größe/Animation, Entfernen)
- [x] Timeline (Verschieben/Resize), Playhead, Vorschau, Export Full-HD
- [x] Video: bessere Kartenqualität (Resampling, Schärfung); Hintergrund-Upload

---

## Kontext für nächsten Agenten

- **Nicht ändern:** Timeline-Struktur (nur name, start_time, end_time, color); alles im Canvas als PIL-Bild (1:1-Parität mit Video).
- **Weitere Ideen (post-MVP):** Audio-Track, Undo/Redo, Projekt speichern/laden, mehr Animationen, Shortcuts.

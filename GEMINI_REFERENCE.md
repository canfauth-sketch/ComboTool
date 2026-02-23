# AI Combo Matrix – Referenz für LLM (Gemini u. a.)

Dieses Dokument ist die **einzige autoritative Quelle** für das JSON-Schema und alle Regeln, die ein externes LLM (z. B. Gemini) benötigt, um eine **Combo Sequence Matrix** zu erzeugen. Die App parst dieses JSON in [ai_interpreter.py](ai_interpreter.py) und füllt `st.session_state.cards` – danach funktionieren Canvas, Timeline und Export wie gewohnt.

---

## 1. Zweck

- **Eingabe:** Natürliche Sprache (z. B. „Kinnan erscheint links bei 2s, Text oben von 1–5s“).
- **Ausgabe:** Ein einziges **JSON-Array** von Elementen (Combo Sequence Matrix).
- **Verwendung:** Der Nutzer fügt das JSON in den **AI Combo Importer** (Eigenschaften-Spalte) ein und klickt „Build Combo“. Die App lädt Karten von Scryfall, erzeugt Text-/Pfeil-/Mana-Bilder, mappt `layout_position` auf Koordinaten und merged die Elemente in die Session. Alle bestehenden UI-Tools (Canvas, Timeline, Eigenschaften) bleiben nutzbar.

---

## 2. JSON-Schema (Combo Sequence Matrix)

**Root:** Ein **Array** von Objekten. Jedes Objekt = ein Element im Video.

### 2.1 Pflichtfelder (alle Typen)

| Feld | Typ | Beschreibung |
|------|-----|--------------|
| `id` | string | Eindeutige ID im Array. Nur Zeichen: `a-zA-Z0-9_-`. Keine Duplikate. Bei Kollision mit bestehenden Elementen vergibt die App Suffixe (`_2`, `_3`, …). |
| `type` | string | Siehe Abschnitt 3: `"card"` \| `"text"` \| `"arrow"` \| `"mana"`. |
| `name` | string | Siehe Abschnitt 4 (typspezifisch): Kartenname, Textinhalt oder Anzeigename. |
| `start_time` | number | Einblenden in **Sekunden** (z. B. `0`, `2`, `3.5`). |
| `end_time` | number | Ausblenden in **Sekunden**. Muss **> start_time** sein. Typisch 0–45. |
| `layout_position` | string | Semantische Position: siehe Abschnitt 3. |

### 2.2 Optionale Felder

| Feld | Typ | Gültig für | Beschreibung |
|------|-----|------------|--------------|
| `animation` | string | alle | Siehe Abschnitt 3. Default: Karten `"slide_in_right"`, sonst `"fade"`. |
| `target_id` | string | arrow | ID des Zielelements (semantisch; Platzierung bleibt grob). |
| `mana` | string | **nur mana** | **Pflicht bei type "mana".** Symbolfolge: `W`, `U`, `B`, `R`, `G`, `C`, Ziffern `0–9`. Beispiele: `"U"`, `"UUU"`, `"WUBRG"`, `"2U"`, `"CC"`. |

### 2.3 Geplante / zukünftige Felder (noch nicht im Interpreter)

| Feld | Typ | Zweck |
|------|-----|--------|
| `text_color` | string | Hex-Farbe für Text, z. B. `"#FFFFFF"`, `"#FF0000"`. Wenn vorhanden, kann der Interpreter die Textfarbe setzen. |

---

## 3. Erlaubte Werte (Enums)

### 3.1 type

- `"card"` – MTG-Karte (Name = exakter Scryfall-Kartenname).
- `"text"` – Text (name = anzuzeigender Inhalt).
- `"arrow"` – Pfeil (name = Anzeigename, optional `target_id`).
- `"mana"` – Mana-Symbole (name = Anzeigename, **mana** = Symbolfolge).

### 3.2 layout_position

- `"left"` – links, vertikal zentriert.
- `"center"` – mittig (Standard).
- `"right"` – rechts, vertikal zentriert.
- `"top"` – oben, horizontal zentriert.
- `"bottom"` – unten, horizontal zentriert.

Die App mappt diese auf ungefähre Pixel (z. B. Ränder 50/80 px, Rest zentriert). Nutzer können im Canvas nachziehen.

### 3.3 animation

- `"fade"`
- `"slide_in_left"`
- `"slide_in_right"`
- `"slide_in_top"`
- `"slide_in_bottom"`
- `"zoom_to_text"` – nur für **card** sinnvoll (M15-Textbox-Zoom).

---

## 4. Typspezifische Regeln

### card

- **name:** Exakt der **englische Kartentitel** wie auf Scryfall (z. B. `"Kinnan, Bonder Prodigy"`, `"Lotus Field"`). Die App ruft `fetch_card(name)` und lädt das PNG.
- **animation:** Typisch `"slide_in_right"` oder `"fade"`; `"zoom_to_text"` nur für Karten.

### text

- **name:** Der **Textinhalt**, der im Video erscheint (transparenter Hintergrund, aktuell weiße Schrift; zukünftig optional `text_color`).
- **animation:** Üblich `"fade"`; Position z. B. `"top"` für Titel, `"bottom"` für Untertitel.

### arrow

- **name:** Kurzer Anzeigename (z. B. `"Pfeil"`, `"Arrow to Lotus"`).
- **target_id:** Optional; ID des Elements, auf das der Pfeil sich bezieht.
- **animation:** Üblich `"fade"`.

### mana

- **name:** Anzeigename in der Timeline (z. B. `"Kosten 3U"`).
- **mana:** **Pflicht.** Nur Zeichen `WUBRGC` und Ziffern `0–9`, z. B. `"U"`, `"UUU"`, `"WUBRG"`, `"2U"`, `"CC"`. Die App rendert **echte Mana-Symbole** (Bilder), keinen Fließtext. Nie Mana als `type "text"` ausgeben.

---

## 5. Visuell ansprechendes Ergebnis (Richtlinien fürs LLM)

- **Karten:** Nicht alle in eine Ecke. Sinnvoll verteilen: z. B. Kommander **left**, anderes **center** / **right**.
- **Texte:** Nur wo inhaltlich passend (Titel **top**, Erklärungen **bottom**); sparsam.
- **Mana:** Immer `type "mana"` + Feld **mana**; typisch **center** oder **bottom**.
- **Pfeile:** Nur bei klarer Richtung/Abhängigkeit; **target_id** setzen.
- **Zeiten:** Elemente nacheinander einblenden, nicht alles gleichzeitig; Überlappungen kurz halten.

---

## 6. Technik (App-Seite, für Erweiterungen)

- **Parser:** [ai_interpreter.py](ai_interpreter.py) – `parse_ai_matrix(json_string, existing_keys, canvas_w, canvas_h)`.
- **existing_keys:** `list(st.session_state.cards.keys())` – verhindert Überschreiben bei mehrfachem Import (IDs werden bei Kollision mit Suffix versehen).
- **canvas_w / canvas_h:** Aktuell 810 × 1440 (Display-Canvas). Werte kommen aus [app.py](app.py) (CANVAS_DISP_W/H).
- **Erzeugte Keys pro Element:** `name`, `image` (PIL RGBA), `x`, `y`, `width`, `height`, `start_time`, `end_time`, `animation`, `highlight`, `color`, `type`, `rotation`, `hidden`; bei card zusätzlich `oracle_text`, bei text `text_content`, `text_color`, `text_font_size`, `text_font_path`, bei arrow `arrow_direction`, `arrow_curved`, `arrow_color`, `arrow_mirrored`, ggf. `target_id`, bei mana nur die Basis-Keys.

---

## 7. Beispiele (Sprache → JSON)

### Beispiel 1: Karte + Text

**Sprache:** „Kinnan links ab 2s, Slide-in von rechts. Darüber Text ‚Doppeltes Mana‘ von 3 bis 8.“

```json
[
  { "id": "kinnan", "type": "card", "name": "Kinnan, Bonder Prodigy", "start_time": 2, "end_time": 12, "layout_position": "left", "animation": "slide_in_right" },
  { "id": "text_buff", "type": "text", "name": "Doppeltes Mana", "start_time": 3, "end_time": 8, "layout_position": "top", "animation": "fade" }
]
```

### Beispiel 2: Karte + Pfeil + Text

**Sprache:** „Lotus Field bei 0s Mitte. Bei 1s Pfeil auf Lotus Field. Bei 1,5s unten: Opfere 3 Länder, bekomme 3 Mana.“

```json
[
  { "id": "lotus_field", "type": "card", "name": "Lotus Field", "start_time": 0, "end_time": 10, "layout_position": "center", "animation": "slide_in_right" },
  { "id": "arrow_lotus", "type": "arrow", "name": "Arrow to Lotus", "start_time": 1, "end_time": 6, "layout_position": "center", "animation": "fade", "target_id": "lotus_field" },
  { "id": "text_explain", "type": "text", "name": "Opfere 3 Länder, bekomme 3 Mana", "start_time": 1.5, "end_time": 7, "layout_position": "bottom", "animation": "fade" }
]
```

### Beispiel 3: Mana-Symbole

**Sprache:** „Bei 2s zeige drei blaues Mana in der Mitte, von 2 bis 8 Sekunden.“

```json
[
  { "id": "mana_cost", "type": "mana", "name": "Kosten 3U", "mana": "UUU", "start_time": 2, "end_time": 8, "layout_position": "center", "animation": "fade" }
]
```

---

## 8. Kurz-Checkliste fürs LLM

- Ausgabe **nur** ein gültiges JSON-Array, keine Markdown-Blöcke oder Erklärungen drumherum.
- **id:** eindeutig, nur `[a-zA-Z0-9_-]`.
- **Kartennamen:** exakt wie Scryfall (englisch).
- **Zeiten:** Sekunden, `end_time` > `start_time`, typisch 0–45.
- **Mana:** immer `type "mana"` + Feld **mana** (z. B. `"UUU"`), nie als Text.
- **layout_position** und **animation** nur aus den erlaubten Listen (Abschnitt 3).
- Bei Unklarheit: sinnvolle Defaults (z. B. `center`, `fade`), keine Pflichtfelder weglassen.

---

*Stand: Projekt „ComboTool 2“. Bei Schema-Erweiterungen (z. B. text_color) zuerst dieses Dokument und [ai_interpreter.py](ai_interpreter.py) anpassen, danach den System-Prompt für Gemini aktualisieren.*

# KI-Aufgaben (Entwürfe mit Belegen)

Drei Aufgaben, alle als `POST /v1/projects/{id}/tasks/<aufgabe>`. Das Ergebnis ist immer ein **Entwurf** (`draft: true`): ein Mensch übernimmt, ändert oder verwirft. Das Modell entscheidet nichts, vergibt keine Punkte und sieht keine Preise.

| Aufgabe | Auftrag | Ergebnis |
|---|---|---|
| `derive_requirements` | optional `focus` (Thema), `document_ids`, `mode` | Vorschläge für Anforderungen: Text, Kategorie, `muss`/`soll`/`kann`, Belege |
| `check_requirements` | `requirements: [{ref, text}]` (höchstens 30) | je Anforderung: `belegt`, `widerspruch` oder `unbelegt`, mit Belegen |
| `draft_section` | `title`, optional `purpose` | Entwurfssätze, jeder mit Beleg; ohne gültigen Beleg «unbelegt» |

## So wird jede Aussage geprüft
1. Das Modell sieht nur Anker (nummerierte Textstellen) der **neuesten importierten Version** der geeigneten Dokumente. Offerten und Fragen sind keine Quelle.
2. Jede Aussage nennt Anker-Kennung und ein **wörtliches** Zitat. Der Validator (ohne Modell, nicht abschaltbar) prüft: Anker existiert, wurde dem Modell gezeigt, Zitat steht wörtlich im Anker, Zahlen der Aussage stehen im Zitat.
3. Was die Prüfung nicht besteht: beim **Ableiten** wird es nicht angezeigt (nur gezählt: `dropped`, `issue_counts`); beim **Prüfen** wird das Urteil zu `unbelegt`; beim **Entwerfen** bleibt der Satz sichtbar, ohne Beleg, mit Hinweis «von Hand prüfen».
4. `confidence` ist eine Regel, keine Wahrscheinlichkeit: zwei verschiedene Fundstellen = `hoch`, eine = `mittel`, keine = `niedrig`.
5. Das Ergebnis lässt sich unverändert an `POST /v1/projects/{id}/protocol` übergeben (`evidence` und `allowed_anchor_ids`) und ergibt das Nachweisprotokoll mit Seitenbild.

Erfindet das Modell eine Anker-Kennung oder nennt es einen Anker, den es nicht sehen durfte, wird die Aussage verworfen und im Audit unter `hart` gezählt. Der Audit-Eintrag «aufgabe ausgefuehrt» enthält nur Zahlen, Modus und Prompt-Version.

## Modus
- `gesamt`: alle Quellen auf einmal ans Modell (bis `long_context_chars`). Braucht keinen Index.
- `fenster` (nur Ableiten): grosse Bestände in Fenster geteilt, ein Modellaufruf je Fenster (höchstens `max_windows`, sonst 413).
- `suche`: gezielte Treffer (Wortstämme und Vektoren, `top_k`), je Anforderung ein Aufruf. Braucht PostgreSQL mit Index (M2a). Fehlt er: 501 `kein_index`.
- `auto` (Standard): `gesamt`, wenn es passt, sonst `fenster` (Ableiten) oder `suche`.

## Datenklasse
Vor jedem Aufruf wird die Datenklasse **aller** beteiligten Dokumente gegen `SPE_MAX_CLASS` geprüft; ein Dokument darüber lässt die ganze Aufgabe mit 403 `datenklasse` scheitern (Audit «aufgabe abgelehnt»). Der Wert ist Konfiguration (`.env`), keine Entscheidung des Codes.

## Anpassen («Customizing»)
Ohne Codeänderung, über die Profil-Datei (`SPE_PROFILE_FILE`, JSON, Vorlage `profiles/beispiel.json`):

| Feld | Bedeutung |
|---|---|
| `long_context_chars` | bis zu dieser Textmenge bekommt das Modell alle Quellen auf einmal |
| `top_k`, `max_windows`, `max_requirements`, `max_items` | Grenzen |
| `thinking` | Denkmodus des Modells (`true`/`false`/`null` = Servervorgabe) |
| `categories` | Kategorien für abgeleitete Anforderungen |
| `source_kinds` | welche Dokumentarten als Quelle dienen |
| `extra_instructions` | je Aufgabe ein Zusatz zur Anweisung (Terminologie, Stil; höchstens 1500 Zeichen) |

Unbekannte Felder werden abgelehnt. Die Datei enthält weder Geheimnisse noch Projektdaten.

## Messen
`python scripts/check_tasks.py` führt die drei Aufgaben mit erfundenen Unterlagen gegen das echte Modell aus (Umgebung wie bei `check_models.py`) und gibt nur Zahlen aus: Ergebnisse, Verworfene, angeschlagene Prüfungen. Viele verworfene Vorschläge bedeuten: Anweisung oder Fenstergrösse anpassen (`extra_instructions`, `long_context_chars`), nicht die Prüfung lockern.

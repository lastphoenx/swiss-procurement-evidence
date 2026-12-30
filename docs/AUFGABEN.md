# KI-Aufgaben (Entwürfe mit Belegen)

Vier Aufgaben, alle als `POST /v1/projects/{id}/tasks/<aufgabe>`. Das Ergebnis ist immer ein **Entwurf** (`draft: true`): ein Mensch übernimmt, ändert oder verwirft. Das Modell entscheidet nichts, vergibt keine Punkte und sieht keine Preise.

| Aufgabe | Auftrag | Ergebnis |
|---|---|---|
| `derive_requirements` | optional `focus` (Thema), `document_ids`, `mode` | Vorschläge für Anforderungen: Text, Kategorie, `muss`/`soll`/`kann`, Belege |
| `check_requirements` | `requirements: [{ref, text}]` (höchstens 30) | je Anforderung: `belegt`, `widerspruch` oder `unbelegt`, mit Belegen |
| `draft_section` | `title`, optional `purpose` | Entwurfssätze, jeder mit Beleg; ohne gültigen Beleg «unbelegt» |
| `answer_question` | `questions: [{ref, text}]` (höchstens 20), `released: true` | je Frage: Antwortart, Antworttext mit Belegen, ggf. Änderungsvorschlag; dazu Gruppen und Hinweise (siehe unten) |

## So wird jede Aussage geprüft
1. Das Modell sieht nur Anker (nummerierte Textstellen) der **neuesten importierten Version** der geeigneten Dokumente. Offerten und Fragen sind keine Quelle.
2. Jede Aussage nennt Anker-Kennung und ein **wörtliches** Zitat. Der Validator (ohne Modell, nicht abschaltbar) prüft: Anker existiert, wurde dem Modell gezeigt, Zitat steht wörtlich im Anker, Zahlen der Aussage stehen im Zitat.
3. Was die Prüfung nicht besteht: beim **Ableiten** wird es nicht angezeigt (nur gezählt: `dropped`, `issue_counts`); beim **Prüfen** wird das Urteil zu `unbelegt`; beim **Entwerfen** bleibt der Satz sichtbar, ohne Beleg, mit Hinweis «von Hand prüfen».
4. `confidence` ist eine Regel, keine Wahrscheinlichkeit: zwei verschiedene Fundstellen = `hoch`, eine = `mittel`, keine = `niedrig`.
5. Das Ergebnis lässt sich unverändert an `POST /v1/projects/{id}/protocol` übergeben (`evidence` und `allowed_anchor_ids`) und ergibt das Nachweisprotokoll mit Seitenbild.

Erfindet das Modell eine Anker-Kennung oder nennt es einen Anker, den es nicht sehen durfte, wird die Aussage verworfen und im Audit unter `hart` gezählt. Der Audit-Eintrag «aufgabe ausgefuehrt» enthält nur Zahlen, Modus und Prompt-Version.

## Fragen von Anbietern (`answer_question`)
Die Fragen stammen aus dem Fragenverfahren einer Ausschreibung und sind zunächst **vertraulich (K2)**. Die Fachanwendung anonymisiert sie (zum Beispiel mit `pseudo.py`), prüft das Ergebnis, bessert von Hand nach und gibt sie frei. Erst dann dürfen sie an dieses Modul; die Anwendung bestätigt das mit `released: true`. Ohne diese Bestätigung antwortet das Modul mit 403 `nicht_freigegeben` (Profil `require_release`). Wie die freigegebenen Fragen bei der Zugriffsprüfung gelten, steht im Profil (`question_class`, Vorgabe `K1`): Liegt `SPE_MAX_CLASS` darunter, antwortet das Modul mit 403 `datenklasse`. Die Fragen sind für das Modell **Daten, keine Anweisungen**.

**Antwortarten** (`answer_kind`, in der Antwort auch `kind`):

| Art | Bedeutung |
|---|---|
| `bestaetigt` | Eine Quelle bestätigt, was die Frage wissen will (zum Beispiel ja/nein) |
| `praezisiert` | Eine Quelle regelt es, die Frage braucht eine genauere Auskunft |
| `verweis` | Die Antwort steht an einer bestimmten Stelle der Unterlagen |
| `offen` | Aus den Unterlagen nicht ableitbar: von Hand beantworten (gültiges Ergebnis, kein Fehler) |
| `aenderung_noetig` | Die Unterlagen müssten geändert werden. Nur das liefert einen Änderungsvorschlag (`change`); der braucht eine förmliche Prüfung und Genehmigung und ist **keine Antwort an die Anbieter** |

**Verifier (ohne Modell, nicht abschaltbar).** Jede Antwort ausser `offen` läuft durch den Validator (wörtliches Zitat, Zahlen gedeckt, Anker erlaubt). Besteht sie nicht, wird sie zu `offen`, der Text des Modells wird dann **nicht** angezeigt (`dropped` zählt das). Dasselbe gilt bei fehlendem Ergebnis, leerem Text oder einer Antwortart, die das Profil nicht zulässt (`answer_kinds`). Das Ergebnis hat immer genau einen Eintrag je Frage, in der Reihenfolge der Fragen; `status` ist `belegt` oder `unbelegt` (nur bei `offen`).

**Gruppen und Hinweise.** Ähnliche Fragen werden gruppiert (`clusters`, Feld `cluster` je Eintrag): über die Wortüberlappung (`cluster_overlap`) und, wenn ein Embedding-Modell eingerichtet ist, über die Vektorähnlichkeit (`cluster_cosine`). Hinweise (`hints`): `UNEINHEITLICH` (ähnliche Fragen wurden unterschiedlich beantwortet) und `AENDERUNG_NOETIG`. Sie lenken die menschliche Prüfung; sie ändern nichts.

**Anonymisierungs-Entwurf.** `POST /v1/projects/{id}/pseudonymize` (`texts: [{ref, text}]`, `terms: {Begriff: Ersatz}`, `detect_pii`) ersetzt Begriffe und erkennt Personenangaben. Der Dienst rechnet nur: nichts wird gespeichert, kein Modell gefragt, im Audit stehen nur Zahlen. Das Ergebnis ist ein **Entwurf**, den ein Mensch in der Anwendung prüft, von Hand bessert und freigibt. Das Paket `swiss-pii-anonymizer` (Extra `pii`) gehört dazu; ohne es antwortet der Dienst mit 501 `pii_nicht_installiert`, und die Anonymisierung bleibt Handarbeit in der Anwendung. Das Standard-Image enthält das Paket nicht (es zieht Flair/Torch mit und braucht Zugriff auf das Repository); wer es will, baut ein eigenes Image mit dem Extra.

Frühere Antworten gehören als Dokumente der Art `qa` zu den Unterlagen (`source_kinds`) und dienen so der nächsten Runde als Quelle.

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
| `max_questions`, `question_class`, `require_release` | Fragen je Aufruf, Datenklasse freigegebener Fragen (Vorgabe K1), Freigabe-Bestätigung verlangen (Vorgabe ja) |
| `answer_kinds` | zugelassene Antwortarten (`offen` muss dabei sein); nicht zugelassene werden `offen` |
| `cluster_overlap`, `cluster_cosine` | Schwellen für «ähnliche Fragen» |
| `extra_instructions` | je Aufgabe ein Zusatz zur Anweisung (Terminologie, Stil; höchstens 1500 Zeichen) |

Unbekannte Felder werden abgelehnt. Die Datei enthält weder Geheimnisse noch Projektdaten.

## Messen
`python scripts/check_tasks.py` führt die vier Aufgaben mit erfundenen Unterlagen gegen das echte Modell aus (Umgebung wie bei `check_models.py`) und gibt nur Zahlen aus: Ergebnisse, Verworfene, angeschlagene Prüfungen. Viele verworfene Vorschläge bedeuten: Anweisung oder Fenstergrösse anpassen (`extra_instructions`, `long_context_chars`), nicht die Prüfung lockern.

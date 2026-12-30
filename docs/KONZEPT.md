# Konzept swiss-procurement-evidence

Stand: Entwurf 0.1. Grundlage: Fachkonzept «AI Procurement Evaluation & Evidence System» (Beschaffung, Offerten, Fragerunde) und die Entscheide der Projektleitung. Dieses Dokument enthält nur erfundene Beispiele.

## 1. Zweck und Abgrenzung

Das Modul liefert **belegte Vorschläge** für Beschaffungsunterlagen: Anforderungen ableiten und prüfen, Kapitel entwerfen, Lieferantenfragen beantworten, später Offerten gegen Kriterien prüfen. Es ersetzt **keine** Fachanwendung.

| Im Modul | In der Fachanwendung (pm-hub) |
|---|---|
| Dokumente, Quellanker, Suchindex, Embeddings | Projekte, Anforderungen, Kriterien, Punkte, Rangliste |
| Prompts, Schemas, Validatoren, Gateway | Benutzer, Rollen, Rechte, Freigaben, Einstellungen |
| Läufe, Belege, Audit-Einträge | Oberfläche, Exporte, Standardtexte |
| Pseudonymisierung (mit Namensliste der Anwendung) | Übersetzungstabelle Lieferant ↔ Pseudonym |

Die KI **vergibt keine Punkte** und entscheidet nichts. Eignung, Muss-Prüfungen und Zuschlagspunkte bleiben bei den Menschen und der deterministischen Bewertungsengine der Anwendung. Die Konfidenz fliesst nie in Punkte ein.

## 2. Rechts- und Datenrahmen

- **Datenschutz:** IDG Basel-Stadt. **Vergaberecht:** IVöB BS, subsidiär BöB (Bund). Fristen, Fragerunde und Aufbewahrung sind **Konfigurationsprofil**, nicht Code; die Werte bestätigt die Beschaffungskoordinationsstelle. Das Fachkonzept zitiert BöB, DSG und VöB des Bundes: diese Verweise sind für Basel zu übersetzen und nicht geprüft.
- **Datenklassen** K0 öffentlich, K1 intern, K2 vertraulich, K3 geheim. Jedes Dokument trägt eine Klasse. `policy.py` prüft vor jedem Modellaufruf, ob das Modell sie sehen darf (`SPE_MAX_CLASS`). K3 geht nie an ein Modell.
- **Lokale Modelle:** Alles läuft auf eigener Infrastruktur. Aufrufe gehen nur an Hosts der Allowlist. Damit ist auch K2-Material (Offerten, Lieferantenfragen) für das lokale Modell vertretbar, **unter diesen Bedingungen**: Pseudonymisierung, keine Preise im Prompt, kein Prompt-Logging am Modellserver, schriftliche Freigabe von Datenschutz und IS.
- **Pseudonymisierung ist Schutzmassnahme, keine Anonymisierung.** Es bleiben Personendaten.
- **Fluss:** Die Anwendung liefert pro Projekt die Namensliste (alle Schreibweisen, Domains, Produktnamen) → `swiss-pii-anonymizer` ersetzt Firmen durch «Lieferant 1, 2, …» und Personen durch Platzhalter → gespeichert wird nur der pseudonymisierte Text → die Übersetzungstabelle bleibt in der Anwendung.
- **Preise** gehen nie an ein Modell. Preispunkte rechnet die Bewertungsengine der Anwendung aus strukturierten Daten.
- **Prompt-Injection:** Dokumenttext ist Daten, nie Anweisung. Kein Werkzeugzugriff für Modelle, strenge Schemas, unbekannte Felder werden abgelehnt.

## 3. Architektur

Modularer Monolith: ein Dienst, eine eigene PostgreSQL-Datenbank, ein Worker-Prozess. Er sieht die Datenbank der Anwendung nie. Die Anwendung ruft ihn per REST mit Dienst-Token.

```
Anwendung ──REST /v1──► API ──► Jobtabelle ──► Worker
                                                 │ 1 Suche   (Volltext + Vektoren + RRF, Projektfilter)
                                                 │ 2 Analyse (Gateway → Modell, JSON-Schema)
                                                 │ 3 Prüfung (Validator ohne Modell, Verifier-Aufruf)
                                                 ▼
                                   Entwurf + Belege + Audit-Eintrag  ──► Anwendung (Mensch gibt frei)
```

### Schlanker Stack (entschieden)

| Baustein | Entscheid |
|---|---|
| Daten | PostgreSQL (eigene Datenbank), pgvector, **kein Neo4j** (Beziehungen als SQL-Kanten, rekursive Abfrage, erst bei Bedarf) |
| Suche | Postgres-Volltext (`german`) + `pg_trgm` für IDs und Zahlen + Vektoren ohne Index (exakte Suche reicht bei einigen tausend Blöcken) + Rank-Fusion (RRF); Reranker erst bei messbarer Lücke |
| Embeddings | Qwen3-Embedding-4B oder harrier-oss-v1-0.6b; Wahl nach eigener Messung. Dimension kürzen (pgvector-Index nur bis 2000, hier ohnehin kein Index) |
| Modell | Qwen3.8-Flash-Next-FP8, OpenAI-kompatibel (`/v1`), JSON-Schema-Ausgabe |
| Parser | `python-docx`, `openpyxl`, `pypdfium2` (PDF mit Textschicht). **Kein PyMuPDF** (AGPL). Docling/OCR nur als optionales Extra, wenn Scans nötig werden |
| Zugriffsschutz | Projektfilter in **einer** Datenzugriffsschicht, Negativtests auf Datenlecks. Kein Row-Level-Security im Pilot (nachrüstbar) |
| Audit | Tabelle mit Hashes und Metadaten. **Keine Hashkette, kein WORM** |
| Löschen | Verschlüsselung der Inhalte pro Projekt, Schlüssel löschen = Inhalt unlesbar. Das Audit enthält keine Inhalte und bleibt gültig. Aufbewahrungsfrist vor Löschung beachten |
| Warteschlange | Jobtabelle in Postgres, Idempotenz-Schlüssel, Abfrage über `GET /v1/runs/{id}` |
| Konfidenz | Stufen hoch/mittel/niedrig aus prüfbaren Merkmalen, **keine Prozentzahl** bis zur Kalibrierung mit genug Labels |
| Messung | eigene kleine Auswertung (pytest + Gold-Dateien als JSON); RAGAS/ARES/Langfuse nicht im Pilot |
| Graph, Kalibrierung, Reranker, RLS, OCR | später, nur wenn die Messung einen Mehrwert zeigt |

### Modelle (nachgeschlagen, Stand 28.12.2026)

- **Qwen3-Embedding-4B:** Kontext 32k, Embedding-Dimension bis 2560 (frei wählbar 32 bis 2560), über 100 Sprachen ([Modellkarte](https://huggingface.co/Qwen/Qwen3-Embedding-4B)).
- **harrier-oss-v1-0.6b:** Microsoft, mehrsprachig (94+), 1024 Dimensionen, Kontext 32768, Decoder-Modell mit Last-Token-Pooling, Multilingual MTEB v2 69.0 laut Hersteller ([Modellkarte](https://huggingface.co/microsoft/harrier-oss-v1-0.6b/tree/main)).
- **Qwen3.8-Flash-Next-FP8:** Kontext nativ 262144 Tokens, mit YaRN bis 1 Mio. Der tatsächlich nutzbare Wert hängt von der Serverkonfiguration und vom GPU-Speicher ab: `scripts/check_models.py` fragt ihn beim Server ab (`max_model_len`).

Folgerung: Ein Pflichtenheft von einigen Dutzend Seiten passt bei 262k Tokens **ganz in den Kontext**. Für Q&A und Prüfaufgaben wird deshalb zuerst der Long-Context-Weg gemessen (ganze Unterlagen, kapitelweise, Originalreihenfolge), die Suche kommt für grosse Korpora und zur Eingrenzung hinzu. Der Entscheid fällt nach Messung, nicht nach Gefühl.

## 4. Aufgaben (Tasks)

| Task | Eingabe (nur K0 bzw. pseudonymisiert) | Ausgabe | Freigabe |
|---|---|---|---|
| `derive_requirements` | Idee, Ziele, Beschrieb | Anforderungsentwürfe, atomar, mit Typ (muss/soll), je mit Quellstelle im Eingabetext | Mensch übernimmt einzeln |
| `check_requirements` | Anforderungen | Befunde: nicht atomar, nicht prüfbar, mehrdeutig, Dublette, widersprüchlich | Mensch entscheidet |
| `draft_section` | Kapitel-Vorgabe, freigegebene Fakten | Kapitelentwurf, jede Aussage mit Beleg oder als «offen» markiert | Mensch überarbeitet |
| `answer_question` | pseudonymisierte Frage, Baseline | Teilfragen, Antwort mit Belegen, **AnswerKind** | Fach- und ggf. Rechtsfreigabe |
| `assess_offer` (später) | pseudonymisierte Offerte, ein Kriterium | Claims mit Status und Belegen; nie Punkte | Fachprüfung |

**AnswerKind** bei Fragen: `bestaetigt` (ja/nein), `praezisiert` (bestehende Anforderung), `verweis` (auf Unterlage), `offen` (nicht ableitbar), `aenderung_noetig` (nur das führt zu einem Änderungsvorschlag, der formell geprüft und genehmigt werden muss). Nicht jede Antwort ist eine neue Anforderung.

Allgemein: «Nicht belegt» ist nicht «nicht erfüllt». Fehlt Evidenz, lautet der Status `insufficient`.

## 5. Validator (M0, fertig)

Für jede Aussage: Anker existiert (sonst `UNKNOWN_ANCHOR`, hart), Anker gehört zum Auftrag (`UNAUTHORIZED_ANCHOR`, hart), Zitat steht nach Normalisierung wörtlich im Anker (`QUOTE_NOT_FOUND`), Zahlen der Aussage stehen im stützenden Zitat (`NUMBER_MISMATCH`), «supported» hat mindestens einen stützenden Beleg (`NO_SUPPORTING_EVIDENCE`). Harte Fehler blockieren die Anzeige des Ergebnisses.

## 6. REST-API v1

| Methode | Pfad | M0 |
|---|---|---|
| GET | `/v1/health` | ja |
| POST | `/v1/validate` | ja (zustandslos) |
| POST | `/v1/projects` (idempotent über `external_ref`, optional `retain_until`) | M1 |
| POST | `/v1/projects/{id}/documents` (multipart: `meta` als JSON, optional `file`; oder `meta.sections`) | M1 |
| GET | `/v1/projects/{id}/documents` | M1 |
| GET | `/v1/projects/{id}/anchors/{anchor_id}` | M1 |
| GET | `/v1/projects/{id}/versions/{version_id}/anchors?offset&limit` | M1 |
| POST | `/v1/projects/{id}/validate` (gegen gespeicherte Anker; fremde Anker sind «unbekannt») | M1 |
| DELETE | `/v1/projects/{id}` (Schlüssel, Dateien, Inhalte löschen; vor `retain_until` nur mit `?freigabe=true`) | M1 |
| POST | `/v1/projects/{id}/tasks` (mit Idempotenz-Schlüssel) | M2/M3 |
| GET | `/v1/runs/{id}` | M2/M3 |

Anker-Pfade liegen unter dem Projekt (Abweichung vom ersten Entwurf `/v1/anchors/{id}`): so kann eine Anker-Kennung eines anderen Projekts nie aufgelöst werden. Fehler: `{"code", "message"}` mit 401, 403 (Datenklasse), 404, 409 (Aufbewahrung), 410 (gelöscht), 413, 422, 501 (Pseudonymisierung nicht installiert).

Authentifizierung: Dienst-Token (Bearer). Rechte der Benutzer prüft die Anwendung; das Modul prüft Projekt und Datenklasse. Schema-Version in jeder Antwort; unbekannte Felder werden abgelehnt.

## 7. Versionierung und Einbindung

Die Anwendung installiert das Modul **gepinnt auf einen Tag** (`@v0.1.0`), nie «neueste Version»: Eine Bewertung muss reproduzierbar sein, und während eines Verfahrens gilt ein Änderungsstopp. Ein Update ist eine bewusste Zeile im Patch mit Regressionstest. Jeder Audit-Eintrag nennt Modul-, Schema- und Prompt-Version sowie Modell-IDs.

## 8. Qualität und Abnahme

Zielwerte des Fachkonzepts als Vorschläge, nicht als Zusagen: Evidence-Recall@15 ≥ 90 %, Zitatpräzision ≥ 95 %, 100 % auflösbare IDs, Macro-F1 ≥ 0,85 bei Kriterienstatus, 0 Datenlecks zwischen Projekten, kein unerkannter kritischer Fehler. Aufbau: synthetische Fälle mit Gold-Dateien (zwei unabhängige Labels, Differenzen geklärt), Train/Test getrennt nach Fall. Messbasis für die Wahl zwischen Long Context, Volltext, Vektoren, Hybrid und Embedding-Modell. Kritische Fehler führen unabhängig vom Mittelwert zu No-Go.

## 9. Meilensteine

| | Inhalt | Daten |
|---|---|---|
| **M0** | Repo, Vertrag, Validator, Gateway, Attrappe, Audit-Eintrag, Prüfskript | synthetisch |
| **M1** (fertig, v0.2.0) | Datenbank, Import mit Ankern (DOCX, XLSX, PDF), Pseudonymisierung, Projektschlüssel, Löschen | K0 |
| **M2a** (fertig, v0.3.0) | Suche (deutsche Wortstämme, Vektoren, RRF) mit Index je Anker, eigener Datenbank-Container, Beweisbild und Nachweisprotokoll (HTML, Word) | K0 |
| **M2b-1** (fertig, v0.4.0) | Long-Context-Weg; Aufgaben `derive_requirements`, `check_requirements`, `draft_section`; Profil-Datei | K0 |
| **M3a** (fertig, v0.5.0) | `answer_question` mit Antwortart, Verifier, Gruppen ähnlicher Fragen, Hinweisen; Freigabe der anonymisierten Fragen | freigegebene Fragen (Klasse per Profil) |
| M3b | Anbindung in der Fachanwendung: Fragen aus der simap-Excel-Datei, Anonymisierung, Freigabe, Entscheid | K2 → anonymisiert |
| M4 | Messung mit Gold-Dateien, Bericht, Entscheid über Reranker und Graph | synthetisch |
| später | `assess_offer`, Kalibrierung, Graph | nach Freigabe Datenschutz/IS |

## 10. Entscheide und offene Punkte

Entschieden: eigenes Repo, privat bis zur Klärung, Apache-2.0, nur synthetische Inhalte; Prompts, Schemas, Validatoren und Gateway im Modul, Daten und Freigaben in pm-hub; eigene Datenbank; PostgreSQL + pgvector statt Neo4j; kein WORM, keine Hashkette; Pseudonymisierung inklusive Firmennamen (Ergänzung in swiss-pii-anonymizer).

Offen: (1) Klärung der Veröffentlichung mit dem Arbeitgeber; (2) schriftliche Freigabe Datenschutz/IS für Offerten und Fragen; (3) Werte des Rechtsprofils (IVöB BS) von der Beschaffungskoordinationsstelle; (4) nutzbare Kontextlänge des Modellservers; (5) Wahl des Embedding-Modells nach Messung; (6) Aufbewahrungsfrist und Löschkonzept; (7) Namenslisten-Pflege in der Anwendung (wer pflegt Schreibweisen).

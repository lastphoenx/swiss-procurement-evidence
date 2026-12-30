# swiss-procurement-evidence

Belegbare KI-Unterstützung für öffentliche Beschaffungen (Schweiz): Eine KI macht **Vorschläge mit Quellenangabe**, ein technischer Validator prüft **ohne Modell**, ob jedes Zitat wirklich im Original steht, und Menschen geben frei. Die KI vergibt keine Punkte und entscheidet nichts.

Eigenständiges Modul, gedacht für den Einsatz hinter einer Fachanwendung (zuerst pm-hub) über eine versionierte REST-API (`/v1`). Gedacht für **lokale Modelle** (OpenAI-kompatibler Endpunkt); Modell-Aufrufe gehen nur an Hosts einer Allowlist.

Status: **0.5.1, M3b-Modul** (vier KI-Aufgaben mit geprüften Belegen, neu: Fragen von Anbietern beantworten und Anonymisierungs-Entwurf; Anpassung über eine Profil-Datei ohne Code). Stand des Patches: `<Hash>`. Das Konzept steht in [`docs/KONZEPT.md`](docs/KONZEPT.md).

Geprüft am 30.12.2026: Ruff ohne Befund; SQLite 97 grün und 12 übersprungen (11 brauchen PostgreSQL, eines das Modul `swiss-pii-anonymizer`); PostgreSQL 18 mit pgvector 108 grün und 1 übersprungen. Die ausgeschriebenen Zahlen sind alle erreicht. Offen bleiben die vier Prüfstücke aus M2a (`tests/test_validator.py`), die der Patch von M2b-1 nicht nachgeliefert hat.

## Was heute drin ist

| Baustein | Datei |
|---|---|
| Streng typisierter Vertrag (Anchor, Evidence, Claim, AnswerKind, Issue, DataClass) | `schemas.py` |
| Quellanker mit Text-Hash | `anchors.py` |
| Zitat-Validator: wörtlich im Anker? Zahlen gedeckt? Anker erlaubt? | `validator.py` |
| Modell-Gateway (`/chat/completions` mit JSON-Schema, `/embeddings`, Allowlist, Wiederholung) und Attrappe für Tests | `gateway.py` |
| Datenklassen-Richtlinie (K0 bis K3) | `policy.py` |
| Audit-Eintrag je Lauf (nur Hashes und Metadaten, nie Inhalt) | `audit.py` |
| REST: Health, Validierung, Projekte, Dokumente, Anker, Löschen (Dienst-Token) | `app.py`, `server.py` |
| Prüfen vor dem Lesen (Typ, Grösse, Makros, verschlüsselte PDFs, Zip-Bomben) | `quarantine.py` |
| Lesen von DOCX, XLSX, PDF (Textschicht), Text, strukturierten Abschnitten → Anker | `parsers/` |
| Pseudonymisierung vor dem Speichern (Firmenliste, optional Personen) über swiss-pii-anonymizer | `pseudo.py` |
| Verschlüsselung je Projekt (AES-256-GCM, Datenschlüssel vom Hauptschlüssel umhüllt) und Löschen durch Schlüsselvernichtung | `crypto.py`, `store.py`, `vault.py` |
| Datenbank (SQLAlchemy, Alembic-Migrationen 0001 und 0002), eigene PostgreSQL-18-Instanz mit pgvector im eigenen Container | `models.py`, `alembic/`, `compose.yml` |
| Suchindex je Anker: deutsche Wortstämme und Vektoren, nur auf PostgreSQL, beim Löschen mitentfernt | `index.py` |
| Suche: Volltext und Vektoren, zusammengeführt durch Reciprocal Rank Fusion | `search.py` |
| Seitenbild einer Fundstelle (PDF-Seite als PNG, Textstelle gelb markiert) | `render.py` |
| Nachweisprotokoll als HTML oder Word, bei Bedarf erzeugt und nie zwischengespeichert | `protocol.py`, `protocol_html.py`, `protocol_docx.py`, `routes_evidence.py` |
| Sicherung von Datenbank und verschlüsselter Ablage | `scripts/backup.sh` |
| Embedding-Einstellung (Qwen3-Embedding-4B, Anweisung für Fragen, 1024 Dimensionen) | `embedding.py` |
| Prüfskript für die lokalen Modelle (Kontextlänge, Embedding-Dimension, JSON-Schema) | `scripts/check_models.py` |
| Messung der Embedding-Güte: Treffer@1, Treffer@3, MRR, Abstand — je Modell mit und ohne Anweisung, auf Wunsch auf 1024 Dimensionen gekürzt | `scripts/embedding_messung.py` |
| Vier KI-Aufgaben als Entwurf mit geprüften Belegen (Ableiten, Prüfen, Entwerfen, Fragen beantworten), Gesamt-, Fenster- und Such-Modus | `tasks.py`, `sources.py`, `task_results.py`, `routes_tasks.py` |
| Antworten auf Anbieterfragen: Antwortarten, Änderungsvorschlag, Verifier ohne Modell, Gruppen ähnlicher Fragen, Hinweise | `answer_results.py`, `answer_text.py`, `questions.py` |
| Anpassbare Grenzen, Kategorien und Zusatzanweisungen der Aufgaben über eine Profil-Datei | `profile.py`, `profiles/beispiel.json` |
| Messung der Aufgaben gegen das echte Modell, nur erfundene Unterlagen, Ausgabe nur Zahlen | `scripts/check_tasks.py` |

## Installation (gepinnt, nie «neueste Version»)

```bash
pip install "swiss-procurement-evidence @ git+https://github.com/lastphoenx/swiss-procurement-evidence.git@v0.5.1"
pip install "swiss-procurement-evidence[service] @ ..."   # mit REST-Dienst, Datenbank, Dokumentleser
pip install "swiss-procurement-evidence[pii] @ ..."       # zusätzlich Pseudonymisierung
```

Eine Bewertung muss reproduzierbar bleiben. Darum zeigt jede Anwendung auf einen **Tag**, und ein Update ist eine bewusste Änderung mit Regressionstest. Jeder Audit-Eintrag nennt die Modulversion.

## Entwicklung

```bash
pip install -e ".[dev,service]"
pytest && ruff check .
```

Zwei Läufe sind Pflicht: einer auf SQLite (ohne Angabe), einer auf PostgreSQL mit pgvector
(`TEST_DATABASE_URL=postgresql+psycopg://…`, Image `pgvector/pgvector:pg18`) — sonst überspringt die Suche.

## Konfiguration (Umgebungsvariablen, nie im Repository)

Grundeinstellungen stehen in `.env` (Vorlage `.env.example`, keine Geheimnisse), Adresse und Schlüssel in `secrets.env` (Vorlage `secrets.env.example`, ignoriert, `chmod 600`):

```bash
[ -f .env ]        || cp .env.example .env
[ -f secrets.env ] || { cp secrets.env.example secrets.env && chmod 600 secrets.env; }   # Werte nach dem = ausfüllen
set -a; . ./.env; . ./secrets.env; set +a
```

Bestehende Dateien werden nie überschrieben: sie tragen die Werte dieser Installation. Eine fehlende Einstellung wird als einzelne Zeile ergänzt.

`SPE_LLM_URL` (endet auf `/v1`), `SPE_ALLOWED_HOSTS`, `SPE_CHAT_MODEL`, `SPE_EMBED_MODEL`, optional `SPE_LLM_API_KEY`, `SPE_MAX_CLASS` (Standard `K0`).
`python scripts/check_models.py` prüft die Anbindung. Die Adresse wird dabei nicht ausgegeben.
`python scripts/embedding_messung.py` misst die Embedding-Güte (nur Standardbibliothek, kein venv nötig); die Modelle wählt `CHECK_EMBED_MODELS="A,B"`, mit `--details` listet es die falsch beantworteten Fragen.

## Betrieb als Dienst

Der Dienst läuft als eigener Container neben pm-hub, mit eigener Datenbank und eigenem Hauptschlüssel: siehe `docs/BETRIEB.md`.
Zusätzliche Einstellungen: `SPE_SERVICE_TOKEN` (in `secrets.env`), `SPE_DATA_DIR`, `SPE_MASTER_KEY_FILE`, `SPE_MAX_UPLOAD_MB` (Standard 50), `SPE_MAX_STORE_CLASS` (Standard `K2`; `K3` wird nie gespeichert). Das Passwort der Datenbank steht in `.secrets/db.password` (Rechte 644); eine alte Zeile `SPE_DATABASE_URL` in `secrets.env` wird von `compose.yml` überschrieben und kann stehen bleiben.

## Regeln für dieses Repository

**Nur synthetische Beispiele und Tests. Nichts Firmen-, Personen- oder Verfahrensspezifisches**, keine echten Ausschreibungen, Offerten oder Fragen. Siehe `AGENTS.md`.

## Lizenz

Apache License 2.0, siehe `LICENSE`. Bei Weitergabe oder Wiederverwendung ist die Quelle zu nennen (`NOTICE`).

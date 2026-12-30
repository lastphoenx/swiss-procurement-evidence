# Regeln für Entwicklung (Menschen und Agenten)

1. **Nur synthetische Daten.** Beispiele und Tests verwenden erfundene Texte, `example.org`, Rollen statt Personen. Nie echte Ausschreibungen, Offerten, Fragen, Firmen- oder Personennamen, auch nicht «anonymisiert». Das Repository darf öffentlich werden.
2. **Keine Geheimnisse und keine Adressen** im Code oder in Tests: Modell-URL, Schlüssel, Token nur aus der Umgebung. Grundeinstellungen in `.env`, Geheimnisse in `secrets.env` (beide ignoriert, Vorlagen `.env.example` und `secrets.env.example`).
3. **Das Modell entscheidet nichts.** Keine Punkte, kein Zuschlag, kein Versand. Jedes Ergebnis ist ein Entwurf bis zur menschlichen Freigabe. Konfidenz nie als Prozentzahl ohne Kalibrierung.
4. **Jede Aussage braucht einen Beleg oder «insufficient».** Der Validator läuft ohne Modell und ist nicht abschaltbar.
5. **Datenklasse prüfen, bevor etwas an ein Modell geht** (`policy.py`). Modell-Aufrufe nur über das Gateway.
6. **Audit enthält nie Inhalt**, nur Hashes und Metadaten.
7. Dateien höchstens 300 Zeilen, ruff Zeilenlänge 130, pytest muss grün sein. Keine neue Abhängigkeit ohne Grund (schwere Pakete nur als optionales Extra).
8. Versionen werden nur über Tags veröffentlicht; ein Verhaltenswechsel von Prompt, Schema oder Validator erhöht die Version.
9. **Jede Abfrage auf Inhalte filtert nach der Projektkennung** (`docstore.py`, `store.py`). Fremde Kennungen verhalten sich wie «nicht gefunden». Klartext von Inhalten steht nie in Datenbankspalten, Dateien oder im Audit. Einzige Ausnahme sind die abgeleiteten Suchdaten (Wortstämme, Vektoren) in `anchor_index` (`index.py`): sie werden beim Löschen des Projekts mitgelöscht und nur aufgebaut, wenn die Datenklasse es erlaubt.
10. **Tests auf PostgreSQL** brauchen das Image `pgvector/pgvector:pg18` (nicht das gewöhnliche `postgres`), sonst werden die Tests der Suche übersprungen: `TEST_DATABASE_URL=postgresql+psycopg://…`. PostgreSQL-Lauf und SQLite-Lauf sind beide Pflicht. Ausgaben mit `| tail -15` kürzen.
11. **Bilder und Protokolle** zeigen Dokumentinhalt: immer `Cache-Control: no-store`, alle Texte maskieren (`html.escape`), nie an ein Modell senden, nie speichern ausser verschlüsselt.
12. **Rechtliche und organisatorische Werte sind Konfiguration**, nie Code: Datenklassen-Freigabe (`SPE_MAX_CLASS`), Grenzen, Kategorien, Zusatzanweisungen (`profile.py`). Vorschriften und Freigaben ändern sich; ein neuer Wert darf keine Codeänderung brauchen.
13. **KI-Aufgaben** (`tasks.py`) liefern immer einen Entwurf (`draft: true`). Jede Aussage läuft durch den Validator; was ihn nicht besteht, wird nicht als belegt gezeigt. Wer Prompts oder Schemas ändert, erhöht `PROMPT_VERSION` und ergänzt einen Test.

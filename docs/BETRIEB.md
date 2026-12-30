# Betrieb des Dienstes

Der Dienst läuft als Container `evidence` neben pm-hub, mit **eigenem Datenbank-Container** (`db`, PostgreSQL 18 mit pgvector). Er teilt weder Datenbank noch Rolle noch Netz mit pm-hub; erreichbar ist er nur im App-Netz von pm-hub und lokal auf `127.0.0.1:8100`. Er braucht keinen venv und keine Rechte über den Benutzer hinaus. Es gibt nur einen Weg auf den Server: im Repository committen, pushen, auf dem Server pullen.

Der Pfad des Repos ist maschinenverschieden: in der Entwickler-WSL `~/work/swiss-procurement-evidence`, auf dem Server `~/swiss-procurement-evidence`. Ein Befehlsblock gilt darum nur für die Maschine, für die er geschrieben ist, und beginnt jeweils mit dem passenden `cd`.

## 1. Einmalig vorbereiten

1. **Hauptschlüssel** (ausserhalb des Repositories, Rechte 600, getrennt von der Datenbank sichern; vorhanden, wenn schon M1 lief):

   ```bash
   mkdir -p .secrets && chmod 700 .secrets
   [ -f .secrets/master.key ] || python3 scripts/make_master_key.py .secrets/master.key
   ```

   Ohne diese Datei sind alle gespeicherten Inhalte unlesbar (beabsichtigt: so wirkt das Löschen).

2. **Passwort der Datenbank** (Rechte 644, weil der Datenbank-Container als eigener Benutzer liest; geschützt wird die Datei durch den Ordner `.secrets` mit Rechten 700):

   ```bash
   [ -f .secrets/db.password ] || { openssl rand -hex 24 > .secrets/db.password && chmod 644 .secrets/db.password; }
   ```

   Das Passwort steht nur in dieser Datei. Es gehört nicht in `.env`, nicht in `secrets.env`, nicht ins Git und nicht in einen Chat. Den Datenbank-Benutzer `spe` und die Datenbank `spe` legt der Container beim ersten Start selbst an.

3. **Einstellungen** — nur anlegen, nie überschreiben: ein bereits ausgefülltes `.env` oder `secrets.env` enthält die Werte dieser Installation und darf durch ein Kopieren nicht ersetzt werden.

   ```bash
   [ -f .env ]         || cp .env.example .env
   [ -f secrets.env ]  || { cp secrets.env.example secrets.env && chmod 600 secrets.env; }
   ```

   Fehlt eine Einstellung in einer bestehenden Datei, wird **diese eine Zeile** ergänzt oder gesetzt. Vor jedem Ändern von Hand eine Sicherung der beiden Dateien behalten. Inhalt: in `.env` `SPE_UID` und `SPE_GID` (`id -u`, `id -g`) und `SPE_PMHUB_NETWORK`; in `secrets.env` `SPE_SERVICE_TOKEN` (`openssl rand -hex 32`) sowie die Modell-Angaben. **Eine alte Zeile `SPE_DATABASE_URL` in `secrets.env` darf stehen bleiben:** `compose.yml` überschreibt sie, der Einstiegspunkt baut die Adresse aus der Passwort-Datei. Die Zeile `SPE_PMHUB_DB_NETWORK` in `.env` wird nicht mehr gebraucht.

4. **Netz eintragen** (`docker network ls`): `SPE_PMHUB_NETWORK` ist das App-Netz von pm-hub (Server: `ki-hub_hub`, Entwicklerstapel in der WSL: `projektsuite_dev`). Der Dienst hängt nur noch dort und in seinem eigenen internen Netz.

5. **Profil der KI-Aufgaben (optional).** Grenzen, Kategorien und Zusatzanweisungen der KI-Aufgaben sind Konfiguration, nicht Code: `mkdir -p config && cp profiles/beispiel.json config/profil.json`, Werte anpassen und in `.env` `SPE_PROFILE_FILE=/config/profil.json` setzen. Ohne Datei gelten die Standardwerte. Ein Tippfehler in der Datei verhindert den Start mit einer Meldung, die die Datei und das Feld nennt. Einzelheiten: `docs/AUFGABEN.md`.

6. **Suche aktivieren.** Der Aufbau des Index sendet Texte an das Embedding-Modell. `SPE_MAX_CLASS` bleibt auf `K0`, bis Datenschutz und IT-Sicherheit lokale Modelle für Klasse K1 (intern) freigegeben haben; Pflichtenhefte von Projekten sind meist K1. Bis dahin lehnt der Dienst den Aufbau mit «403 datenklasse» ab (im Audit vermerkt). Ohne eingerichtetes Modell (`SPE_LLM_URL` leer) laufen Import, Protokolle und die Bilder trotzdem; Index und Suche melden dann «kein_modell».

## 2. Starten und prüfen

```bash
mkdir -p data config
docker compose up -d --build
for i in $(seq 1 30); do out=$(curl -sf http://127.0.0.1:8100/v1/health) && { echo "nach ${i} Versuch(en): $out"; break; }; sleep 2; done
[ -n "$out" ] || echo "auch nach 60 s keine Antwort"
docker compose ps
```

Die Kontrolle wiederholt sich, weil zuerst die Datenbank bereit sein muss und danach die Wanderung läuft: beim allerersten Start sind 10 bis 20 Sekunden normal. Der Port ist nur lokal (`127.0.0.1`) offen; pm-hub erreicht den Dienst im Docker-Netz unter `http://evidence:8100`. Der Ordner `data/` enthält die verschlüsselten Originale, ist ignoriert und gehört nie ins Git — wohl aber in die Sicherung. **Nie `docker compose down -v` ausführen:** das löscht das Datenbank-Volume `spe_db`.

## 3. Aktualisieren und sichern

`git pull`, dann `docker compose up -d --build`. Migrationen laufen automatisch. Beim Aktualisieren werden `.env` und `secrets.env` nicht angefasst.

Sichern (Datenbank und `data/`; der Hauptschlüssel gehört getrennt dazu):

```bash
./scripts/backup.sh
```

Das Skript legt die Dateien in `backups/` ab (ignoriert, nie ins Git) und bricht ab, wenn der Datenbank-Auszug leer ist. Zurückspielen eines Auszugs in eine leere Datenbank: `gzip -dc backups/spe-db-<Zeitstempel>.sql.gz | docker compose exec -T db psql -U spe -d spe`.

### Umzug aus der gemeinsamen Datenbank von pm-hub (nur einmal, wenn M1 dort schon lief)

Die Projektkennungen, die pm-hub in `evidence_links` gespeichert hat, bleiben gültig, wenn die Daten mitwandern. Der Dienst steht während des Umzugs still.

**Vorher zählen, ob überhaupt etwas mitwandert.** Ohne Dokumente in der alten Datenbank und ohne Zeilen in `evidence_links` von pm-hub entfällt der Umzug; leere Projektzeilen aus früheren Prüfläufen brauchen nicht mit.

```bash
docker exec projektsuite-db-1 psql -U projektsuite -d spe -tAc "select 'dokumente='||count(*) from documents"
docker exec projektsuite-db-1 psql -U projektsuite -d projektsuite -tAc "select 'gemerkt_in_pm_hub='||count(*) from evidence_links"
```

**Zwei Bedingungen vor dem Einspielen.** Die Zieldatenbank muss noch leer sein, und PostgreSQL muss durchgestartet sein: ein Einspielbefehl direkt nach `up -d db` scheitert, weil der Socket erst nach der Initialisierung besteht («No such file or directory»), und eine leere Abfrageantwort darf nicht als «nichts zu tun» gelesen werden. Darum Warteschleife, dann die Abfrage — sie muss `f` liefern:

```bash
docker compose stop evidence
docker compose up -d db
for i in $(seq 1 30); do docker compose exec -T db pg_isready -U spe -d spe >/dev/null 2>&1 && break; sleep 2; done
docker compose exec -T db psql -U spe -d spe -tAc 'select to_regclass($$public.projects$$) is null'
docker exec projektsuite-db-1 pg_dump -U projektsuite -d spe --no-owner > spe-umzug.sql
test "$(wc -c < spe-umzug.sql)" -gt 1000 && docker compose exec -T db psql -U spe -d spe -v ON_ERROR_STOP=1 < spe-umzug.sql
docker compose up -d --build
```

Liefert die Abfrage `t`, hat der Dienst die neue Datenbank beim ersten Start schon gewandert — die Tabellen bestehen dann, die Sicherung lässt sich nicht darüber spielen. Dann `docker compose stop evidence db && docker compose rm -f db && docker volume rm swiss-procurement-evidence_spe_db` und von vorn; solange das Volume keine eigenen Daten trägt, ist das verlustfrei. Mit eigenen Daten in der neuen Datenbank stattdessen nur die Zeilen spielen (`pg_dump --data-only --exclude-table=alembic_version`).

Nach der Kontrolle (Health, ein Projekt im Tab «Belege» abgleichen) die Datei `spe-umzug.sql` löschen (`rm` mit vollem Pfad) und erst dann in der alten Datenbank `DROP DATABASE spe; DROP ROLE spe;` ausführen. Erst wenn der alte Stand weg ist, gibt es nur noch eine Kopie der Daten; vorher eine Sicherung mit `scripts/backup.sh` ziehen.

## 4. Löschen und Aufbewahrung

`DELETE /v1/projects/{id}` vernichtet den Projektschlüssel, löscht Anker, Dokumente und Dateien und lässt nur den Audit-Eintrag (Zahlen, keine Inhalte) bestehen. Vor `retain_until` wird das Löschen mit 409 abgelehnt; mit `?freigabe=true` ist es möglich und wird protokolliert. Die Aufbewahrungsfristen sind eine Konfiguration der Anwendung (zu bestätigen durch die Beschaffungskoordinationsstelle).
Sicherungen enthalten gelöschte Projekte bis zu ihrem eigenen Ablauf, aber nur verschlüsselt; der Hauptschlüssel ändert sich dabei nicht. Wer endgültig löschen muss, bewahrt keine Sicherungen mit dem Schlüssel länger als nötig auf.

## 5. Wenn der Dienst nicht hochkommt

Zuerst die Auskunft aus den Containern:

```bash
docker compose ps
docker compose logs --tail 30 db evidence
```

**`bind source path does not exist: …/db.password`**: Schritt 2 aus Abschnitt 1 fehlt; die Datei anlegen und `docker compose up -d` wiederholen.

**`Datenbank-Passwort nicht lesbar`**: die Datei `.secrets/db.password` hat nicht die Rechte 644 (`chmod 644 .secrets/db.password`).

**`password authentication failed for user "spe"`**: Die Datenbank wurde mit einem anderen Passwort angelegt, als die Datei jetzt enthält (die Datei wurde nach dem ersten Start ersetzt). Das Passwort der Datenbank an die Datei anpassen, ohne Daten zu verlieren:

```bash
docker compose exec -T db sh -c 'psql -U spe -d spe -v ON_ERROR_STOP=1 -v pw="$(cat /run/secrets/db_password)" -c "ALTER ROLE spe PASSWORD :'"'"'pw'"'"'"'
```

Gelingt auch das nicht, ist die Datei verloren: nur das Zurückspielen einer Sicherung hilft, dann in ein neues Volume.

**`Extension "vector"`**: der Container `db` läuft mit einem Image ohne pgvector; `image: pgvector/pgvector:pg18` in `compose.yml` prüfen.

**Der Hauptschlüssel wird verworfen.** Die Prüfung in `crypto.py` lehnt die Datei ab, wenn sie für andere lesbar ist (erwartet 600), wenn sie kein gültiges Base64 enthält oder wenn sie nicht 32 Bytes lang ist. Fehlt die Datei, legt Docker den Namen beim Einhängen als Ordner an — dann meldet der Dienst «Hauptschlüssel-Datei nicht lesbar», obwohl der Pfad vorhanden scheint. `ls -ld .secrets/master.key` zeigt, ob dort eine Datei oder ein Ordner steht.

Beide Fälle schreiben vorher nichts: Ein Absturz beim Start lässt `data/` und die Datenbank unverändert.

## 6. Was der Dienst nicht tut

Er prüft keine Benutzerrechte (das tut die Anwendung), speichert nie Datenklasse K3 und nimmt weder Makros noch verschlüsselte oder alte Office-Dateien an.

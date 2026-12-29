# Betrieb des Dienstes

Der Dienst läuft als Container `evidence` neben pm-hub, spricht dieselbe PostgreSQL-Instanz an, aber mit **eigener Datenbank und eigener Rolle**. Er braucht keinen venv und keine Rechte über den Benutzer hinaus. Es gibt nur einen Weg auf den Server: im Repository committen, pushen, auf dem Server pullen.

Der Pfad des Repos ist maschinenverschieden: in der Entwickler-WSL `~/work/swiss-procurement-evidence`, auf dem Server `~/swiss-procurement-evidence`. Ein Befehlsblock gilt darum nur für die Maschine, für die er geschrieben ist, und beginnt jeweils mit dem passenden `cd`. Ein misslungenes `cd` ändert den Stand nicht — die folgenden Befehle laufen im bisherigen Ordner weiter.

## 1. Einmalig vorbereiten (auf dem Server)

1. **Datenbank und Rolle anlegen** (als Datenbank-Administrator; das Passwort steht nur in `secrets.env`, nie hier):

   ```sql
   CREATE ROLE spe LOGIN PASSWORD '<langes Zufallspasswort>';
   CREATE DATABASE spe OWNER spe ENCODING 'UTF8';
   ```

   Die Rolle `spe` darf die Datenbank von pm-hub nicht sehen und umgekehrt. `CREATE ROLE` wirkt genau einmal: Ist die Rolle bereits vorhanden, bricht der Befehl ab, und mit `ON_ERROR_STOP` wird das nachfolgende `CREATE DATABASE` mit verschluckt — die Anlage bleibt dann halbfertig zurück. Zum Nachziehen dient der Befehl in Abschnitt 5, der beide Zustände unverändert durchläuft.

2. **Hauptschlüssel erzeugen** (ausserhalb des Repositories, Rechte 600, in die Sicherung aufnehmen, getrennt von der Datenbank):

   ```bash
   python3 scripts/make_master_key.py .secrets/master.key
   ```

   Ohne diese Datei sind alle gespeicherten Inhalte unlesbar. Wer sie verliert, verliert die Daten (das ist beabsichtigt: so wirkt das Löschen).

3. **Einstellungen** — nur anlegen, nie überschreiben: ein bereits ausgefülltes `.env` oder `secrets.env` enthält die Werte dieser Installation und darf durch ein Kopieren nicht ersetzt werden.

   ```bash
   [ -f .env ]         || cp .env.example .env
   [ -f secrets.env ]  || { cp secrets.env.example secrets.env && chmod 600 secrets.env; }
   ```

   Fehlt eine Einstellung in einer bestehenden Datei, wird **diese eine Zeile** ergänzt oder gesetzt — nicht die ganze Datei neu geschrieben. Vor jedem Ändern von Hand eine Sicherung der beiden Dateien behalten.

   Inhalt: in `.env` `SPE_UID` und `SPE_GID` mit `id -u` und `id -g`. In `secrets.env` `SPE_DATABASE_URL` (`postgresql+psycopg://spe:<passwort>@db:5432/spe`; `db` ist der Dienstname der Datenbank im Docker-Netz) und `SPE_SERVICE_TOKEN` (`openssl rand -hex 32`). Die Werte stehen ohne Anführungszeichen. Das Passwort in `SPE_DATABASE_URL` und das Passwort der Rolle müssen übereinstimmen: nach einem Wechsel des einen immer das andere nachziehen (`ALTER ROLE spe LOGIN PASSWORD …`).

4. **Netze eintragen** (`docker network ls`): pm-hub hängt in zwei Netzen — einem für die Erreichbarkeit der App und einem internen für seine Datenbank. In `.env` `SPE_PMHUB_NETWORK` auf das App-Netz setzen (Server: `ki-hub_hub`, Entwicklerstapel in der WSL: `projektsuite_dev`) und `SPE_PMHUB_DB_NETWORK` auf das interne Datenbank-Netz (bei beiden Stapeln heisst es `projektsuite_intern`). Der Dienst braucht beide: der Name `db` aus `SPE_DATABASE_URL` löst **nur** im Datenbank-Netz auf, im App-Netz bleibt die Anfrage leer. Die Namen stehen in `.env`, weil sie von Maschine zu Maschine verschieden sind.

## 2. Starten und prüfen

```bash
mkdir -p data
docker compose up -d --build
for i in $(seq 1 20); do out=$(curl -sf http://127.0.0.1:8100/v1/health) && { echo "nach ${i} Versuch(en): $out"; break; }; sleep 2; done
[ -n "$out" ] || echo "auch nach 40 s keine Antwort"
```

Die Kontrolle wiederholt sich, weil der Einstiegspunkt zuerst die Datenbankwanderung ausführt und danach den Dienst startet: nach einem Neustart sind zwei bis vier Sekunden normal. Ein einzelner Versuch kurz nach `up -d` meldet ohne Grund eine fehlende Verbindung — als `HTTP 000` oder, bei `curl -s` ohne Statusausgabe, als gar nichts.

Der Port ist nur lokal (`127.0.0.1`) offen; pm-hub erreicht den Dienst im Docker-Netz unter `http://evidence:8100`. Der Ordner `data/` enthält die verschlüsselten Originale, ist ignoriert und gehört nie ins Git — wohl aber in die Sicherung.

## 3. Aktualisieren

`git pull`, dann `docker compose up -d --build`. Migrationen laufen automatisch. Vor einem Update die Datenbank und den Ordner `data/` sichern. Beim Aktualisieren werden `.env` und `secrets.env` nicht angefasst — ein `cp` von der Vorlage würde die Werte dieser Installation löschen.

## 4. Löschen und Aufbewahrung

`DELETE /v1/projects/{id}` vernichtet den Projektschlüssel, löscht Anker, Dokumente und Dateien und lässt nur den Audit-Eintrag (Zahlen, keine Inhalte) bestehen. Vor `retain_until` wird das Löschen mit 409 abgelehnt; mit `?freigabe=true` ist es möglich und wird protokolliert. Die Aufbewahrungsfristen sind eine Konfiguration der Anwendung (zu bestätigen durch die Beschaffungskoordinationsstelle).
Sicherungen enthalten gelöschte Projekte bis zu ihrem eigenen Ablauf, aber nur verschlüsselt; der Hauptschlüssel ändert sich dabei nicht. Wer endgültig löschen muss, bewahrt keine Sicherungen mit dem Schlüssel länger als nötig auf.

## 5. Wenn der Dienst nicht hochkommt

Der Einstiegspunkt kennt nur zwei Schritte, und beide können den Container zum Absturz bringen; ein Neustartversuch nach dem anderen ist die Folge (`restart: unless-stopped`). Zuerst die Auskunft aus dem Container, dann handeln:

```bash
docker inspect -f 'Status={{.State.Status}} Exit={{.State.ExitCode}} Neustarts={{.RestartCount}}' swiss-procurement-evidence-evidence-1
docker logs --tail 30 swiss-procurement-evidence-evidence-1
```

Eine steigende Neustartzahl bei ausbleibender Antwort auf die Health-Kontrolle ist der Regelfall. Zwei Ursachen kommen in Betracht.

**Die Datenbankwanderung schlägt fehl.** Steht im Log `password authentication failed for user "spe"`, stimmt das Passwort der Rolle nicht mehr mit `SPE_DATABASE_URL` überein — etwa nach dem Neu-Ausfüllen von `secrets.env`, wenn die Rolle den älteren Wert behalten hat. Die Datei ist die massgebende Quelle, also wird die Rolle auf ihren Stand gedreht. Der Befehl setzt das Passwort jedes Mal gleich und ist auch dann richtig, wenn beide Werte schon übereinstimmen; die zweite Zeile legt die Datenbank nur an, wenn sie fehlt. `projektsuite-db-1` und `projektsuite` sind der Datenbankcontainer und der Administratorbenutzer von pm-hub. Der Block steht ohne Einrückung: Eine Heredoc-Endmarkierung darf vorn keine Leerzeichen haben, sonst wartet die Shell auf weitere Eingabe.

```bash
PW=$(sed -n 's|^SPE_DATABASE_URL=.*://spe:\([^@]*\)@.*|\1|p' secrets.env)
docker exec -i -e PW="$PW" projektsuite-db-1 sh -c 'psql -U projektsuite -d postgres -v ON_ERROR_STOP=1 -v pw="$PW" -f -' <<'SQL'
ALTER ROLE spe LOGIN PASSWORD :'pw';
SELECT 'CREATE DATABASE spe OWNER spe' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'spe')\gexec
SELECT 'Rolle angepasst, Datenbank vorhanden: '||(count(*) = 1)::text FROM pg_database WHERE datname = 'spe';
SQL
```

`:'pw'` bettet den Wert in der Datenbank-Notation ein, ohne Anführungszeichen und ohne Rückfragen; das Passwort erscheint weder in der Befehlschronik noch in einer Datei. Nach dem Nachziehen den Dienst neu erstellen lassen (`docker compose up -d --force-recreate`) und die Health-Kontrolle aus Abschnitt 2 wiederholen.

**Der Hauptschlüssel wird verworfen.** Die Prüfung in `crypto.py` lehnt die Datei ab, wenn sie für andere lesbar ist (erwartet 600), wenn sie kein gültiges Base64 enthält oder wenn sie nicht 32 Bytes lang ist. Fehlt die Datei, legt Docker den Namen beim Einhängen als Ordner an — dann meldet der Dienst «Hauptschlüssel-Datei nicht lesbar», obwohl der Pfad vorhanden scheint. `ls -ld .secrets/master.key` zeigt, ob dort eine Datei oder ein Ordner steht.

Beide Fälle schreiben vorher nichts: Ein Absturz beim Start lässt `data/` und die Datenbank unverändert.

## 6. Was der Dienst nicht tut

Er prüft keine Benutzerrechte (das tut die Anwendung), speichert nie Datenklasse K3 und nimmt weder Makros noch verschlüsselte oder alte Office-Dateien an.

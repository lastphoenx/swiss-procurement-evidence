# Betrieb des Dienstes

Der Dienst läuft als Container `evidence` neben pm-hub, spricht dieselbe PostgreSQL-Instanz an, aber mit **eigener Datenbank und eigener Rolle**. Er braucht keinen venv und keine Rechte über den Benutzer hinaus. Es gibt nur einen Weg auf den Server: im Repository committen, pushen, auf dem Server pullen.

## 1. Einmalig vorbereiten (auf dem Server)

1. **Datenbank und Rolle anlegen** (als Datenbank-Administrator; das Passwort steht nur in `secrets.env`, nie hier):

   ```sql
   CREATE ROLE spe LOGIN PASSWORD '<langes Zufallspasswort>';
   CREATE DATABASE spe OWNER spe ENCODING 'UTF8';
   ```

   Die Rolle `spe` darf die Datenbank von pm-hub nicht sehen und umgekehrt.

2. **Hauptschlüssel erzeugen** (ausserhalb des Repositories, Rechte 600, in die Sicherung aufnehmen, getrennt von der Datenbank):

   ```bash
   python3 scripts/make_master_key.py .secrets/master.key
   ```

   Ohne diese Datei sind alle gespeicherten Inhalte unlesbar. Wer sie verliert, verliert die Daten (das ist beabsichtigt: so wirkt das Löschen).

3. **Einstellungen**: `cp .env.example .env`, `cp secrets.env.example secrets.env && chmod 600 secrets.env`. In `.env` `SPE_UID` und `SPE_GID` mit `id -u` und `id -g` füllen. In `secrets.env` `SPE_DATABASE_URL` (`postgresql+psycopg://spe:<passwort>@db:5432/spe`; `db` ist der Dienstname der Datenbank im Docker-Netz) und `SPE_SERVICE_TOKEN` (`openssl rand -hex 32`) setzen. Die Werte stehen ohne Anführungszeichen.

4. **Netze eintragen** (`docker network ls`): pm-hub hängt in zwei Netzen — einem für die Erreichbarkeit der App und einem internen für seine Datenbank. In `.env` `SPE_PMHUB_NETWORK` auf das App-Netz setzen (Server: `ki-hub_hub`, Entwicklerstapel in der WSL: `projektsuite_dev`) und `SPE_PMHUB_DB_NETWORK` auf das interne Datenbank-Netz (bei beiden Stapeln heisst es `projektsuite_intern`). Der Dienst braucht beide: der Name `db` aus `SPE_DATABASE_URL` löst **nur** im Datenbank-Netz auf, im App-Netz bleibt die Anfrage leer. Die Namen stehen in `.env`, weil sie von Maschine zu Maschine verschieden sind.

## 2. Starten und prüfen

```bash
mkdir -p data
docker compose up -d --build
curl -s http://127.0.0.1:8100/v1/health
```

Der Container führt beim Start `alembic upgrade head` aus und startet danach den Dienst. Der Port ist nur lokal (`127.0.0.1`) offen; pm-hub erreicht den Dienst im Docker-Netz unter `http://evidence:8100`. Der Ordner `data/` enthält die verschlüsselten Originale, ist ignoriert und gehört nie ins Git — wohl aber in die Sicherung.

## 3. Aktualisieren

`git pull`, dann `docker compose up -d --build`. Migrationen laufen automatisch. Vor einem Update die Datenbank und den Ordner `data/` sichern.

## 4. Löschen und Aufbewahrung

`DELETE /v1/projects/{id}` vernichtet den Projektschlüssel, löscht Anker, Dokumente und Dateien und lässt nur den Audit-Eintrag (Zahlen, keine Inhalte) bestehen. Vor `retain_until` wird das Löschen mit 409 abgelehnt; mit `?freigabe=true` ist es möglich und wird protokolliert. Die Aufbewahrungsfristen sind eine Konfiguration der Anwendung (zu bestätigen durch die Beschaffungskoordinationsstelle).
Sicherungen enthalten gelöschte Projekte bis zu ihrem eigenen Ablauf, aber nur verschlüsselt; der Hauptschlüssel ändert sich dabei nicht. Wer endgültig löschen muss, bewahrt keine Sicherungen mit dem Schlüssel länger als nötig auf.

## 5. Was der Dienst nicht tut

Er prüft keine Benutzerrechte (das tut die Anwendung), speichert nie Datenklasse K3 und nimmt weder Makros noch verschlüsselte oder alte Office-Dateien an.

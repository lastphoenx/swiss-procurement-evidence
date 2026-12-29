# Dienst swiss-procurement-evidence. Kein venv auf dem Server nötig: gebaut und gestartet wird per Docker.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md alembic.ini ./
COPY src ./src
COPY alembic ./alembic
RUN pip install --no-cache-dir ".[service]" && mkdir /data
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh
# Der Container läuft mit der Kennung des Server-Benutzers (compose.yml, SPE_UID/SPE_GID), damit er den Hauptschlüssel (chmod 600) lesen kann.
EXPOSE 8100
ENTRYPOINT ["docker-entrypoint.sh"]

"""Konfiguration aus Umgebungsvariablen. Adressen und Schlüssel gehören nie ins Repository."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .policy import Policy
from .schemas import DataClass


@dataclass(frozen=True)
class Settings:
    llm_url: str
    chat_model: str
    embed_model: str
    allowed_hosts: frozenset[str]
    api_key: str | None = None
    policy: Policy = field(default_factory=Policy)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = dict(os.environ) if env is None else env
        url = env.get("SPE_LLM_URL", "").strip()
        hosts = frozenset(h.strip().lower() for h in env.get("SPE_ALLOWED_HOSTS", "").split(",") if h.strip())
        if not url or not hosts:
            raise ValueError("SPE_LLM_URL und SPE_ALLOWED_HOSTS müssen gesetzt sein.")
        if (urlparse(url).hostname or "").lower() not in hosts:
            raise ValueError("Der Host von SPE_LLM_URL steht nicht in SPE_ALLOWED_HOSTS.")
        return cls(
            llm_url=url.rstrip("/"), chat_model=env.get("SPE_CHAT_MODEL", ""), embed_model=env.get("SPE_EMBED_MODEL", ""),
            allowed_hosts=hosts, api_key=env.get("SPE_LLM_API_KEY") or None,
            policy=Policy(max_class=DataClass(env.get("SPE_MAX_CLASS", "K0"))),
        )


@dataclass(frozen=True)
class ServiceSettings:
    """Einstellungen des Dienstes (Datenbank, Schlüssel, Ablage). Schlüssel und Passwörter nur aus der Umgebung."""

    database_url: str
    master_key_file: str
    data_dir: str
    service_token: str
    max_upload_mb: int = 50
    max_store_class: DataClass = DataClass.K2

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "ServiceSettings":
        env = dict(os.environ) if env is None else env
        missing = [n for n in ("SPE_DATABASE_URL", "SPE_MASTER_KEY_FILE", "SPE_DATA_DIR", "SPE_SERVICE_TOKEN") if not env.get(n)]
        if missing:
            raise ValueError("Fehlende Einstellungen: " + ", ".join(missing))
        return cls(
            database_url=env["SPE_DATABASE_URL"], master_key_file=env["SPE_MASTER_KEY_FILE"], data_dir=env["SPE_DATA_DIR"],
            service_token=env["SPE_SERVICE_TOKEN"], max_upload_mb=int(env.get("SPE_MAX_UPLOAD_MB", "50")),
            max_store_class=DataClass(env.get("SPE_MAX_STORE_CLASS", "K2")),
        )

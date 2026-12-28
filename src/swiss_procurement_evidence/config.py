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

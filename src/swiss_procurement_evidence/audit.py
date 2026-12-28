"""Audit-Eintrag je Lauf: nur Hashes und Metadaten, nie Inhalt. So bleibt er gültig, wenn Inhalte gelöscht werden."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from . import __version__
from .schemas import SCHEMA_VERSION, Claim, Issue, Strict


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AuditRecord(Strict):
    run_id: str
    task: str
    created_at: str
    module_version: str
    schema_version: str
    prompt_version: str
    chat_model: str
    embed_model: Optional[str]
    input_hashes: list[str]
    output_hash: str
    issue_codes: list[str]
    decision: str = "draft"


def build_record(
    *, run_id: str, task: str, prompt_version: str, chat_model: str, embed_model: Optional[str],
    input_texts: list[str], claims: list[Claim], issues: list[Issue], now: Optional[datetime] = None,
) -> AuditRecord:
    output = json.dumps([claim.model_dump(mode="json") for claim in claims], sort_keys=True, ensure_ascii=False)
    return AuditRecord(
        run_id=run_id, task=task, created_at=(now or datetime.now(timezone.utc)).isoformat(), module_version=__version__,
        schema_version=SCHEMA_VERSION, prompt_version=prompt_version, chat_model=chat_model, embed_model=embed_model,
        input_hashes=sorted(_hash(text) for text in input_texts), output_hash=_hash(output),
        issue_codes=sorted({issue.code for issue in issues}),
    )

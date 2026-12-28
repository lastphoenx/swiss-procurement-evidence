"""Prüft die lokalen Modelle: Modellliste, Kontextlänge (wenn der Server sie nennt), Embedding-Dimension, JSON-Schema-Ausgabe.

Aufruf (Adresse und Schlüssel aus der Umgebung, nie im Repository):
    SPE_LLM_URL=... SPE_ALLOWED_HOSTS=... SPE_CHAT_MODEL=... SPE_EMBED_MODEL=... python scripts/check_models.py
Die Adresse wird nicht ausgegeben.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pydantic import BaseModel  # noqa: E402

from swiss_procurement_evidence.config import Settings  # noqa: E402
from swiss_procurement_evidence.gateway import GatewayError, OpenAICompatGateway  # noqa: E402


class Probe(BaseModel):
    answer: str


def main() -> int:
    settings = Settings.from_env()
    gateway = OpenAICompatGateway(
        settings.llm_url, settings.chat_model, settings.embed_model, settings.allowed_hosts, settings.api_key
    )
    failed = False
    try:
        for model in gateway.list_models():
            length = model.get("max_model_len") or model.get("context_length") or "unbekannt"
            print(f"Modell {model.get('id')}: Kontextlänge {length}")
    except GatewayError as error:
        print(f"FEHLER Modellliste: {error}")
        failed = True
    try:
        vector = gateway.embed(["Probe"])[0]
        print(f"Embedding {settings.embed_model}: {len(vector)} Dimensionen")
    except GatewayError as error:
        print(f"FEHLER Embedding: {error}")
        failed = True
    try:
        result = gateway.chat_json(system="Antworte mit JSON.", user='Gib {"answer": "ok"} zurück.', schema=Probe)
        print(f"JSON-Schema-Ausgabe {settings.chat_model}: ok ({result.answer})")
    except GatewayError as error:
        print(f"FEHLER JSON-Schema-Ausgabe: {error}")
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

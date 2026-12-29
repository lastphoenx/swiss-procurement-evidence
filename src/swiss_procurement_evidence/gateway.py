"""Modell-Gateway: die einzige Stelle, die Modelle anspricht. OpenAI-kompatibel (`/v1`), nur freigegebene Hosts."""
from __future__ import annotations

import hashlib
import re
from typing import Optional, Protocol, TypeVar
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class GatewayError(Exception):
    pass


class ModelGateway(Protocol):
    chat_model: str
    embed_model: str

    def chat_json(self, *, system: str, user: str, schema: type[T], thinking: bool | None = None) -> T: ...
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAICompatGateway:
    """Ruft `/chat/completions` mit JSON-Schema und `/embeddings` auf. Fehlerhafte Antworten werden einmal wiederholt."""

    def __init__(
        self, base_url: str, chat_model: str, embed_model: str, allowed_hosts: set[str] | frozenset[str],
        api_key: Optional[str] = None, timeout: float = 180.0, retries: int = 1, client: httpx.Client | None = None,
    ):
        host = (urlparse(base_url).hostname or "").lower()
        if host not in {h.lower() for h in allowed_hosts}:
            raise GatewayError("Host ist nicht in der Allowlist.")
        self.base_url, self.chat_model, self.embed_model, self.retries = base_url.rstrip("/"), chat_model, embed_model, retries
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = client or httpx.Client(timeout=timeout, headers=headers)

    def _post(self, path: str, payload: dict) -> dict:
        try:
            response = self._client.post(f"{self.base_url}{path}", json=payload)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise GatewayError(f"Aufruf {path} fehlgeschlagen: {type(error).__name__}") from error

    def list_models(self) -> list[dict]:
        try:
            response = self._client.get(f"{self.base_url}/models")
            response.raise_for_status()
            return response.json().get("data", [])
        except (httpx.HTTPError, ValueError) as error:
            raise GatewayError(f"Modellliste nicht lesbar: {type(error).__name__}") from error

    def chat_json(self, *, system: str, user: str, schema: type[T], thinking: bool | None = None) -> T:
        """`thinking`: Denkmodus des Modells ein- oder ausschalten (None = Servervorgabe)."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        payload = {
            "model": self.chat_model, "temperature": 0, "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema(), "strict": True},
            },
        }
        if thinking is not None:
            payload["chat_template_kwargs"] = {"enable_thinking": thinking}
        last = ""
        for _ in range(self.retries + 1):
            body = self._post("/chat/completions", payload)
            try:
                content = body["choices"][0]["message"]["content"]
                return schema.model_validate_json(_strip_fence(content))
            except (KeyError, IndexError, TypeError, ValidationError, ValueError) as error:
                last = type(error).__name__
                retry = "Die letzte Antwort war kein gültiges JSON nach dem Schema. Antworte nur mit gültigem JSON."
                payload["messages"] = [*messages, {"role": "user", "content": retry}]
        raise GatewayError(f"Keine schemakonforme Antwort ({last}).")

    def embed(self, texts: list[str]) -> list[list[float]]:
        body = self._post("/embeddings", {"model": self.embed_model, "input": texts})
        try:
            rows = sorted(body["data"], key=lambda row: row["index"])
            return [list(map(float, row["embedding"])) for row in rows]
        except (KeyError, TypeError, ValueError) as error:
            raise GatewayError("Embedding-Antwort unlesbar.") from error


def _strip_fence(content: str) -> str:
    content = content.strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL)
    return match.group(1) if match else content


class FakeGateway:
    """Deterministische Attrappe für Tests: festgelegte Antworten, Embeddings aus gehashten Wörtern."""

    chat_model = "fake-chat"
    embed_model = "fake-embed"

    def __init__(self, responses: list[BaseModel | dict] | None = None, dims: int = 64):
        self.responses = list(responses or [])
        self.dims = dims
        self.calls: list[dict] = []

    def chat_json(self, *, system: str, user: str, schema: type[T], thinking: bool | None = None) -> T:
        self.calls.append({"system": system, "user": user, "schema": schema.__name__, "thinking": thinking})
        if not self.responses:
            raise GatewayError("Keine vorbereitete Antwort.")
        item = self.responses.pop(0)
        return schema.model_validate(item.model_dump() if isinstance(item, BaseModel) else item)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dims
            for word in re.findall(r"\w+", text.casefold()):
                vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % self.dims] += 1.0
            norm = sum(value * value for value in vector) ** 0.5 or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


__all__ = ["GatewayError", "ModelGateway", "OpenAICompatGateway", "FakeGateway"]

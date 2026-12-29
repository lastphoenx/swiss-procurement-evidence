"""Einstellungen für Embeddings (Messung 28.12.2026: Qwen3-Embedding-4B, Anweisung vor der Frage, auf 1024 Dimensionen gekürzt).

Modell, Dimension und Anweisungstext werden mit jedem Index versioniert gespeichert; eine Änderung erzwingt einen neuen Index.
"""
from __future__ import annotations

from .gateway import ModelGateway

EMBED_DIMS = 1024
EMBED_CONFIG_VERSION = "1"
EMBED_INSTRUCTION = "Instruct: Given a supplier question about tender documents, retrieve the passages that answer it\nQuery: "


def shrink(vector: list[float], dims: int = EMBED_DIMS) -> list[float]:
    """Auf `dims` Dimensionen kürzen und neu normieren (Matryoshka-Kürzung)."""
    head = vector[:dims]
    norm = sum(x * x for x in head) ** 0.5 or 1.0
    return [x / norm for x in head]


def embed_documents(gateway: ModelGateway, texts: list[str], dims: int = EMBED_DIMS) -> list[list[float]]:
    return [shrink(vector, dims) for vector in gateway.embed(texts)]


def embed_queries(gateway: ModelGateway, questions: list[str], dims: int = EMBED_DIMS) -> list[list[float]]:
    return [shrink(vector, dims) for vector in gateway.embed([EMBED_INSTRUCTION + question for question in questions])]

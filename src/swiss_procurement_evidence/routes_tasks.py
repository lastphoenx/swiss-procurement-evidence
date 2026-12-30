"""Endpunkte der KI-Aufgaben (M2b). Die Antwort ist immer ein Entwurf (`draft: true`)."""
from __future__ import annotations

from fastapi import APIRouter

from . import tasks
from .task_schemas import AnswerRequest, CheckRequest, DeriveRequest, DraftRequest, TaskResult


def add(router: APIRouter, context) -> None:
    @router.post("/{project_id}/tasks/derive_requirements")
    def derive_requirements(project_id: str, body: DeriveRequest) -> TaskResult:
        with context() as ctx:
            return tasks.run(ctx, project_id, "derive_requirements", body)

    @router.post("/{project_id}/tasks/check_requirements")
    def check_requirements(project_id: str, body: CheckRequest) -> TaskResult:
        with context() as ctx:
            return tasks.run(ctx, project_id, "check_requirements", body)

    @router.post("/{project_id}/tasks/draft_section")
    def draft_section(project_id: str, body: DraftRequest) -> TaskResult:
        with context() as ctx:
            return tasks.run(ctx, project_id, "draft_section", body)

    @router.post("/{project_id}/tasks/answer_question")
    def answer_question(project_id: str, body: AnswerRequest) -> TaskResult:
        with context() as ctx:
            return tasks.run(ctx, project_id, "answer_question", body)

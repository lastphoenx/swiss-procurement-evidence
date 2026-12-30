"""Die drei KI-Aufgaben: Anforderungen ableiten, Anforderungen prüfen, Abschnitt entwerfen.

Ablauf immer gleich: Quellen bestimmen (Datenklasse prüfen) → Modell mit JSON-Schema aufrufen → Validator ohne Modell → Entwurf.
Das Ergebnis ist immer ein Entwurf; übernehmen oder verwerfen entscheidet ein Mensch in der Anwendung.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

from pydantic import BaseModel

from . import __version__, answer_results, docstore, prompts, questions, sources, store, task_results
from .errors import Forbidden, Rejected, ServiceError, TooLarge
from .gateway import GatewayError
from .index import NoModel
from .policy import PolicyError
from .prompts import PROMPT_VERSION, line, system_prompt
from .schemas import Anchor, DataClass
from .store import Context
from .task_schemas import (
    AnswerOut,
    AnswerRequest,
    CheckOut,
    CheckRequest,
    DeriveOut,
    DeriveRequest,
    DraftOut,
    DraftRequest,
    Quote,
    RequirementIn,
    TaskBase,
    TaskResult,
)

T = TypeVar("T", bound=BaseModel)


class ModelFailed(ServiceError):
    status, code = 502, "modell_fehler"


def _call(ctx: Context, system: str, anchors: Sequence[Anchor], tail: str, schema: type[T]) -> T:
    if ctx.gateway is None or not ctx.gateway.chat_model:
        raise NoModel("Es ist kein Sprachmodell eingerichtet.")
    try:
        user = prompts.user_prompt([line(a) for a in anchors], tail)
        return ctx.gateway.chat_json(system=system, user=user, schema=schema, thinking=ctx.profile.thinking)
    except GatewayError:
        raise ModelFailed("Das Sprachmodell hat keine brauchbare Antwort geliefert. Bitte später erneut versuchen.") from None


def _lookup(ctx: Context, project_id: str, shown: dict[str, Anchor], quotes: list[Quote]) -> dict[str, Anchor]:
    """Gezeigte Anker plus alle zitierten (damit der Validator «unbekannt» von «nicht erlaubt» unterscheiden kann)."""
    extra = sorted({q.anchor_id for q in quotes} - shown.keys())
    return {**shown, **docstore.anchors_by_ids(ctx, project_id, extra)}


def _fit(pool: list[Anchor], request: TaskBase, ctx: Context, reserve: int = 0) -> list[Anchor] | None:
    """Alle Quellen auf einmal, wenn sie passen. «gesamt» ohne Platz ist ein Fehler, «suche» nimmt nie alles."""
    if request.mode == "suche":
        return None
    whole = sources.single_window(pool, ctx.profile.long_context_chars - reserve)
    if whole is None and request.mode == "gesamt":
        raise TooLarge("Die Unterlagen passen nicht auf einmal ins Sprachmodell. Weniger Dokumente wählen oder Suche zulassen.",
                       "zu_umfangreich")
    return whole


def derive(ctx: Context, project_id: str, pool: list[Anchor], request: DeriveRequest):
    profile, focus = ctx.profile, request.focus.strip()
    if request.mode == "suche":
        if not focus:
            raise Rejected("Für die Suche muss ein Thema angegeben werden.")
        parts, mode = [sources.retrieve(ctx, project_id, focus, pool)], "suche"
    else:
        parts = sources.windows(pool, profile.long_context_chars)
        if len(parts) > profile.max_windows:
            raise sources.too_many_windows(len(parts), profile.max_windows)
        if request.mode == "gesamt" and len(parts) > 1:
            raise TooLarge("Die Unterlagen passen nicht auf einmal ins Sprachmodell.", "zu_umfangreich")
        mode = "gesamt" if len(parts) == 1 else "fenster"
    system = system_prompt(
        "derive_requirements", profile, categories=", ".join(profile.categories),
        focus=f"\n- Richte dich auf das Thema: {focus}" if focus else "",
    )
    items, shown = [], {}
    for part in parts:
        if part:
            items.extend(_call(ctx, system, part, "Leite die Anforderungen ab.", DeriveOut).items)
            shown.update({a.anchor_id: a for a in part})
    anchors = _lookup(ctx, project_id, shown, [q for i in items for q in i.evidence])
    result, dropped, counts = task_results.derived(items, anchors, shown.keys(), profile)
    return mode, shown, result, dropped, counts


def check(ctx: Context, project_id: str, pool: list[Anchor], request: CheckRequest):
    profile, reqs = ctx.profile, request.requirements
    if len(reqs) > profile.max_requirements:
        raise Rejected(f"Höchstens {profile.max_requirements} Anforderungen je Prüfauftrag.")
    if len({r.ref for r in reqs}) != len(reqs):
        raise Rejected("Die Kennungen der Anforderungen müssen eindeutig sein.")
    system = system_prompt("check_requirements", profile)

    def block(items: list[RequirementIn]) -> str:
        return "<anforderungen>\n" + "\n".join(f"[{r.ref}] {' '.join(r.text.split())}" for r in items) + "\n</anforderungen>"

    whole = _fit(pool, request, ctx, reserve=len(block(reqs)))
    answers, shown = [], {}
    if whole is not None:
        mode = "gesamt"
        answers = _call(ctx, system, whole, block(reqs), CheckOut).checks
        shown = {a.anchor_id: a for a in whole}
    else:
        mode = "suche"
        for requirement in reqs:
            hits = sources.retrieve(ctx, project_id, requirement.text, pool)
            if hits:
                answers += _call(ctx, system, hits, block([requirement]), CheckOut).checks
                shown.update({a.anchor_id: a for a in hits})
    anchors = _lookup(ctx, project_id, shown, [q for a in answers for q in a.evidence])
    result, counts = task_results.checked(answers, list(reqs), anchors, shown.keys())
    return mode, shown, result, 0, counts


def draft(ctx: Context, project_id: str, pool: list[Anchor], request: DraftRequest):
    purpose = f" Der Abschnitt soll Auskunft geben über: {request.purpose.strip()}" if request.purpose.strip() else ""
    system = system_prompt("draft_section", ctx.profile, title=request.title.strip(), purpose=purpose)
    whole = _fit(pool, request, ctx)
    if whole is None:
        whole, mode = sources.retrieve(ctx, project_id, f"{request.title} {request.purpose}".strip(), pool), "suche"
    else:
        mode = "gesamt"
    sentences = _call(ctx, system, whole, "Schreibe den Entwurf.", DraftOut).sentences if whole else []
    shown = {a.anchor_id: a for a in whole}
    anchors = _lookup(ctx, project_id, shown, [q for s in sentences for q in s.evidence])
    result, counts = task_results.drafted(sentences, anchors, shown.keys(), ctx.profile)
    return mode, shown, result, 0, counts


def guard_questions(ctx: Context, project_ref: str, project_id: str, request: AnswerRequest) -> None:
    """Fragen gehen nur ans Modell, wenn die Anwendung die Freigabe bestätigt und die Datenklasse für Fragen erlaubt ist."""
    profile = ctx.profile
    if len(request.questions) > profile.max_questions:
        raise Rejected(f"Höchstens {profile.max_questions} Fragen je Auftrag.")
    if len({q.ref for q in request.questions}) != len(request.questions):
        raise Rejected("Die Kennungen der Fragen müssen eindeutig sein.")
    reason = ""
    if profile.require_release and not request.released:
        reason = "freigabe"
        error: Forbidden = Forbidden(
            "Die Fragen sind nicht für die KI freigegeben (anonymisieren, prüfen, freigeben).", "nicht_freigegeben")
    else:
        try:
            ctx.policy.ensure_allowed(DataClass(profile.question_class))
        except PolicyError as policy_error:
            reason, error = "datenklasse", Forbidden(str(policy_error), "datenklasse")
    if reason:
        store.audit(ctx, project_ref, "aufgabe abgelehnt", "projekt", project_id, {"grund": reason})
        ctx.db.commit()
        raise error


def answer(ctx: Context, project_id: str, pool: list[Anchor], request: AnswerRequest):
    profile, asked = ctx.profile, request.questions
    system = system_prompt("answer_question", profile)

    def block(items) -> str:
        return "<fragen>\n" + "\n".join(f"[{q.ref}] {' '.join(q.text.split())}" for q in items) + "\n</fragen>"

    whole = _fit(pool, request, ctx, reserve=len(block(asked)))
    answers, shown = [], {}
    if whole is not None:
        mode = "gesamt"
        answers = _call(ctx, system, whole, block(asked), AnswerOut).answers
        shown = {a.anchor_id: a for a in whole}
    else:
        mode = "suche"
        for question in asked:
            hits = sources.retrieve(ctx, project_id, question.text, pool)
            if hits:
                answers += _call(ctx, system, hits, block([question]), AnswerOut).answers
                shown.update({a.anchor_id: a for a in hits})
    anchors = _lookup(ctx, project_id, shown, [q for a in answers for q in a.evidence])
    items, dropped, counts = answer_results.answered(answers, list(asked), anchors, shown.keys(), profile)
    groups = questions.cluster(ctx, list(asked))
    for group in groups:
        for item in items:
            if item.ref in group.refs:
                item.cluster = group.id
    extras = {"clusters": groups, "hints": questions.hints(items, groups)}
    return mode, shown, items, dropped, counts, extras


HANDLERS = {"derive_requirements": derive, "check_requirements": check, "draft_section": draft, "answer_question": answer}


def run(ctx: Context, project_id: str, task: str, request: TaskBase) -> TaskResult:
    project = store.get_project(ctx, project_id)
    if task == "answer_question":
        guard_questions(ctx, project.external_ref, project_id, request)
    pool = sources.load_pool(ctx, project_id, project.external_ref, request.document_ids)
    mode, shown, items, dropped, counts, *rest = HANDLERS[task](ctx, project_id, pool, request)
    extras = rest[0] if rest else {}
    hard = sum(counts.get(code, 0) for code in ("UNKNOWN_ANCHOR", "UNAUTHORIZED_ANCHOR"))
    store.audit(ctx, project.external_ref, "aufgabe ausgefuehrt", "projekt", project_id, {
        "aufgabe": task, "modus": mode, "quellen": len(shown), "ergebnisse": len(items), "verworfen": dropped,
        "pruefungen": dict(counts), "hart": hard, "prompt": PROMPT_VERSION,
    })
    ctx.db.commit()
    return TaskResult(
        task=task, prompt_version=PROMPT_VERSION, module_version=__version__, chat_model=ctx.gateway.chat_model, mode=mode,
        sources={"anker": len(shown), "dokumente": len({a.document_id for a in shown.values()}), "bestand": len(pool)},
        items=items, dropped=dropped, issue_counts=dict(counts), allowed_anchor_ids=sorted(shown), **extras,
    )



"""Nachweisprotokoll als druckbare HTML-Seite. Alle Inhalte werden maskiert: Texte aus Dokumenten sind nie ausführbar."""
from __future__ import annotations

import base64
from html import escape

from .protocol import Protocol, Source, location

STYLE = """body{font:14px/1.5 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1b1f24}
h1{font-size:1.5rem}h2{font-size:1.1rem;margin-top:2rem;border-top:1px solid #c9d1d9;padding-top:1rem}
.meta{color:#57606a;font-size:.85rem}.ok{color:#1a7f37}.bad{color:#cf222e;font-weight:600}
.src{border:1px solid #c9d1d9;border-radius:6px;padding:.75rem;margin:.75rem 0}
.src img{max-width:100%;border:1px solid #c9d1d9}.quote{background:#fff8c5;padding:.1rem .3rem}
.ctx{color:#57606a}.ctx mark{background:#ffe600;color:#1b1f24}code{font-size:.8rem;word-break:break-all}
@media print{.src{break-inside:avoid}}"""

CHECKED = "Die Zitate wurden maschinell ohne KI-Modell geprüft: wörtlich im Anker, Zahlen gedeckt, Anker erlaubt."


def _image_note(source: Source) -> str:
    if source.image_marked:
        return "Fundstelle gelb markiert."
    if source.pseudonymized:
        return "Das Seitenbild zeigt das Original; der gespeicherte Text ist pseudonymisiert, darum ohne Markierung."
    return "Das Seitenbild zeigt das Original der Datei."


def _source_html(source: Source) -> str:
    anchor = source.anchor
    head = (
        f"<p><strong>{escape(source.document_title)}</strong>, Version {source.version_number}, {escape(location(anchor))}<br>"
        f"<span class=meta>Anker {escape(anchor.anchor_id)} · SHA-256 der Datei <code>{escape(source.sha256)}</code> · "
        f"Beziehung: {escape(source.relation)}</span></p>"
        f"<p>Zitat: <span class=quote>«{escape(source.quote)}»</span></p>"
    )
    if source.image_png is not None:
        data = base64.b64encode(source.image_png).decode("ascii")
        picture = f'<img alt="Seite {anchor.page}" src="data:image/png;base64,{data}">'
        return f"<div class=src>{head}{picture}<p class=meta>{_image_note(source)}</p></div>"
    body = "".join(
        f"<p class=ctx>{f'<mark>{escape(text)}</mark>' if own else escape(text)}</p>" for text, own in source.context
    )
    return f"<div class=src>{head}{body}<p class=meta>Auszug mit Nachbarabsätzen (Word-, Excel- oder Textdatei).</p></div>"


def _result(item) -> tuple[str, str]:
    if item.issues:
        codes = "; ".join(issue.code + (f" ({escape(issue.detail)})" if issue.detail else "") for issue in item.issues)
        return "bad", f"Prüfung nicht bestanden: {codes}"
    if not item.sources:
        return "bad", "Kein Beleg angegeben"
    return "ok", "Prüfung bestanden"


def to_html(protocol: Protocol) -> str:
    blocked = any(issue.blocking for item in protocol.items for issue in item.issues)
    head = (
        f"Projekt {escape(protocol.project_ref)} · erzeugt {protocol.created_at:%d.%m.%Y %H:%M} UTC · "
        f"swiss-procurement-evidence {escape(protocol.version)}"
    )
    parts = [
        f"<!doctype html><html lang=de><meta charset=utf-8><title>{escape(protocol.title)}</title><style>{STYLE}</style>",
        f"<h1>{escape(protocol.title)}</h1><p class=meta>{head}</p>",
    ]
    if protocol.prepared_by or protocol.approved_by:
        approved = f" am {protocol.approved_on:%d.%m.%Y}" if protocol.approved_on else ""
        parts.append(
            f"<p class=meta>Entwurf: {escape(protocol.prepared_by or '–')} · "
            f"Freigabe durch: {escape(protocol.approved_by or 'ausstehend')}{approved}</p>"
        )
    parts.append(f"<p class=meta>{CHECKED}</p>")
    if blocked:
        parts.append("<p class=bad>Achtung: Ein Anker ist unbekannt oder nicht erlaubt. Das Ergebnis nicht verwenden.</p>")
    for number, item in enumerate(protocol.items, start=1):
        state, text = _result(item)
        parts.append(f"<h2>{number}. {escape(item.claim.text)}</h2><p class={state}>{text}</p>")
        parts.extend(_source_html(source) for source in item.sources)
    return "".join(parts) + "</html>"

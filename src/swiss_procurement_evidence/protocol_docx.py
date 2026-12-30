"""Nachweisprotokoll als Word-Datei (gleicher Inhalt wie die HTML-Fassung)."""
from __future__ import annotations

import io

import docx
from docx.shared import Cm

from .protocol import Protocol, location
from .protocol_html import CHECKED


def to_docx(protocol: Protocol) -> bytes:
    document = docx.Document()
    document.add_heading(protocol.title, level=1)
    document.add_paragraph(
        f"Projekt {protocol.project_ref} · erzeugt {protocol.created_at:%d.%m.%Y %H:%M} UTC · "
        f"swiss-procurement-evidence {protocol.version}"
    )
    if protocol.prepared_by or protocol.approved_by:
        approved = f" am {protocol.approved_on:%d.%m.%Y}" if protocol.approved_on else ""
        document.add_paragraph(
            f"Entwurf: {protocol.prepared_by or '–'} · Freigabe durch: {protocol.approved_by or 'ausstehend'}{approved}"
        )
    document.add_paragraph(CHECKED)
    for number, item in enumerate(protocol.items, start=1):
        document.add_heading(f"{number}. {item.claim.text}", level=2)
        if item.issues:
            document.add_paragraph("Prüfung nicht bestanden: " + "; ".join(issue.code for issue in item.issues))
        else:
            document.add_paragraph("Prüfung bestanden" if item.sources else "Kein Beleg angegeben")
        for source in item.sources:
            anchor = source.anchor
            document.add_paragraph(
                f"{source.document_title}, Version {source.version_number}, {location(anchor)}\n"
                f"Anker {anchor.anchor_id} · SHA-256 der Datei {source.sha256}\nZitat: «{source.quote}»"
            )
            if source.image_png is not None:
                document.add_picture(io.BytesIO(source.image_png), width=Cm(15))
            else:
                for text, own in source.context:
                    run = document.add_paragraph().add_run(text)
                    run.bold = own
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()

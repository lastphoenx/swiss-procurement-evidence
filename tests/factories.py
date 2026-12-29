"""Erfundene Testdokumente, im Test erzeugt (keine echten Unterlagen)."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime, timezone

import docx
import openpyxl

FIXED_MOMENT = datetime(2026, 1, 1, tzinfo=timezone.utc)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FIXED_ISO = b"2026-01-01T00:00:00Z"
CORE_TIME = re.compile(rb"(<dcterms:(created|modified)[^>]*>)[^<]*(</dcterms:\2>)")


def deterministic(data: bytes) -> bytes:
    """Setzt alle Zeitstempel auf einen festen Wert: Archiveintrag und `docProps/core.xml`.

    Ohne das sind zwei inhaltlich gleichen Dateien nicht bytegleich: der Archivkopf trägt die
    aktuelle Uhrzeit, und openpyxl schreibt den Zeitpunkt des Speicherns zusätzlich in
    `docProps/core.xml` (`modified` lässt sich dort nicht vorab setzen). Die Duplikaterkennung
    über den Hash hinge sonst am Zeitpunkt des Tests und fiele sporadisch durch.
    """
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            info = zipfile.ZipInfo(item.filename, date_time=FIXED_ZIP_TIME)
            info.compress_type = item.compress_type
            info.external_attr = item.external_attr
            body = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                body = CORE_TIME.sub(rb"\g<1>" + FIXED_ISO + rb"\g<3>", body)
            target.writestr(info, body)
    return out.getvalue()


def make_docx(blocks: list[tuple[str, str]], table: list[list[str]] | None = None) -> bytes:
    """blocks: ("h", "Überschrift") oder ("p", "Absatz")."""
    document = docx.Document()
    for kind, text in blocks:
        if kind == "h":
            document.add_heading(text, level=2)
        else:
            document.add_paragraph(text)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                grid.cell(r, c).text = value
    out = io.BytesIO()
    document.save(out)
    return deterministic(out.getvalue())


def make_xlsx(rows: list[list], sheet: str = "Anforderungen") -> bytes:
    book = openpyxl.Workbook()
    book.active.title = sheet
    book.properties.created = FIXED_MOMENT
    book.properties.modified = FIXED_MOMENT
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return deterministic(out.getvalue())


def make_pdf(pages: list[str]) -> bytes:
    """Kleines gültiges PDF mit Textschicht; eine leere Seite ergibt eine «Scan»-Seite ohne Text."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        page_id = len(objects) + 1
        kids.append(f"{page_id} 0 R")
        stream = b"BT /F1 12 Tf 72 720 Td (" + text.replace("(", "[").replace(")", "]").encode("latin-1") + b") Tj ET" if text else b""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode()
    body = b"%PDF-1.4\n"
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(body)
    body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    body += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    body += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return body


def add_zip_entry(data: bytes, name: str, content: bytes) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr(name, content)
    return out.getvalue()

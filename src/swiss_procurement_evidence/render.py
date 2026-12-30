"""Seitenbild einer PDF-Seite mit markierter Fundstelle (für das Nachweisprotokoll).

Gerendert wird bei Bedarf, nichts wird zusätzlich gespeichert.
"""
from __future__ import annotations

import io

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

SCALE = 1.5  # etwa 110 dpi: lesbar, aber nicht gross
SNIPPET = 60  # so viele Zeichen des Ankertextes werden gesucht


def page_png(pdf: bytes, page_number: int, highlight: str | None = None) -> tuple[bytes, bool]:
    """PNG der Seite (ab 1). Mit `highlight` wird der Anfang des Textes gelb markiert. Gibt (Bild, markiert) zurück."""
    document = pdfium.PdfDocument(pdf)
    try:
        if not 1 <= page_number <= len(document):
            raise ValueError("Seite nicht vorhanden.")
        page = document[page_number - 1]
        image = page.render(scale=SCALE).to_pil().convert("RGB")
        found = False
        if highlight:
            found = _mark(page, image, highlight)
        out = io.BytesIO()
        image.save(out, format="PNG", optimize=True)
        return out.getvalue(), found
    finally:
        document.close()


def _mark(page, image: Image.Image, text: str) -> bool:
    query = " ".join(text.split())[:SNIPPET]
    if not query:
        return False
    textpage = page.get_textpage()
    searcher = textpage.search(query)
    hit = searcher.get_next()
    if not hit:
        return False
    start, count = hit
    height = page.get_height()
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for index in range(start, start + count):
        left, bottom, right, top = textpage.get_charbox(index)
        if right <= left:
            continue
        draw.rectangle(
            (left * SCALE, (height - top) * SCALE, right * SCALE, (height - bottom) * SCALE), fill=(255, 230, 0, 110),
        )
    image.paste(Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB"))
    return True

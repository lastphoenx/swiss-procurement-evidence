"""Seitenbild und Nachweisprotokoll (HTML, Word). Brauchen kein Modell und laufen auch auf SQLite."""
import io

import docx
import pytest

from swiss_procurement_evidence import render, search
from tests.conftest import HEADERS, upload
from tests.factories import make_docx, make_pdf

TEXT = "Alle produktiven Daten müssen in der Schweiz gespeichert werden."


def anchors_of(client, project, body):
    url = f"/v1/projects/{project}/versions/{body['version_id']}/anchors"
    return client.get(url, headers=HEADERS).json()["anchors"]


def claim(anchor_id, quote, text="Die Daten bleiben in der Schweiz."):
    return {"text": text, "status": "supported", "evidence": [{"anchor_id": anchor_id, "quote": quote, "relation": "supports"}]}


def protocol(client, project, claims, allowed, **extra):
    body = {"title": "Nachweis zur Anforderung ANF-001", "claims": claims, "allowed_anchor_ids": allowed, **extra}
    return client.post(f"/v1/projects/{project}/protocol", json=body, headers=HEADERS)


def test_rrf_merges_rankings_and_breaks_ties_deterministically():
    merged = search.rrf([["a", "b", "c"], ["c", "a", "d"]])
    assert [name for name, _ in merged] == ["a", "c", "b", "d"]
    assert search.rrf([["x"], ["y"]])[0][0] == "x"  # Gleichstand: kleinere Kennung zuerst
    assert search.rrf([]) == []


def test_page_png_marks_the_text_and_reports_misses():
    pdf = make_pdf(["Alle Daten bleiben in der Schweiz", "Zweite Seite"])
    png, marked = render.page_png(pdf, 1, "Alle Daten bleiben in der Schweiz")
    assert png.startswith(b"\x89PNG") and marked is True
    plain, none = render.page_png(pdf, 1, "gibt es nicht im Dokument")
    assert none is False and plain != png
    with pytest.raises(ValueError):
        render.page_png(pdf, 3)
    from PIL import Image
    colours = Image.open(io.BytesIO(png)).convert("RGB").getcolors(maxcolors=100000)
    assert any(r > 230 and g > 200 and b < 200 for _, (r, g, b) in colours)  # gelbe Pixel


def test_anchor_image_endpoint(client, project):
    pdf = upload(client, project, make_pdf(["Alle Daten bleiben in der Schweiz"]), "a.pdf").json()
    anchor_id = anchors_of(client, project, pdf)[0]["anchor_id"]
    answer = client.get(f"/v1/projects/{project}/anchors/{anchor_id}/image", headers=HEADERS)
    assert answer.status_code == 200 and answer.content.startswith(b"\x89PNG") and answer.headers["x-marked"] == "true"
    assert answer.headers["cache-control"] == "no-store"
    text = upload(client, project, TEXT.encode(), "a.txt").json()
    text_anchor = anchors_of(client, project, text)[0]["anchor_id"]
    assert client.get(f"/v1/projects/{project}/anchors/{text_anchor}/image", headers=HEADERS).status_code == 404
    other = client.post("/v1/projects", json={"external_ref": "PRJ-2"}, headers=HEADERS).json()["id"]
    assert client.get(f"/v1/projects/{other}/anchors/{anchor_id}/image", headers=HEADERS).status_code == 404


def test_html_protocol_for_pdf_and_word(client, project):
    pdf = upload(client, project, make_pdf(["Alle Daten bleiben in der Schweiz"]), "a.pdf", title="Lastenheft (erfunden)").json()
    word = upload(client, project, make_docx([("h", "3 Betrieb"), ("p", TEXT), ("p", "Der Support ist werktags erreichbar.")]),
                  "b.docx", title="Betriebskonzept (erfunden)").json()
    pdf_anchor = anchors_of(client, project, pdf)[0]
    word_anchors = anchors_of(client, project, word)
    ids = [pdf_anchor["anchor_id"], word_anchors[1]["anchor_id"]]
    claims = [claim(ids[0], "Alle Daten bleiben in der Schweiz"), claim(ids[1], "in der Schweiz gespeichert werden")]
    result = protocol(client, project, claims, ids, prepared_by="KI-Entwurf", approved_by="Beschaffung (Rolle)", approved_on="2027-01-15")
    assert result.status_code == 200 and result.headers["content-type"].startswith("text/html")
    html = result.text
    assert "data:image/png;base64," in html and "Fundstelle gelb markiert" in html
    assert "Lastenheft (erfunden)" in html and "Betriebskonzept (erfunden)" in html and "Version 1" in html
    assert "<mark>" in html and "Auszug mit Nachbarabsätzen" in html and "3 Betrieb" in html
    assert html.count("Prüfung bestanden") == 2 and "KI-Entwurf" in html and "15.01.2027" in html
    assert "ohne KI-Modell geprüft" in html
    import hashlib

    assert hashlib.sha256(make_pdf(["x"])).hexdigest() not in html  # nur der Hash der echten Datei steht darin
    assert len(__import__("re").findall(r"<code>[0-9a-f]{64}</code>", html)) == 2


def test_protocol_escapes_everything_and_reports_failures(client, project):
    body = upload(client, project, "Hinweis <script>alert(1)</script> bleibt Text.".encode(), "a.txt", title="<b>Titel</b>").json()
    anchor_id = anchors_of(client, project, body)[0]["anchor_id"]
    claims = [claim(anchor_id, "<script>alert(1)</script>", text="Aussage <img src=x onerror=alert(2)>"),
              claim(anchor_id, "nicht im Text"), claim("fremd-v1-a001", "x")]
    html = protocol(client, project, claims, [anchor_id, "fremd-v1-a001"]).text
    assert "<script>" not in html and "&lt;script&gt;" in html and "<img src=x" not in html and "&lt;b&gt;Titel" in html
    assert "QUOTE_NOT_FOUND" in html and "UNKNOWN_ANCHOR" in html and "Ergebnis nicht verwenden" in html
    assert "Freigabe durch" not in html  # ohne Angaben keine Freigabezeile


def test_protocol_without_evidence_is_flagged_and_inputs_are_limited(client, project):
    open_claim = {"text": "Nur behauptet", "status": "insufficient", "evidence": []}
    assert "Kein Beleg angegeben" in protocol(client, project, [open_claim], []).text
    assert protocol(client, project, [open_claim] * 51, []).status_code == 422
    assert client.post(f"/v1/projects/{project}/protocol?format=pdf", json={"title": "x", "claims": [], "allowed_anchor_ids": []}, headers=HEADERS).status_code == 422
    assert client.post("/v1/projects/gibtsnicht/protocol", json={"title": "x", "claims": [], "allowed_anchor_ids": []},
                       headers=HEADERS).status_code == 404


def test_docx_protocol_has_text_and_picture(client, project):
    pdf = upload(client, project, make_pdf(["Alle Daten bleiben in der Schweiz"]), "a.pdf", title="Lastenheft (erfunden)").json()
    anchor_id = anchors_of(client, project, pdf)[0]["anchor_id"]
    url = f"/v1/projects/{project}/protocol?format=docx"
    body = {"title": "Nachweis", "claims": [claim(anchor_id, "Alle Daten bleiben in der Schweiz")], "allowed_anchor_ids": [anchor_id]}
    result = client.post(url, json=body, headers=HEADERS)
    assert result.status_code == 200 and "attachment" in result.headers["content-disposition"]
    document = docx.Document(io.BytesIO(result.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "Nachweis" in text and "Lastenheft (erfunden)" in text and "Prüfung bestanden" in text and "SHA-256" in text
    assert len(document.inline_shapes) == 1


def test_protocol_audit_has_counts_only(client, project, env):
    from swiss_procurement_evidence.models import AuditEvent
    from tests.conftest import raw_rows

    body = upload(client, project, TEXT.encode(), "a.txt").json()
    anchor_id = anchors_of(client, project, body)[0]["anchor_id"]
    protocol(client, project, [claim(anchor_id, "in der Schweiz")], [anchor_id])
    event = [e for e in raw_rows(env, AuditEvent) if e.action == "protokoll erzeugt"][0]
    assert event.detail == {"aussagen": 1, "belege": 1, "format": "html"} and TEXT not in str(event.detail)

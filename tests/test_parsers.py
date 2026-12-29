from swiss_procurement_evidence.parsers import Piece, docx_parser, normalize, pdf_parser, text_parser, xlsx_parser
from tests.factories import make_docx, make_pdf, make_xlsx


def test_docx_sections_paragraphs_and_table_rows():
    data = make_docx(
        [("h", "3.1 Datenhaltung"), ("p", "Alle Daten bleiben in der Schweiz."), ("p", "  "), ("h", "4 Betrieb"), ("p", "Der Support ist werktags erreichbar.")],
        table=[["Kriterium", "Wert"], ["Verfügbarkeit", "99,5 %"], ["", ""]],
    )
    pieces = docx_parser.parse(data)
    assert [(p.section, p.text) for p in pieces[:3]] == [
        ("3.1 Datenhaltung", "3.1 Datenhaltung"), ("3.1 Datenhaltung", "Alle Daten bleiben in der Schweiz."), ("4 Betrieb", "4 Betrieb"),
    ]
    row = [p for p in pieces if p.cell][0]
    assert row.text == "Kriterium: Verfügbarkeit; Wert: 99,5 %" and row.cell == "T1Z2" and row.section == "4 Betrieb"
    assert len([p for p in pieces if p.cell]) == 1  # leere Zeile entfällt


def test_xlsx_rows_use_header_and_keep_formulas():
    data = make_xlsx([["ID", "Anforderung", "Menge", "Summe"], ["A-1", "Mandantenfähig", 2, "=C2*10"], [None, None, None, None], ["A-2", "SAML 2.0", 1, 5]])
    pieces = xlsx_parser.parse(data)
    assert len(pieces) == 2
    assert pieces[0].section == "Anforderungen" and pieces[0].cell == "A2:D2"
    assert pieces[0].text.startswith("ID: A-1; Anforderung: Mandantenfähig; Menge: 2") and "Formel =C2*10" in pieces[0].text
    assert pieces[1].cell == "A4:D4" and "Summe: 5" in pieces[1].text


def test_pdf_pages_and_scan_detection():
    pieces, empty = pdf_parser.parse(make_pdf(["Alle Daten bleiben in der Schweiz", "", "Support werktags"]))
    assert [(p.page, p.text) for p in pieces] == [(1, "Alle Daten bleiben in der Schweiz"), (3, "Support werktags")] and empty == 1
    none, empty_all = pdf_parser.parse(make_pdf(["", ""]))
    assert none == [] and empty_all == 2


def test_text_and_sections():
    assert [p.text for p in text_parser.parse_text("Erster\nAbsatz\n\n\nZweiter Absatz\r\n".encode())] == ["Erster Absatz", "Zweiter Absatz"]
    pieces = text_parser.parse_sections([{"text": "Ziel", "section": "1 Ziele", "page": None}, {"text": "  ", "section": "2"}])
    assert [(p.section, p.text) for p in pieces] == [("1 Ziele", "Ziel")]


def test_long_pieces_are_split_without_loss():
    sentence = "Dies ist ein erfundener Satz über Beschaffung. "
    pieces = normalize([Piece(sentence * 100, section="X")])
    assert len(pieces) > 1 and all(len(p.text) <= 1500 and p.section == "X" for p in pieces)
    assert " ".join(p.text for p in pieces).count("erfundener") == 100
    assert [p.text for p in normalize([Piece("a" * 4000)])] == ["a" * 1500, "a" * 1500, "a" * 1000]

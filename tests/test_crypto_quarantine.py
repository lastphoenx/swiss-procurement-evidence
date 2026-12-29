import io
import os
import zipfile

import pytest

from swiss_procurement_evidence import crypto, quarantine
from swiss_procurement_evidence.errors import Rejected, TooLarge
from swiss_procurement_evidence.vault import Vault
from tests.factories import add_zip_entry, make_docx, make_pdf, make_xlsx


def test_encrypt_roundtrip_and_binding():
    key = crypto.generate_key()
    blob = crypto.encrypt_text(key, "Alle Daten bleiben in der Schweiz.", "anchor:a1")
    assert b"Schweiz" not in blob and crypto.decrypt_text(key, blob, "anchor:a1").startswith("Alle")
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_text(key, blob, "anchor:a2")  # an andere Zeile verschoben
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_text(crypto.generate_key(), blob, "anchor:a1")  # falscher Schlüssel


def test_master_key_file_checks(tmp_path):
    import base64

    good = tmp_path / "master.key"
    good.write_text(base64.b64encode(os.urandom(32)).decode())
    good.chmod(0o600)
    assert len(crypto.load_master_key(good)) == 32
    good.chmod(0o644)
    with pytest.raises(crypto.CryptoError):
        crypto.load_master_key(good)
    short = tmp_path / "short.key"
    short.write_text(base64.b64encode(b"zu kurz").decode())
    short.chmod(0o600)
    with pytest.raises(crypto.CryptoError):
        crypto.load_master_key(short)
    with pytest.raises(crypto.CryptoError):
        crypto.load_master_key(tmp_path / "gibt-es-nicht")


def test_vault_stores_only_inside_its_folder(tmp_path):
    vault = Vault(tmp_path)
    ref = vault.put("abcdef0123456789", "a" * 64, b"blob")
    assert ref == f"abcdef0123456789/{'a' * 64}.bin" and vault.get("abcdef0123456789", "a" * 64) == b"blob"
    with pytest.raises(ValueError):
        vault.put("../ausbruch", "a" * 64, b"x")
    with pytest.raises(ValueError):
        vault.get("abcdef0123456789", "../../etc/passwd")
    assert vault.erase_project("abcdef0123456789") == 1 and vault.erase_project("abcdef0123456789") == 0


def test_types_are_detected():
    assert quarantine.inspect(make_docx([("p", "Text")])) == "docx"
    assert quarantine.inspect(make_xlsx([["a"], ["b"]])) == "xlsx"
    assert quarantine.inspect(make_pdf(["Seite"])) == "pdf"
    assert quarantine.inspect("Absatz".encode(), "notiz.txt") == "txt"


@pytest.mark.parametrize("data,name,code", [
    (b"", "x.txt", "leer"),
    (b"MZ\x90\x00 ausfuehrbar", "x.exe", "format_nicht_unterstuetzt"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 altes Office", "x.doc", "format_nicht_unterstuetzt"),
    (b"%PDF-1.7\n/Encrypt 5 0 R\n", "x.pdf", "verschluesselt"),
    (b"kein zip", "x.docx", "format_nicht_unterstuetzt"),
])
def test_bad_inputs_are_rejected(data, name, code):
    with pytest.raises(Rejected) as error:
        quarantine.inspect(data, name)
    assert error.value.code == code


def test_macro_files_are_rejected():
    with pytest.raises(Rejected) as error:
        quarantine.inspect(add_zip_entry(make_docx([("p", "x")]), "word/vbaProject.bin", b"makro"), "x.docx")
    assert error.value.code == "makro"


def test_zip_bomb_and_size_limits():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<x/>")
        archive.writestr("word/document.xml", b"0" * (20 * 1024 * 1024))  # winzig komprimiert
    with pytest.raises(Rejected) as error:
        quarantine.inspect(out.getvalue(), "x.docx")
    assert error.value.code == "archiv_zu_gross"
    with pytest.raises(TooLarge):
        quarantine.inspect(b"x" * 2000, "x.txt", max_bytes=1000)


def test_zip_without_office_content_is_rejected():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("daten.csv", "a;b")
    with pytest.raises(Rejected):
        quarantine.inspect(out.getvalue(), "x.zip")

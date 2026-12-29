"""Eingangsprüfung: Typ, Grösse, Archivgrenzen, Makros, Verschlüsselung. Es wird nichts ausgeführt und nichts entpackt."""
from __future__ import annotations

import io
import zipfile

from .errors import Rejected, TooLarge

MAX_ENTRIES = 5000
MAX_UNCOMPRESSED = 300 * 1024 * 1024
MAX_RATIO = 200


def inspect(
    data: bytes, filename: str = "", *, max_bytes: int = 50 * 1024 * 1024,
    max_uncompressed: int = MAX_UNCOMPRESSED, max_ratio: int = MAX_RATIO,
) -> str:
    """Gibt `docx`, `xlsx`, `pdf` oder `txt` zurück oder lehnt die Datei ab."""
    if not data:
        raise Rejected("Die Datei ist leer.", "leer")
    if len(data) > max_bytes:
        raise TooLarge(f"Die Datei ist grösser als {max_bytes // (1024 * 1024)} MB.", "zu_gross")
    if data.startswith(b"%PDF-"):
        if b"/Encrypt" in data:
            raise Rejected("Verschlüsselte PDF-Dateien werden nicht angenommen.", "verschluesselt")
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return _inspect_zip(data, max_uncompressed, max_ratio)
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise Rejected(
            "Alte Office-Formate (doc, xls) werden nicht angenommen; bitte als docx oder xlsx speichern.",
            "format_nicht_unterstuetzt",
        )
    if filename.lower().endswith((".txt", ".md")):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise Rejected("Textdatei ist nicht UTF-8.", "format_nicht_unterstuetzt") from error
        return "txt"
    raise Rejected(
        "Dateityp wird nicht unterstützt (erlaubt: docx, xlsx, pdf mit Textschicht, txt).", "format_nicht_unterstuetzt"
    )


def _inspect_zip(data: bytes, max_uncompressed: int, max_ratio: int) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entries = archive.infolist()
    except zipfile.BadZipFile as error:
        raise Rejected("Archiv ist beschädigt.", "format_nicht_unterstuetzt") from error
    if len(entries) > MAX_ENTRIES:
        raise Rejected("Archiv enthält zu viele Einträge.", "archiv_zu_gross")
    total = sum(entry.file_size for entry in entries)
    if total > max_uncompressed or total > max_ratio * max(len(data), 1):
        raise Rejected("Archiv entpackt sich auf eine unzulässige Grösse (möglicherweise Zip-Bombe).", "archiv_zu_gross")
    names = [entry.filename.lower() for entry in entries]
    if any(entry.flag_bits & 0x1 for entry in entries):
        raise Rejected("Verschlüsselte Archive werden nicht angenommen.", "verschluesselt")
    if any(name.endswith("vbaproject.bin") or name.endswith(".bin") and "vba" in name for name in names):
        raise Rejected("Dateien mit Makros werden nicht angenommen.", "makro")
    if "[content_types].xml" not in names:
        raise Rejected("Kein gültiges Office-Dokument.", "format_nicht_unterstuetzt")
    if any(name.startswith("word/") for name in names):
        return "docx"
    if any(name.startswith("xl/") for name in names):
        return "xlsx"
    raise Rejected("Office-Format wird nicht unterstützt (erlaubt: docx, xlsx).", "format_nicht_unterstuetzt")

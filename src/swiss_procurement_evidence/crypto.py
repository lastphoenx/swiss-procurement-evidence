"""Verschlüsselung pro Projekt (AES-256-GCM).

Der Hauptschlüssel liegt in einer Datei, der Datenschlüssel je Projekt in der Datenbank (vom Hauptschlüssel umhüllt).
Schlüssel löschen = Inhalt unlesbar (Crypto-Shredding).
"""
from __future__ import annotations

import base64
import binascii
import os
import stat
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE = 12


class CryptoError(Exception):
    pass


def generate_key() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def load_master_key(path: str | Path) -> bytes:
    """Liest den Hauptschlüssel (Base64 von 32 Bytes). Die Datei darf nur für den Besitzer lesbar sein."""
    file = Path(path)
    try:
        mode = file.stat().st_mode
        raw = file.read_text(encoding="ascii").strip()
    except OSError as error:
        raise CryptoError("Hauptschlüssel-Datei nicht lesbar.") from error
    if os.name == "posix" and mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise CryptoError("Hauptschlüssel-Datei ist für andere lesbar (erwartet: chmod 600).")
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as error:
        raise CryptoError("Hauptschlüssel ist kein gültiges Base64.") from error
    if len(key) != 32:
        raise CryptoError("Hauptschlüssel muss 32 Bytes lang sein.")
    return key


def encrypt(key: bytes, plaintext: bytes, aad: str) -> bytes:
    nonce = os.urandom(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad.encode("utf-8"))


def decrypt(key: bytes, blob: bytes, aad: str) -> bytes:
    try:
        return AESGCM(key).decrypt(blob[:NONCE], blob[NONCE:], aad.encode("utf-8"))
    except (InvalidTag, ValueError) as error:
        raise CryptoError("Entschlüsselung fehlgeschlagen (falscher Schlüssel oder veränderte Daten).") from error


def encrypt_text(key: bytes, text: str, aad: str) -> bytes:
    return encrypt(key, text.encode("utf-8"), aad)


def decrypt_text(key: bytes, blob: bytes, aad: str) -> str:
    return decrypt(key, blob, aad).decode("utf-8")

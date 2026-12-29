"""Pseudonymisierung vor dem Speichern: Firmennamen aus der Liste der Anwendung, optional Personen (swiss-pii-anonymizer)."""
from __future__ import annotations

from collections.abc import Mapping

from .errors import ServiceError


class PiiMissing(ServiceError):
    status, code = 501, "pii_nicht_installiert"


def _load():
    try:
        import swiss_pii_anonymizer as pii
    except ImportError as error:
        raise PiiMissing("Für die Pseudonymisierung fehlt das Paket swiss-pii-anonymizer (Extra «pii»).") from error
    if not hasattr(pii, "replace_terms"):
        raise PiiMissing("swiss-pii-anonymizer ist zu alt (benötigt die Funktion replace_terms).")
    return pii


def apply(text: str, terms: Mapping[str, str], detect_pii: bool) -> tuple[str, int, int]:
    """Gibt (Text, ersetzte Begriffe, erkannte personenbezogene Angaben) zurück."""
    if not terms and not detect_pii:
        return text, 0, 0
    pii = _load()
    if detect_pii:
        result = pii.anonymize(text, terms=dict(terms) or None)
        return result.text, len(result.term_replacements), len(result.findings)
    result = pii.replace_terms(text, terms)
    return result.text, len(result.replacements), 0


def check_available(terms: Mapping[str, str], detect_pii: bool) -> None:
    """Früh prüfen, damit ein Import nicht halb durchläuft."""
    if terms or detect_pii:
        _load()

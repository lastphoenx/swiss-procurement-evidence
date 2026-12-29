"""Fehler, die die API in saubere Antworten übersetzt."""
from __future__ import annotations


class ServiceError(Exception):
    status = 400
    code = "fehler"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotFound(ServiceError):
    status, code = 404, "nicht_gefunden"


class Gone(ServiceError):
    status, code = 410, "geloescht"


class Conflict(ServiceError):
    status, code = 409, "konflikt"


class Forbidden(ServiceError):
    status, code = 403, "nicht_erlaubt"


class Rejected(ServiceError):
    """Datei oder Eingabe wurde abgelehnt (Quarantäne, ungültiger Inhalt)."""

    status, code = 422, "abgelehnt"


class TooLarge(ServiceError):
    status, code = 413, "zu_gross"

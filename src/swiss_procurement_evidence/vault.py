"""Dateiablage: Originale liegen verschlüsselt unter `<Datenordner>/<Projekt>/<sha256>.bin`."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

_ID = re.compile(r"^[0-9a-f]{8,64}$")


class Vault:
    def __init__(self, data_dir: str | Path):
        self.root = Path(data_dir).resolve()

    def _project_dir(self, project_id: str) -> Path:
        if not _ID.match(project_id):
            raise ValueError("ungültige Projektkennung")
        return self.root / project_id

    def put(self, project_id: str, sha256: str, blob: bytes) -> str:
        if not _ID.match(sha256):
            raise ValueError("ungültiger Hash")
        folder = self._project_dir(project_id)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = folder / f"{sha256}.bin"
        target.write_bytes(blob)
        target.chmod(0o600)
        return f"{project_id}/{sha256}.bin"

    def get(self, project_id: str, sha256: str) -> bytes:
        if not _ID.match(sha256):
            raise ValueError("ungültiger Hash")
        return (self._project_dir(project_id) / f"{sha256}.bin").read_bytes()

    def erase_project(self, project_id: str) -> int:
        """Löscht alle Dateien des Projekts. Gibt die Anzahl zurück."""
        folder = self._project_dir(project_id)
        if not folder.is_dir() or folder.parent != self.root:
            return 0
        count = sum(1 for item in folder.iterdir() if item.is_file())
        shutil.rmtree(folder)
        return count

"""Erzeugt den Hauptschlüssel (32 Zufallsbytes, Base64) in eine neue Datei mit Rechten 600. Überschreibt nie.

    python3 scripts/make_master_key.py .secrets/master.key

Die Datei gehört in die Datensicherung (getrennt von der Datenbank) und nie ins Repository. Ohne sie sind alle Inhalte unlesbar.
"""
import base64
import os
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    target = Path(sys.argv[1])
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("Die Datei existiert schon und wird nicht überschrieben.")
        return 1
    with os.fdopen(descriptor, "w") as handle:
        handle.write(base64.b64encode(os.urandom(32)).decode() + "\n")
    print(f"Hauptschlüssel geschrieben: {target} (Rechte 600). In die Sicherung aufnehmen, nie ins Repository.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

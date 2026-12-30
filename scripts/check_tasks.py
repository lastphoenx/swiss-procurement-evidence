"""Misst die vier KI-Aufgaben gegen das echte Modell mit erfundenen Unterlagen. Es wird nichts gespeichert (Wegwerf-Datenbank).

Aufruf (Adresse und Schlüssel aus der Umgebung, nie im Repository):
    SPE_LLM_URL=... SPE_ALLOWED_HOSTS=... SPE_CHAT_MODEL=... SPE_EMBED_MODEL=... python scripts/check_tasks.py
Optional: SPE_PROFILE_FILE (Profil), SPE_THINKING=1|0. Ausgegeben werden nur Zahlen: wie viele Vorschläge die Prüfung bestanden
haben, wie viele verworfen wurden und welche Prüfungen angeschlagen haben. Die Adresse wird nicht ausgegeben.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from swiss_procurement_evidence import crypto, profile  # noqa: E402
from swiss_procurement_evidence.app import create_app  # noqa: E402
from swiss_procurement_evidence.config import Settings  # noqa: E402
from swiss_procurement_evidence.db import make_engine, make_sessionmaker  # noqa: E402
from swiss_procurement_evidence.gateway import OpenAICompatGateway  # noqa: E402
from swiss_procurement_evidence.models import Base  # noqa: E402
from swiss_procurement_evidence.schemas import DataClass  # noqa: E402
from swiss_procurement_evidence.store import Context  # noqa: E402
from swiss_procurement_evidence.vault import Vault  # noqa: E402

TOKEN = "messung-erfunden"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
SOURCE = [
    "Das System muss alle produktiven Daten ausschliesslich in der Schweiz speichern.",
    "Der Support ist an Werktagen von 8 bis 17 Uhr erreichbar. Die Reaktionszeit beträgt höchstens 4 Stunden.",
    "Die Anmeldung erfolgt über das zentrale Single Sign-on der Organisation. Lokale Benutzerkonten sind nicht zulässig.",
    "Datensicherungen werden täglich erstellt und 30 Tage aufbewahrt. Die Wiederherstellung wird jährlich getestet.",
    "Die Verfügbarkeit beträgt mindestens 99,5 Prozent pro Monat, geplante Wartungsfenster ausgenommen.",
    "Alle Zugriffe auf Personendaten werden protokolliert. Die Protokolle werden 12 Monate aufbewahrt.",
]
# Erfundene Anbieterfragen. F1 und F5 sind absichtlich ähnlich; F3 und F6 lassen sich nicht aus der Quelle beantworten.
QUESTIONS = [
    {"ref": "F1", "text": "Müssen die produktiven Daten in der Schweiz gespeichert werden?"},
    {"ref": "F2", "text": "Ist der Support auch nachts erreichbar?"},
    {"ref": "F3", "text": "Wie viele Sprachen muss die Oberfläche unterstützen?"},
    {"ref": "F4", "text": "Wie lange werden Datensicherungen aufbewahrt?"},
    {"ref": "F5", "text": "Dürfen produktive Daten ausserhalb der Schweiz liegen?"},
    {"ref": "F6", "text": "Gibt es eine Möglichkeit, lokale Benutzerkonten für Gäste einzurichten?"},
]
REQUIREMENTS = [
    {"ref": "R1", "text": "Daten werden nur in der Schweiz gespeichert."},
    {"ref": "R2", "text": "Der Support ist rund um die Uhr erreichbar."},
    {"ref": "R3", "text": "Die Verfügbarkeit beträgt mindestens 99,5 Prozent."},
    {"ref": "R4", "text": "Die Anwendung unterstützt Mehrsprachigkeit in fünf Sprachen."},
]


def report(name: str, body: dict) -> None:
    states = {}
    for item in body["items"]:
        states[item["status"]] = states.get(item["status"], 0) + 1
    kinds = {}
    for item in body["items"]:
        if item.get("answer_kind"):
            kinds[item["answer_kind"]] = kinds.get(item["answer_kind"], 0) + 1
    if kinds:
        print(f"  Antwortarten {kinds}, Gruppen {[c['refs'] for c in body.get('clusters', [])]}, "
              f"Hinweise {[h['code'] for h in body.get('hints', [])]}")
    print(f"{name}: Modus {body['mode']}, Ergebnisse {len(body['items'])} {states}, verworfen {body['dropped']}, "
          f"Prüfungen {body['issue_counts'] or 'keine Beanstandung'}")


def main() -> int:
    settings = Settings.from_env()
    gateway = OpenAICompatGateway(
        settings.llm_url, settings.chat_model, settings.embed_model, settings.allowed_hosts, settings.api_key
    )
    task_profile = profile.load()
    # Die Messfragen sind erfunden, also K0; die Vorgabe K1 für freigegebene Fragen würde ein K0-Modell sperren.
    task_profile = task_profile.model_copy(update={"question_class": DataClass.K0})
    thinking = {"1": True, "0": False}.get(os.environ.get("SPE_THINKING", ""))
    if thinking is not None:
        task_profile = task_profile.model_copy(update={"thinking": thinking})
    with tempfile.TemporaryDirectory() as folder:
        engine = make_engine(f"sqlite:///{folder}/t.db")
        Base.metadata.create_all(engine)
        sessions, master, vault = make_sessionmaker(engine), crypto.generate_key(), Vault(Path(folder) / "data")

        @contextmanager
        def open_context():
            with sessions() as db:
                yield Context(db=db, master_key=master, vault=vault, gateway=gateway, embed_model=settings.embed_model,
                              policy=settings.policy, profile=task_profile)

        client = TestClient(create_app(TOKEN, open_context))
        project = client.post("/v1/projects", json={"external_ref": "MESSUNG"}, headers=HEADERS).json()["id"]
        meta = {"kind": "pflichtenheft", "data_class": "K0", "title": "Erfundene Unterlage"}
        client.post(f"/v1/projects/{project}/documents", data={"meta": json.dumps(meta)},
                    files={"file": ("a.txt", "\n\n".join(SOURCE).encode())}, headers=HEADERS)
        base = f"/v1/projects/{project}/tasks"
        for name, task, body in (
            ("Ableiten", "derive_requirements", {}),
            ("Prüfen", "check_requirements", {"requirements": REQUIREMENTS}),
            ("Fragen", "answer_question", {"questions": QUESTIONS, "released": True}),
            ("Entwerfen", "draft_section", {"title": "Betrieb und Sicherheit", "purpose": "Datenhaltung, Support, Sicherung"}),
        ):
            answer = client.post(f"{base}/{task}", json=body, headers=HEADERS)
            if answer.status_code != 200:
                print(f"{name}: Fehler {answer.status_code} {answer.json().get('code')}")
                continue
            report(name, answer.json())
    print("Erwartung bei «Fragen»: F1 bestaetigt oder praezisiert, F2 praezisiert (nur Werktage), F3 offen, F4 praezisiert, "
          "F5 wie F1 und in derselben Gruppe, F6 offen oder aenderung_noetig.")
    print("Erwartung bei «Prüfen»: R1 und R3 belegt, R2 widerspruch oder unbelegt, R4 unbelegt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

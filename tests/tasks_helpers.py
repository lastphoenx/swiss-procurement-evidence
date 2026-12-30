"""Hilfen für die Tests der KI-Aufgaben: synthetische Quellen, vorbereitete Modell-Antworten."""
from swiss_procurement_evidence.gateway import FakeGateway
from swiss_procurement_evidence.policy import Policy
from swiss_procurement_evidence.profile import Profile
from swiss_procurement_evidence.schemas import DataClass
from tests.conftest import HEADERS, upload

LINES = [
    "Alle produktiven Daten müssen in der Schweiz gespeichert werden.",
    "Der Support ist werktags von 8 bis 17 Uhr erreichbar.",
    "Die Anmeldung erfolgt über das zentrale Single Sign-on der Universität.",
    "Backups werden täglich erstellt und 30 Tage aufbewahrt.",
]


def setup_model(env, responses, profile=None, max_class=DataClass.K0):
    gateway = FakeGateway(responses, dims=1024)
    env["extras"].update(gateway=gateway, embed_model="fake-embed", policy=Policy(max_class=max_class),
                         profile=profile or Profile())
    return gateway


def source(client, project, lines=LINES, **meta):
    body = upload(client, project, "\n\n".join(lines).encode(), "a.txt", **meta).json()
    url = f"/v1/projects/{project}/versions/{body['version_id']}/anchors"
    return [a["anchor_id"] for a in client.get(url, headers=HEADERS).json()["anchors"]]


def quote(anchor_id, text, relation="supports"):
    return {"anchor_id": anchor_id, "quote": text, "relation": relation}


def run(client, project, task, **body):
    return client.post(f"/v1/projects/{project}/tasks/{task}", json=body, headers=HEADERS)


def derived(text, evidence, category="sicherheit", obligation="muss"):
    return {"text": text, "category": category, "obligation": obligation, "evidence": evidence}


def answer(ref, kind, text="", evidence=(), change=""):
    return {"ref": ref, "kind": kind, "answer": text, "change": change, "evidence": list(evidence)}


def ask(client, project, questions, released=True, **body):
    """Fragen als [(ref, text)]; `released` ist die Bestätigung der Anwendung (anonymisiert, geprüft, freigegeben)."""
    items = [{"ref": ref, "text": text} for ref, text in questions]
    return run(client, project, "answer_question", questions=items, released=released, **body)

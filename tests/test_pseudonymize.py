"""Anonymisierungs-Entwurf für Texte der Anwendung. Das Paket swiss-pii-anonymizer wird durch eine Attrappe ersetzt."""
from swiss_procurement_evidence import pseudo
from swiss_procurement_evidence.models import AuditEvent
from tests.conftest import HEADERS, raw_rows


class Result:
    def __init__(self, text, terms=0, findings=0):
        self.text, self.replacements, self.term_replacements, self.findings = text, [0] * terms, [0] * terms, [0] * findings


class FakePii:
    @staticmethod
    def replace_terms(text, terms):
        for name, to in terms.items():
            text = text.replace(name, to)
        return Result(text, terms=len(terms))

    @staticmethod
    def anonymize(text, terms=None):
        text = text.replace("Erika Muster", "[PERSON]")
        for name, to in (terms or {}).items():
            text = text.replace(name, to)
        return Result(text, terms=len(terms or {}), findings=1)


def post(client, project, **body):
    return client.post(f"/v1/projects/{project}/pseudonymize", json=body, headers=HEADERS)


def test_terms_and_persons_are_replaced_and_nothing_is_stored(client, project, env, monkeypatch):
    monkeypatch.setattr(pseudo, "_load", lambda: FakePii)
    body = post(client, project, texts=[{"ref": "F1", "text": "Die Alpha AG fragt, ob Erika Muster zuständig ist."}],
                terms={"Alpha AG": "Anbieter 1"}).json()
    assert body["draft"] is True and body["items"][0]["ref"] == "F1"
    assert body["items"][0]["text"] == "Die Anbieter 1 fragt, ob [PERSON] zuständig ist."
    assert body["items"][0]["pii_hits"] == 1
    event = [e for e in raw_rows(env, AuditEvent) if e.action == "pseudonymisiert"][0]
    assert event.detail["texte"] == 1 and "Alpha" not in str(event.detail) and "Muster" not in str(event.detail)
    assert client.get(f"/v1/projects/{project}/documents", headers=HEADERS).json() == {"documents": []}


def test_terms_only_without_person_detection(client, project, monkeypatch):
    monkeypatch.setattr(pseudo, "_load", lambda: FakePii)
    body = post(client, project, texts=[{"ref": "F1", "text": "Alpha AG und Erika Muster"}], terms={"Alpha AG": "Anbieter 1"},
                detect_pii=False).json()
    assert body["items"][0]["text"] == "Anbieter 1 und Erika Muster"  # Personen werden nur auf Wunsch erkannt


def test_missing_package_is_reported_and_bad_requests_are_rejected(client, project, monkeypatch):
    monkeypatch.setattr(pseudo, "_load", lambda: (_ for _ in ()).throw(pseudo.PiiMissing("fehlt")))
    refused = post(client, project, texts=[{"ref": "F1", "text": "Text"}])
    assert refused.status_code == 501 and refused.json()["code"] == "pii_nicht_installiert"
    assert post(client, project, texts=[]).status_code == 422
    assert post(client, project, texts=[{"ref": "F1", "text": "x" * 2001}]).status_code == 422
    assert client.post("/v1/projects/gibtsnicht/pseudonymize", json={"texts": [{"ref": "A", "text": "x"}]},
                       headers=HEADERS).status_code == 404
    assert client.post(f"/v1/projects/{project}/pseudonymize", json={"texts": [{"ref": "A", "text": "x"}]}).status_code == 401

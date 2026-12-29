import pytest

from swiss_procurement_evidence import embedding, pseudo
from swiss_procurement_evidence.config import ServiceSettings
from swiss_procurement_evidence.gateway import FakeGateway
from swiss_procurement_evidence.schemas import DataClass
from tests.conftest import HEADERS, raw_rows, upload

pii = pytest.importorskip("swiss_pii_anonymizer")
needs_terms = pytest.mark.skipif(not hasattr(pii, "replace_terms"), reason="swiss-pii-anonymizer ohne replace_terms")

TEXT = "Die Alpha Software AG bietet die Lösung an. Kontakt: info@alpha.example.org."


@needs_terms
def test_terms_are_replaced_before_storage_and_original_stays_encrypted(client, project, env):
    from swiss_procurement_evidence.models import Anchor, AuditEvent

    body = upload(client, project, TEXT.encode(), "o.txt", kind="offerte", data_class="K2", terms={"Alpha Software AG": "Lieferant 1", "alpha.example.org": "Lieferant 1"}).json()
    assert body["pseudonymized"] is True and body["term_replacements"] == 2 and body["pii_findings"] == 0
    anchor = client.get(f"/v1/projects/{project}/versions/{body['version_id']}/anchors", headers=HEADERS).json()["anchors"][0]
    assert anchor["text"] == "Die Lieferant 1 bietet die Lösung an. Kontakt: info@Lieferant 1."
    assert all(b"Alpha" not in row.text for row in raw_rows(env, Anchor))
    event = [e for e in raw_rows(env, AuditEvent) if e.action == "dokument importiert"][0]
    assert event.detail["begriffe"] == 2 and "Alpha" not in str(event.detail)


def test_pii_detection_path_uses_the_anonymizer(client, project, monkeypatch):
    class Result:
        text = "Ansprechperson [PERSON]."
        findings = [object()]
        term_replacements = []

    monkeypatch.setattr(pii, "anonymize", lambda text, terms=None: Result())
    body = upload(client, project, b"Ansprechperson Erika Muster.", "o.txt", pseudonymize=True).json()
    assert body["pii_findings"] == 1
    anchors = client.get(f"/v1/projects/{project}/versions/{body['version_id']}/anchors", headers=HEADERS).json()["anchors"]
    assert anchors[0]["text"] == "Ansprechperson [PERSON]."


def test_missing_package_is_reported_not_swallowed(client, project, monkeypatch):
    monkeypatch.setattr(pseudo, "_load", lambda: (_ for _ in ()).throw(pseudo.PiiMissing("fehlt")))
    result = upload(client, project, b"Text", "o.txt", pseudonymize=True)
    assert result.status_code == 501 and result.json()["code"] == "pii_nicht_installiert"
    assert client.get(f"/v1/projects/{project}/documents", headers=HEADERS).json() == {"documents": []}  # nichts halb importiert


def test_embedding_shrinks_and_prefixes_questions():
    gateway = FakeGateway(dims=2560)
    docs = embedding.embed_documents(gateway, ["Alle Daten bleiben in der Schweiz."])
    assert len(docs[0]) == 1024 and abs(sum(x * x for x in docs[0]) - 1) < 1e-9
    plain = gateway.embed(["Wo liegen die Daten?"])[0]
    asked = embedding.embed_queries(gateway, ["Wo liegen die Daten?"])[0]
    assert len(asked) == 1024 and asked != embedding.shrink(plain)
    assert embedding.EMBED_INSTRUCTION.endswith("Query: ") and embedding.EMBED_DIMS == 1024


def test_service_settings_from_env():
    env = {"SPE_DATABASE_URL": "sqlite://", "SPE_MASTER_KEY_FILE": "/x", "SPE_DATA_DIR": "/y", "SPE_SERVICE_TOKEN": "t"}
    settings = ServiceSettings.from_env(env)
    assert settings.max_upload_mb == 50 and settings.max_store_class == DataClass.K2
    with pytest.raises(ValueError) as error:
        ServiceSettings.from_env({})
    assert "SPE_SERVICE_TOKEN" in str(error.value)

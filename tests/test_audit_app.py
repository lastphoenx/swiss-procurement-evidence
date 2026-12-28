from datetime import datetime, timezone

from fastapi.testclient import TestClient

from swiss_procurement_evidence.anchors import anchors_from_sections, text_hash
from swiss_procurement_evidence.app import create_app
from swiss_procurement_evidence.audit import build_record
from swiss_procurement_evidence.schemas import Claim, Evidence, Issue, Relation

ANCHOR = anchors_from_sections("LH", "v1", [("3.1", "Alle Daten bleiben in der Schweiz.")])[0]
CLAIM = Claim(text="Daten bleiben in der Schweiz.", status="supported",
              evidence=[Evidence(anchor_id=ANCHOR.anchor_id, quote="bleiben in der Schweiz", relation=Relation.supports)])


def test_anchor_has_stable_id_and_hash():
    assert ANCHOR.anchor_id == "LH-v1-a001" and ANCHOR.text_hash == text_hash("alle  Daten bleiben in der Schweiz.")


def test_audit_record_has_hashes_but_no_content():
    record = build_record(run_id="r1", task="qa", prompt_version="p1", chat_model="m", embed_model=None,
                          input_texts=[ANCHOR.text], claims=[CLAIM], issues=[Issue(code="QUOTE_NOT_FOUND", claim_index=0)],
                          now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    dumped = record.model_dump_json()
    assert "Schweiz" not in dumped and record.issue_codes == ["QUOTE_NOT_FOUND"] and record.decision == "draft"
    again = build_record(run_id="r1", task="qa", prompt_version="p1", chat_model="m", embed_model=None,
                         input_texts=[ANCHOR.text], claims=[CLAIM], issues=[], now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert again.output_hash == record.output_hash and again.input_hashes == record.input_hashes


def body(claim=CLAIM, allowed=None):
    return {"claims": [claim.model_dump(mode="json")], "anchors": [ANCHOR.model_dump(mode="json")],
            "allowed_anchor_ids": [ANCHOR.anchor_id] if allowed is None else allowed}


def test_api_health_needs_no_token_but_validate_does():
    client = TestClient(create_app("geheim-token"))
    assert client.get("/v1/health").json()["schema_version"] == "1"
    assert client.post("/v1/validate", json=body()).status_code == 401
    assert client.post("/v1/validate", json=body(), headers={"Authorization": "Bearer falsch"}).status_code == 401


def test_api_validate_ok_and_blocked():
    client = TestClient(create_app("geheim-token"))
    headers = {"Authorization": "Bearer geheim-token"}
    ok = client.post("/v1/validate", json=body(), headers=headers).json()
    assert ok == {"issues": [], "blocked": False}
    blocked = client.post("/v1/validate", json=body(allowed=[]), headers=headers).json()
    assert blocked["blocked"] is True and blocked["issues"][0]["code"] == "UNAUTHORIZED_ANCHOR"


def test_api_rejects_unknown_fields_and_missing_token_config():
    client = TestClient(create_app("t"))
    bad = {**body(), "extra": 1}
    assert client.post("/v1/validate", json=bad, headers={"Authorization": "Bearer t"}).status_code == 422
    assert TestClient(create_app(None)).post("/v1/validate", json=body()).status_code == 503

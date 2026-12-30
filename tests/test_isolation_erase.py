import pytest

from swiss_procurement_evidence import docstore
from swiss_procurement_evidence.errors import NotFound
from swiss_procurement_evidence.models import Anchor, AuditEvent, Document, DocumentVersion, Project
from swiss_procurement_evidence.store import project_key
from tests.conftest import HEADERS, key_rows, raw_rows, upload

SECRET_TEXT = "Das Budget des Vorhabens ist vertraulich erfunden."


def second_project(client):
    return client.post("/v1/projects", json={"external_ref": "PRJ-2"}, headers=HEADERS).json()["id"]


def test_other_project_cannot_see_anchors_or_documents(client, project):
    mine = upload(client, project, SECRET_TEXT.encode(), "a.txt").json()
    other = second_project(client)
    anchor_id = client.get(f"/v1/projects/{project}/versions/{mine['version_id']}/anchors", headers=HEADERS).json()["anchors"][0]["anchor_id"]
    assert client.get(f"/v1/projects/{other}/anchors/{anchor_id}", headers=HEADERS).status_code == 404
    assert client.get(f"/v1/projects/{other}/versions/{mine['version_id']}/anchors", headers=HEADERS).status_code == 404
    assert client.get(f"/v1/projects/{other}/documents", headers=HEADERS).json() == {"documents": []}
    # Ein fremdes Dokument lässt sich nicht erweitern und eine fremde Version nicht als «ersetzt» angeben
    assert upload(client, other, b"x", "b.txt", document_id=mine["document_id"]).status_code == 404
    assert upload(client, other, b"x", "b.txt", supersedes_version_id=mine["version_id"]).status_code == 404
    # Validierung: der fremde Anker ist «unbekannt», nie lesbar
    claim = {"text": "x", "status": "supported", "evidence": [{"anchor_id": anchor_id, "quote": "Budget", "relation": "supports"}]}
    result = client.post(f"/v1/projects/{other}/validate", json={"claims": [claim], "allowed_anchor_ids": [anchor_id]}, headers=HEADERS).json()
    assert result["blocked"] is True and result["issues"][0]["code"] == "UNKNOWN_ANCHOR"


def test_store_layer_filters_by_project(client, project, env):
    mine = upload(client, project, SECRET_TEXT.encode(), "a.txt").json()
    other = second_project(client)
    with env["open"]() as ctx:
        assert docstore.anchors_by_ids(ctx, other, [f"{mine['document_id']}-v1-a001"]) == {}
        assert docstore.list_documents(ctx, other) == []
        with pytest.raises(NotFound):
            docstore.page_anchors(ctx, other, mine["version_id"], 0, 10)
        assert len(docstore.anchors_by_ids(ctx, project, [f"{mine['document_id']}-v1-a001"])) == 1


def test_each_project_has_its_own_key(client, project, env):
    other = second_project(client)
    with env["open"]() as ctx:
        assert project_key(ctx, project) != project_key(ctx, other)


def test_erase_removes_content_key_and_files_but_keeps_audit(client, project, env):
    upload(client, project, SECRET_TEXT.encode(), "a.txt")
    survivor = second_project(client)
    upload(client, survivor, b"Anderes Projekt bleibt.", "b.txt")
    assert len(list((env["tmp"] / "data").rglob("*.bin"))) == 2
    result = client.delete(f"/v1/projects/{project}", headers=HEADERS).json()
    assert result == {"status": "geloescht", "bereits": False, "index": 0, "anker": 1, "dateien": 1}
    assert client.get(f"/v1/projects/{project}/documents", headers=HEADERS).status_code == 410
    assert upload(client, project, b"neu", "c.txt").status_code == 410
    assert [r.project_id for r in key_rows(env)] == [survivor]
    assert {a.project_id for a in raw_rows(env, Anchor)} == {survivor}
    assert {d.project_id for d in raw_rows(env, Document)} == {survivor} and {v.project_id for v in raw_rows(env, DocumentVersion)} == {survivor}
    assert len(list((env["tmp"] / "data").rglob("*.bin"))) == 1
    assert client.get(f"/v1/projects/{survivor}/documents", headers=HEADERS).status_code == 200
    erased = [p for p in raw_rows(env, Project) if p.id == project][0]
    assert erased.status == "geloescht" and erased.erased_at is not None
    actions = [(e.action, e.detail) for e in raw_rows(env, AuditEvent) if e.object_id == project]
    assert ("projekt geloescht", {"index": 0, "anker": 1, "dateien": 1, "freigabe": False}) in actions
    assert not any(SECRET_TEXT in str(e.detail) for e in raw_rows(env, AuditEvent))
    assert client.delete(f"/v1/projects/{project}", headers=HEADERS).json()["bereits"] is True
    again = client.post("/v1/projects", json={"external_ref": "PRJ-1"}, headers=HEADERS)
    assert again.status_code == 410  # Referenz einer gelöschten Akte wird nicht wiederverwendet


def test_retention_blocks_erase_until_released(client):
    project = client.post("/v1/projects", json={"external_ref": "PRJ-R", "retain_until": "2999-01-01"}, headers=HEADERS).json()["id"]
    blocked = client.delete(f"/v1/projects/{project}", headers=HEADERS)
    assert blocked.status_code == 409 and blocked.json()["code"] == "aufbewahrung"
    assert client.get(f"/v1/projects/{project}/documents", headers=HEADERS).status_code == 200
    assert client.delete(f"/v1/projects/{project}?freigabe=true", headers=HEADERS).json()["status"] == "geloescht"


def test_erase_unknown_project_is_404(client):
    assert client.delete("/v1/projects/gibtsnicht", headers=HEADERS).status_code == 404


def test_content_is_unreadable_without_the_project_key(client, project, env):
    from swiss_procurement_evidence import crypto

    upload(client, project, SECRET_TEXT.encode(), "a.txt")
    row = raw_rows(env, Anchor)[0]
    for wrong in (crypto.generate_key(), env["master"]):  # weder ein fremder Schlüssel noch der Hauptschlüssel allein genügen
        with pytest.raises(crypto.CryptoError):
            crypto.decrypt_text(wrong, row.text, f"anchor:{row.anchor_id}")

"""Index und Suche. Brauchen PostgreSQL mit pgvector (Fixture `pg`); ohne sie werden die Tests übersprungen."""
from sqlalchemy import text

from swiss_procurement_evidence import index
from swiss_procurement_evidence.models import AuditEvent
from tests.conftest import HEADERS, raw_rows, upload

LINES = [
    "Alle produktiven Daten müssen in der Schweiz gespeichert werden.",
    "Der Support ist werktags von 8 bis 17 Uhr erreichbar.",
    "Die Anmeldung erfolgt über das zentrale Single Sign-on der Universität.",
    "Backups werden täglich erstellt und 30 Tage aufbewahrt.",
]


def doc(client, project, lines=LINES, **meta):
    return upload(client, project, "\n\n".join(lines).encode(), "a.txt", **meta).json()


def build(client, project, version_id):
    return client.post(f"/v1/projects/{project}/versions/{version_id}/index", headers=HEADERS)


def find(client, project, query, **extra):
    return client.post(f"/v1/projects/{project}/search", json={"query": query, **extra}, headers=HEADERS)


def count_rows(env, project_id=None):
    with env["sessions"]() as db:
        sql = "SELECT count(*) FROM anchor_index" + (" WHERE project_id = :p" if project_id else "")
        return db.execute(text(sql), {"p": project_id} if project_id else {}).scalar()


def test_without_postgres_search_says_so(client, project):
    version = doc(client, project)["version_id"]
    for answer in (build(client, project, version), find(client, project, "Daten")):
        assert answer.status_code == 501 and answer.json()["code"] == "kein_index"
    assert client.get(f"/v1/projects/{project}/versions/{version}/index", headers=HEADERS).json()["available"] is False


def test_index_and_search_by_words_and_by_meaning(client, project, pg):
    version = doc(client, project)["version_id"]
    assert client.get(f"/v1/projects/{project}/versions/{version}/index", headers=HEADERS).json()["current"] is False
    done = build(client, project, version).json()
    assert done["indexed"] == 4 and done["total"] == 4 and done["config"] == "fake-embed|1024|1"
    assert client.get(f"/v1/projects/{project}/versions/{version}/index", headers=HEADERS).json()["current"] is True
    hits = find(client, project, "Wo werden die Daten gespeichert?").json()
    assert hits["query_modes"] == ["volltext", "vektor"]
    top = hits["hits"][0]
    assert "Schweiz" in top["anchor"]["text"] and top["found_by"] == ["volltext", "vektor"] and top["score"] > 0
    stems = find(client, project, "gespeicherter Daten").json()["hits"]  # deutsche Wortstämme: «gespeicherter» trifft «gespeichert»
    assert "Schweiz" in stems[0]["anchor"]["text"] and "volltext" in stems[0]["found_by"]
    assert len(find(client, project, "Daten Support Backups", limit=2).json()["hits"]) == 2
    assert find(client, project, "").status_code == 422 and find(client, project, "x", limit=500).status_code == 422


def test_search_without_model_uses_fulltext_only(client, project, pg):
    version = doc(client, project)["version_id"]
    build(client, project, version)
    pg["extras"].pop("gateway")
    answer = find(client, project, "Backups täglich").json()
    assert answer["query_modes"] == ["volltext"] and "Backups" in answer["hits"][0]["anchor"]["text"]
    assert build(client, project, version).json()["code"] == "kein_modell"


def test_indexing_respects_the_data_class_policy(client, project, pg):
    from swiss_procurement_evidence.policy import Policy
    from swiss_procurement_evidence.schemas import DataClass

    pg["extras"]["policy"] = Policy(max_class=DataClass.K0)
    version = doc(client, project, data_class="K1")["version_id"]
    refused = build(client, project, version)
    assert refused.status_code == 403 and refused.json()["code"] == "datenklasse" and count_rows(pg) == 0
    events = [e for e in raw_rows(pg, AuditEvent) if e.action == "index abgelehnt"]
    assert events and events[0].detail == {"grund": "datenklasse"}
    public = doc(client, project, data_class="K0", title="Öffentlich")["version_id"]
    assert build(client, project, public).status_code == 200


def test_search_shows_only_current_versions_by_default(client, project, pg):
    first = doc(client, project)
    old_hit = "Alle produktiven Daten müssen in der Schweiz gespeichert werden."
    new = doc(client, project, [old_hit.replace("Schweiz", "Europäischen Union"), LINES[1]], document_id=first["document_id"])
    build(client, project, first["version_id"])
    build(client, project, new["version_id"])
    current = find(client, project, "Daten gespeichert").json()["hits"]
    assert current and all("Union" in h["anchor"]["text"] for h in current[:1]) and not any("Schweiz" in h["anchor"]["text"] for h in current)
    every = find(client, project, "Daten gespeichert", current_only=False).json()["hits"]
    assert any("Schweiz" in h["anchor"]["text"] for h in every)


def test_other_projects_never_show_up(client, project, pg):
    build(client, project, doc(client, project)["version_id"])
    other = client.post("/v1/projects", json={"external_ref": "PRJ-2"}, headers=HEADERS).json()["id"]
    assert find(client, other, "Daten Schweiz Support").json()["hits"] == []
    assert build(client, other, doc(client, project)["version_id"]).status_code == 404  # fremde Version


def test_changed_model_makes_the_index_outdated(client, project, pg):
    version = doc(client, project)["version_id"]
    build(client, project, version)
    pg["extras"]["embed_model"] = "anderes-modell"
    status = client.get(f"/v1/projects/{project}/versions/{version}/index", headers=HEADERS).json()
    assert status["current"] is False and status["indexed"] == 4
    assert find(client, project, "Daten").json()["hits"][0]["found_by"] == ["volltext"]  # alte Vektoren zählen nicht
    build(client, project, version)
    assert count_rows(pg) == 4  # neu aufgebaut, nicht verdoppelt


def test_erase_removes_index_rows(client, project, pg):
    build(client, project, doc(client, project)["version_id"])
    other = client.post("/v1/projects", json={"external_ref": "PRJ-2"}, headers=HEADERS).json()["id"]
    build(client, other, doc(client, other)["version_id"])
    assert count_rows(pg) == 8
    erased = client.delete(f"/v1/projects/{project}", headers=HEADERS).json()
    assert erased["index"] == 4 and count_rows(pg, project) == 0 and count_rows(pg, other) == 4


def test_schema_helpers_are_idempotent(pg):
    index.create_schema(pg["engine"])
    index.create_schema(pg["engine"])
    with pg["sessions"]() as db:
        assert db.execute(text("SELECT to_regclass('anchor_index') IS NOT NULL")).scalar()

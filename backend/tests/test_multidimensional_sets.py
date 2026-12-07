"""Tests des ensembles multidimensionnels (relations) dans l'étude : API, règles de validation, persistance."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from conftest import ImmediateExecutor
from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.adapters.outbound.persistence.sqlite_repository import SqliteRepository
from guimodgms.bootstrap import build_application_container


@pytest.fixture()
def client(tmp_path):
    container = build_application_container(tmp_path / "data", background_executor=ImmediateExecutor())
    api = TestClient(create_http_app(container))
    api.post("/api/sets", json={"name": "i", "label": "I", "elements": ["i1", "i2"]})
    api.post("/api/sets", json={"name": "j", "label": "J", "elements": ["j1", "j2"]})
    return api


def make_relation(client, tuples=(("i1", "j1"),)):
    return client.post("/api/sets", json={"name": "link", "label": "Lien", "dimension_set_names": ["i", "j"], "tuples": [list(t) for t in tuples]})


def test_relation_is_created_and_listed(client):
    assert make_relation(client).status_code in (200, 201)
    link = next(s for s in client.get("/api/study").json()["sets"] if s["name"] == "link")
    assert link["dimension_set_names"] == ["i", "j"] and link["tuples"] == [["i1", "j1"]] and link["elements"] == []


def test_invalid_relations_are_refused(client):
    assert make_relation(client, [("i1", "nope")]).status_code == 422          # élément hors de la dimension
    assert make_relation(client, [("i1", "j1"), ("i1", "j1")]).status_code == 422  # doublon
    assert client.post("/api/sets", json={"name": "r", "label": "r", "dimension_set_names": ["i"], "tuples": []}).status_code == 422  # 1 seule dimension
    assert client.post("/api/sets", json={"name": "r", "label": "r", "elements": ["a"], "dimension_set_names": ["i", "j"]}).status_code == 422
    make_relation(client)
    # Une relation ne peut être ni parent, ni dimension de paramètre, ni dimension d'une autre relation
    assert client.post("/api/sets", json={"name": "c", "label": "c", "elements": [], "parent_set_name": "link"}).status_code == 422
    assert client.post("/api/parameters", json={"name": "p", "label": "p", "dimension_set_names": ["link"]}).status_code == 422
    assert client.post("/api/sets", json={"name": "r2", "label": "r2", "dimension_set_names": ["link", "j"]}).status_code == 422


def test_dimension_sets_are_protected_and_pruned(client):
    make_relation(client, [("i1", "j1"), ("i2", "j2")])
    assert client.delete("/api/sets/i").status_code in (409, 422)  # utilisé comme dimension
    # Retirer un élément retire les n-uplets qui le citent
    assert client.put("/api/sets/i", json={"name": "i", "label": "I", "elements": ["i2"]}).status_code == 200
    link = next(s for s in client.get("/api/study").json()["sets"] if s["name"] == "link")
    assert link["tuples"] == [["i2", "j2"]]
    assert client.delete("/api/sets/link").status_code == 204
    assert client.delete("/api/sets/i").status_code == 204


def test_old_database_without_relation_columns_is_migrated(tmp_path):
    database = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE sets (name TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', "
                       "elements_json TEXT NOT NULL, parent_set_name TEXT, is_time_axis INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL DEFAULT 0)")
    connection.execute("INSERT INTO sets VALUES ('old', 'Ancien', '', '[\"a\"]', NULL, 0, 0)")
    connection.commit()
    connection.close()
    repository = SqliteRepository(database)
    old = repository.list_sets()[0]
    assert old.name == "old" and old.dimension_set_names == () and old.tuples == () and not old.is_multidimensional

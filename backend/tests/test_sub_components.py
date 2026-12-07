"""Tests des sous-composants (hiérarchie facultative) et de leur présence dans les fichiers XML."""

import sqlite3

from fastapi.testclient import TestClient

from conftest import ImmediateExecutor
from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.adapters.outbound.persistence.sqlite_repository import SqliteRepository
from guimodgms.bootstrap import build_application_container


def build_tree(api_client):
    """site > storage > bess (avec un paramètre à chaque niveau), et load à côté."""
    api_client.post("/api/sets", json={"name": "u", "label": "Unités", "elements": ["B1"]})
    api_client.post("/api/components", json={"name": "site", "label": "Site"})
    api_client.post("/api/components", json={"name": "storage", "label": "Stockage", "parent_component_name": "site"})
    api_client.post("/api/components", json={"name": "bess", "label": "Batteries", "parent_component_name": "storage"})
    api_client.post("/api/components", json={"name": "load", "label": "Charge", "parent_component_name": "site"})
    api_client.post("/api/parameters", json={"name": "site_cost", "label": "Coût", "component_name": "site"})
    api_client.post("/api/parameters", json={"name": "bess_pmax", "label": "Pmax", "dimension_set_names": ["u"], "component_name": "bess"})
    api_client.post("/api/outputs", json={"name": "bess_soc", "label": "SoC", "dimension_set_names": ["u"], "component_name": "bess"})


def test_parent_must_exist_and_cannot_form_a_loop(api_client):
    assert api_client.post("/api/components", json={"name": "a", "label": "A", "parent_component_name": "ghost"}).status_code == 422
    build_tree(api_client)
    assert api_client.put("/api/components/site", json={"name": "site", "label": "Site", "parent_component_name": "bess"}).status_code == 422
    assert api_client.put("/api/components/site", json={"name": "site", "label": "Site", "parent_component_name": "site"}).status_code == 422
    # Déplacer un sous-composant est possible, et un composant peut redevenir de premier niveau
    assert api_client.put("/api/components/bess", json={"name": "bess", "label": "Batteries", "parent_component_name": "load"}).status_code == 200
    assert api_client.put("/api/components/bess", json={"name": "bess", "label": "Batteries"}).json()["parent_component_name"] is None


def test_deleting_a_component_moves_its_children_up(api_client):
    build_tree(api_client)
    api_client.delete("/api/components/storage")
    components = {c["name"]: c for c in api_client.get("/api/study").json()["components"]}
    assert components["bess"]["parent_component_name"] == "site"
    api_client.delete("/api/components/site")
    components = {c["name"]: c for c in api_client.get("/api/study").json()["components"]}
    assert components["bess"]["parent_component_name"] is None and components["load"]["parent_component_name"] is None


def test_xml_export_carries_sub_components_and_round_trips(api_client, tmp_path):
    build_tree(api_client)
    xml_text = api_client.get("/api/components/storage/export?include_values=false").text
    assert 'name="bess"' in xml_text and 'parent="storage"' in xml_text and 'component="bess"' in xml_text
    assert "site_cost" not in xml_text and 'name="load"' not in xml_text  # ni le parent ni les voisins

    other = TestClient(create_http_app(build_application_container(tmp_path / "other", background_executor=ImmediateExecutor())))
    preview = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    assert preview["blocking_errors"] == []
    assert other.post("/api/components/import", json={"xml_text": xml_text}).status_code == 200
    study = other.get("/api/study").json()
    components = {c["name"]: c for c in study["components"]}
    assert components["storage"]["parent_component_name"] is None and components["bess"]["parent_component_name"] == "storage"
    assert next(p for p in study["parameters"] if p["name"] == "bess_pmax")["component_name"] == "bess"
    assert next(o for o in study["outputs"] if o["name"] == "bess_soc")["component_name"] == "bess"
    # Réimporter le même fichier ne change rien, même si « storage » a été rangé sous un autre composant entre-temps
    other.post("/api/components", json={"name": "plant", "label": "Centrale"})
    other.put("/api/components/storage", json={"name": "storage", "label": "Stockage", "parent_component_name": "plant"})
    again = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    assert {i["status"] for i in again["items"]} == {"identical"}
    other.post("/api/components/import", json={"xml_text": xml_text, "conflict_policy": "overwrite"})
    assert {c["name"]: c for c in other.get("/api/study").json()["components"]}["storage"]["parent_component_name"] == "plant"


def test_xml_with_unknown_owner_component_is_rejected(api_client):
    xml_text = ('<guimodgms-component version="1"><component name="c" label="c"/><parameters>'
                '<parameter name="p" label="p" component="ghost"><dimensions/></parameter></parameters></guimodgms-component>')
    response = api_client.post("/api/components/import/preview", json={"xml_text": xml_text})
    assert response.status_code == 422 and "ghost" in response.json()["detail"]


def test_database_created_before_sub_components_is_migrated(tmp_path):
    database_path = tmp_path / "old.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute("CREATE TABLE components (name TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', color TEXT NOT NULL)")
        connection.execute("INSERT INTO components VALUES ('old', 'Ancien', '', '#38BDF8')")
    repository = SqliteRepository(database_path)
    assert repository.get_component("old").parent_component_name is None

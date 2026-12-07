"""Tests de l'enregistrement / chargement de composants au format XML (export, aperçu, import)."""

from fastapi.testclient import TestClient

from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.bootstrap import build_application_container

from conftest import ImmediateExecutor


def build_battery_component(api_client, with_values=True):
    """Crée dans l'étude un composant « bess » : 2 ensembles (dont un sous-ensemble), 2 paramètres, 1 sortie."""
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"], "is_time_axis": True})
    api_client.post("/api/sets", json={"name": "all_units", "label": "Unités", "elements": ["B1", "B2", "G1"]})
    api_client.post("/api/sets", json={"name": "bess_units", "label": "Batteries", "elements": ["B1", "B2"], "parent_set_name": "all_units"})
    api_client.post("/api/components", json={"name": "bess", "label": "Batteries & co", "description": "Stockage <test>", "color": "#22C55E"})
    api_client.post("/api/parameters", json={"name": "bess_power_max", "label": "Pmax", "unit": "kW", "dimension_set_names": ["bess_units"], "component_name": "bess", "default_value": 10})
    api_client.post("/api/parameters", json={"name": "bess_availability", "label": "Disponibilité", "dimension_set_names": ["bess_units", "t"], "component_name": "bess"})
    api_client.post("/api/outputs", json={"name": "bess_soc", "label": "Énergie", "unit": "kWh", "dimension_set_names": ["bess_units", "t"], "component_name": "bess"})
    if with_values:
        api_client.put("/api/parameters/bess_power_max/values", json={"entries": [{"index": ["B1"], "value": 40.5}]})
        api_client.put("/api/parameters/bess_availability/values", json={"entries": [
            {"index": ["B1", "t1"], "value": 1.0}, {"index": ["B2", "t2"], "value": 0.25}]})


def fresh_client(tmp_path):
    """Seconde application (étude vide) pour simuler le chargement dans une autre étude."""
    return TestClient(create_http_app(build_application_container(tmp_path / "other", background_executor=ImmediateExecutor())))


def export_xml(api_client, include_values):
    """Télécharge le XML d'un composant « bess »."""
    response = api_client.get(f"/api/components/bess/export?include_values={str(include_values).lower()}")
    assert response.status_code == 200
    return response


def test_export_has_download_headers_and_contains_needed_sets_with_parents(api_client):
    build_battery_component(api_client)
    response = export_xml(api_client, False)
    assert response.headers["content-disposition"].startswith('attachment; filename="bess.xml"')
    assert response.headers["content-type"].startswith("application/xml")
    text = response.text
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    # Le parent « all_units » est emporté même s'il n'est pas une dimension directe, et il précède son sous-ensemble.
    assert text.index('name="all_units"') < text.index('name="bess_units"')
    assert 'name="t"' in text and "<value " not in text and 'includes-values="false"' in text


def test_export_unknown_component_is_404(api_client):
    assert api_client.get("/api/components/ghost/export").status_code == 404


def test_round_trip_with_values_into_empty_study(api_client, tmp_path):
    build_battery_component(api_client)
    xml_text = export_xml(api_client, True).text
    other = fresh_client(tmp_path)

    preview = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    assert preview["blocking_errors"] == [] and preview["has_differences"] is False and preview["includes_values"] is True
    assert {i["status"] for i in preview["items"]} == {"new"}

    result = other.post("/api/components/import", json={"xml_text": xml_text}).json()
    assert {r["name"] for r in result["created"]} >= {"bess", "t", "all_units", "bess_units", "bess_power_max", "bess_availability", "bess_soc"}
    assert result["updated"] == [] and result["unchanged"] == []

    study = other.get("/api/study").json()
    component = next(c for c in study["components"] if c["name"] == "bess")
    assert component["label"] == "Batteries & co" and component["description"] == "Stockage <test>" and component["color"] == "#22C55E"
    pmax = next(p for p in study["parameters"] if p["name"] == "bess_power_max")
    assert pmax["default_value"] == 10 and pmax["component_name"] == "bess" and pmax["unit"] == "kW"
    assert next(s for s in study["sets"] if s["name"] == "bess_units")["parent_set_name"] == "all_units"
    assert next(s for s in study["sets"] if s["name"] == "t")["is_time_axis"] is True
    assert other.get("/api/parameters/bess_power_max/values").json()["entries"] == [{"index": ["B1"], "value": 40.5}]
    availability = {tuple(e["index"]): e["value"] for e in other.get("/api/parameters/bess_availability/values").json()["entries"]}
    assert availability == {("B1", "t1"): 1.0, ("B2", "t2"): 0.25}

    # Un second import du même fichier : tout est identique, rien n'est modifié.
    again = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    assert {i["status"] for i in again["items"]} == {"identical"} and again["has_differences"] is False


def test_export_without_values_does_not_carry_values(api_client, tmp_path):
    build_battery_component(api_client)
    other = fresh_client(tmp_path)
    other.post("/api/components/import", json={"xml_text": export_xml(api_client, False).text})
    assert other.get("/api/parameters/bess_power_max/values").json()["entries"] == []


def test_different_existing_items_keep_or_overwrite_policy(api_client, tmp_path):
    build_battery_component(api_client)
    xml_text = export_xml(api_client, True).text
    other = fresh_client(tmp_path)
    other.post("/api/components/import", json={"xml_text": xml_text})
    # On modifie localement : élément en plus, libellé, valeur.
    other.put("/api/sets/all_units", json={"name": "all_units", "label": "Unités", "elements": ["B1", "B2", "G1", "G2"]})
    other.put("/api/parameters/bess_power_max", json={"name": "bess_power_max", "label": "Autre libellé", "unit": "kW", "dimension_set_names": ["bess_units"], "component_name": "bess", "default_value": 10})
    other.put("/api/parameters/bess_power_max/values", json={"entries": [{"index": ["B1"], "value": 99.0}]})

    preview = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    statuses = {i["name"]: i["status"] for i in preview["items"]}
    assert statuses["all_units"] == "different" and statuses["bess_power_max"] == "different"
    assert statuses["bess_soc"] == "identical" and preview["has_differences"] is True and preview["blocking_errors"] == []

    kept = other.post("/api/components/import", json={"xml_text": xml_text, "conflict_policy": "keep_existing"}).json()
    assert kept["created"] == [] and kept["updated"] == []
    assert other.get("/api/parameters/bess_power_max/values").json()["entries"][0]["value"] == 99.0
    assert len(next(s for s in other.get("/api/study").json()["sets"] if s["name"] == "all_units")["elements"]) == 4

    # « Remplacer » : le fichier gagne (le parent perd G2, ce que rien d'autre dans l'étude n'empêche).
    replaced = other.post("/api/components/import", json={"xml_text": xml_text, "conflict_policy": "overwrite"}).json()
    assert {r["name"] for r in replaced["updated"]} == {"all_units", "bess_power_max"}
    assert other.get("/api/parameters/bess_power_max/values").json()["entries"][0]["value"] == 40.5
    study = other.get("/api/study").json()
    assert next(p for p in study["parameters"] if p["name"] == "bess_power_max")["label"] == "Pmax"
    assert next(s for s in study["sets"] if s["name"] == "all_units")["elements"] == ["B1", "B2", "G1"]


def test_cross_kind_name_collision_blocks_everything(api_client, tmp_path):
    build_battery_component(api_client)
    xml_text = export_xml(api_client, False).text
    other = fresh_client(tmp_path)
    other.post("/api/sets", json={"name": "bess_soc", "label": "Intrus", "elements": ["x"]})  # même nom qu'une sortie du fichier
    preview = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    assert next(i for i in preview["items"] if i["name"] == "bess_soc")["status"] == "conflict"
    assert preview["blocking_errors"]
    refused = other.post("/api/components/import", json={"xml_text": xml_text})
    assert refused.status_code == 422
    # Rien n'a été écrit : pas de composant créé.
    assert other.get("/api/study").json()["components"] == []


def test_overwrite_with_different_dimensions_is_blocked_but_keep_still_works(api_client, tmp_path):
    build_battery_component(api_client)
    xml_text = export_xml(api_client, False).text
    other = fresh_client(tmp_path)
    other.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"], "is_time_axis": True})
    other.post("/api/sets", json={"name": "all_units", "label": "Unités", "elements": ["B1", "B2", "G1"]})
    other.post("/api/sets", json={"name": "bess_units", "label": "Batteries", "elements": ["B1", "B2"], "parent_set_name": "all_units"})
    other.post("/api/parameters", json={"name": "bess_power_max", "label": "Pmax", "dimension_set_names": []})  # scalaire, au lieu de [bess_units]

    preview = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    assert preview["blocking_errors"] == [] and len(preview["overwrite_blockers"]) == 1
    assert other.post("/api/components/import", json={"xml_text": xml_text, "conflict_policy": "overwrite"}).status_code == 422
    assert other.post("/api/components/import", json={"xml_text": xml_text, "conflict_policy": "keep_existing"}).status_code == 200
    assert next(p for p in other.get("/api/study").json()["parameters"] if p["name"] == "bess_power_max")["dimension_set_names"] == []


def test_values_incompatible_with_kept_existing_set_are_refused_without_partial_import(api_client, tmp_path):
    build_battery_component(api_client)
    xml_text = export_xml(api_client, True).text
    other = fresh_client(tmp_path)
    other.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1"], "is_time_axis": True})  # t2 manque
    response = other.post("/api/components/import", json={"xml_text": xml_text, "conflict_policy": "keep_existing"})
    assert response.status_code == 422 and "t2" in response.json()["detail"]
    study = other.get("/api/study").json()
    assert study["components"] == [] and study["parameters"] == []


def test_invalid_xml_files_are_rejected_with_readable_messages(api_client):
    def post(xml_text):
        return api_client.post("/api/components/import/preview", json={"xml_text": xml_text})

    assert post("<guimodgms-component").status_code == 422
    assert "racine" in post("<autre/>").json()["detail"]
    assert "Version" in post('<guimodgms-component version="9"/>').json()["detail"]
    assert "<component>" in post('<guimodgms-component version="1"/>').json()["detail"]
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><guimodgms-component version="1"><component name="x" label="&a;"/></guimodgms-component>'
    assert "DOCTYPE" in post(bomb).json()["detail"]
    bad_name = '<guimodgms-component version="1"><component name="1bad" label="x"/></guimodgms-component>'
    assert post(bad_name).json()["blocking_errors"]
    bad_number = ('<guimodgms-component version="1" includes-values="true"><component name="c" label="c"/><parameters>'
                  '<parameter name="p" label="p"><dimensions/><values><value index="">abc</value></values></parameter></parameters></guimodgms-component>')
    assert "Nombre invalide" in post(bad_number).json()["detail"]


def test_existing_component_attached_elsewhere_is_reported_different(api_client, tmp_path):
    build_battery_component(api_client, with_values=False)
    xml_text = export_xml(api_client, False).text
    other = fresh_client(tmp_path)
    other.post("/api/components", json={"name": "other_comp", "label": "Autre"})
    other.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"], "is_time_axis": True})
    other.post("/api/sets", json={"name": "all_units", "label": "Unités", "elements": ["B1", "B2", "G1"]})
    other.post("/api/sets", json={"name": "bess_units", "label": "Batteries", "elements": ["B1", "B2"], "parent_set_name": "all_units"})
    other.post("/api/parameters", json={"name": "bess_power_max", "label": "Pmax", "unit": "kW", "dimension_set_names": ["bess_units"], "component_name": "other_comp", "default_value": 10})
    preview = other.post("/api/components/import/preview", json={"xml_text": xml_text}).json()
    item = next(i for i in preview["items"] if i["name"] == "bess_power_max")
    assert item["status"] == "different" and "composant" in item["detail"]

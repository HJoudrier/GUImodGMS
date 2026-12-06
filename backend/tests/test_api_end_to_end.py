"""Tests de bout en bout via l'API HTTP : définir une étude, saisir des valeurs, calculer, relire les résultats."""

from guimodgms.demo_study_seed import seed_demo_study


def test_define_study_from_scratch_and_store_values(api_client):
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"], "is_time_axis": True})
    api_client.post("/api/sets", json={"name": "b", "label": "Batteries", "elements": ["b1", "b2"]})
    assert api_client.post("/api/components", json={"name": "bess", "label": "BESS"}).status_code == 201
    created = api_client.post("/api/parameters", json={
        "name": "availability", "label": "Disponibilité", "dimension_set_names": ["b", "t"], "component_name": "bess",
    })
    assert created.status_code == 201

    saved = api_client.put("/api/parameters/availability/values", json={"entries": [
        {"index": ["b1", "t1"], "value": 1.0}, {"index": ["b2", "t2"], "value": 0.5},
    ]})
    assert saved.status_code == 200 and len(saved.json()["entries"]) == 2

    unknown_element = api_client.put("/api/parameters/availability/values", json={"entries": [
        {"index": ["b9", "t1"], "value": 1.0},
    ]})
    assert unknown_element.status_code == 422

    overview = api_client.get("/api/study").json()
    assert [p["name"] for p in overview["parameters"]] == ["availability"]


def test_name_collisions_and_dependencies_are_refused(api_client):
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1"]})
    assert api_client.post("/api/sets", json={"name": "t", "label": "Autre", "elements": []}).status_code == 409
    api_client.post("/api/parameters", json={"name": "load", "label": "Load", "dimension_set_names": ["t"]})
    assert api_client.post("/api/parameters", json={"name": "t", "label": "x"}).status_code == 409
    assert api_client.delete("/api/sets/t").status_code == 409
    assert api_client.put("/api/parameters/load", json={"name": "load", "label": "Load", "dimension_set_names": []}).status_code == 422


def test_removing_a_set_element_prunes_values_and_deleting_a_component_unassigns_parameters(api_client):
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"]})
    api_client.post("/api/components", json={"name": "grid", "label": "Réseau"})
    api_client.post("/api/parameters", json={"name": "price", "label": "Prix", "dimension_set_names": ["t"], "component_name": "grid"})
    api_client.put("/api/parameters/price/values", json={"entries": [
        {"index": ["t1"], "value": 1.0}, {"index": ["t2"], "value": 2.0},
    ]})
    api_client.put("/api/sets/t", json={"name": "t", "label": "Temps", "elements": ["t1"]})
    assert [e["index"] for e in api_client.get("/api/parameters/price/values").json()["entries"]] == [["t1"]]

    api_client.delete("/api/components/grid")
    parameter = next(p for p in api_client.get("/api/study").json()["parameters"] if p["name"] == "price")
    assert parameter["component_name"] is None


def test_default_value_fills_missing_combinations_in_generated_input(api_client):
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"]})
    api_client.post("/api/parameters", json={"name": "price", "label": "Prix", "dimension_set_names": ["t"], "default_value": 0.2})
    api_client.put("/api/parameters/price/values", json={"entries": [{"index": ["t1"], "value": 0.5}]})
    preview_text = api_client.get("/api/model-input-preview").json()["text"]
    assert "'t1' 0.5" in preview_text and "'t2' 0.2" in preview_text


def test_csv_import_through_api(api_client):
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2", "t3"]})
    api_client.post("/api/parameters", json={"name": "load", "label": "Load", "dimension_set_names": ["t"]})
    response = api_client.post("/api/parameters/load/values/import-csv", json={"csv_text": "value\n1\n2\n3"})
    assert response.status_code == 200 and len(response.json()["entries"]) == 3
    assert api_client.post("/api/parameters/load/values/import-csv", json={"csv_text": "1\n2"}).status_code == 422


def test_demo_study_run_produces_consistent_results(container, api_client):
    seed_demo_study(container.structure_use_cases, container.parameter_value_use_cases)
    run = api_client.post("/api/runs", json={"label": "essai"}).json()
    finished_run = api_client.get(f"/api/runs/{run['run_id']}").json()
    assert finished_run["status"] == "succeeded", finished_run["error_message"]

    output_names = api_client.get(f"/api/runs/{run['run_id']}/outputs").json()
    assert "bess_state_of_charge" in output_names and "grid_import_power" in output_names

    state_of_charge = api_client.get(f"/api/runs/{run['run_id']}/outputs/bess_state_of_charge").json()
    capacities = {"BESS_1": 120.0, "BESS_2": 200.0}
    assert state_of_charge["dimension_set_names"] == ["bess_units", "t"]
    assert all(0 <= e["value"] <= capacities[e["index"][0]] + 1e-6 for e in state_of_charge["entries"])

    ratio = api_client.get(f"/api/runs/{run['run_id']}/outputs/self_sufficiency_ratio").json()["entries"][0]["value"]
    assert 0 < ratio < 1

    assert api_client.delete(f"/api/runs/{run['run_id']}").status_code == 204
    assert api_client.get(f"/api/runs/{run['run_id']}").status_code == 404


def test_demo_runner_on_foreign_study_fails_with_readable_message(api_client):
    api_client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1"], "is_time_axis": True})
    run = api_client.post("/api/runs", json={"label": ""}).json()
    finished_run = api_client.get(f"/api/runs/{run['run_id']}").json()
    assert finished_run["status"] == "failed" and "démonstration" in finished_run["error_message"]


def test_run_settings_roundtrip_and_unknown_runner_refused(api_client):
    payload = {"runner_kind": "gams_cli", "model_file_path": "/x/model.gms", "gams_executable_path": "gams",
               "gdxdump_executable_path": "gdxdump", "extra_gams_arguments": ""}
    assert api_client.put("/api/run-settings", json=payload).status_code == 200
    assert api_client.get("/api/run-settings").json()["model_file_path"] == "/x/model.gms"
    assert api_client.put("/api/run-settings", json={**payload, "runner_kind": "magic"}).status_code == 422

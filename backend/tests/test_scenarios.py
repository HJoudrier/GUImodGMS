"""Tests des scénarios : capture, application, comparaison, calcul avec un scénario et sauvegarde dans un projet."""

import json

import pytest

from guimodgms.demo_study_seed import seed_demo_study


@pytest.fixture()
def demo_client(container, api_client):
    """Application avec l'étude de démonstration (calcul synchrone)."""
    seed_demo_study(container.structure_use_cases, container.parameter_value_use_cases)
    return api_client


def value_of(api, parameter, index=()):
    entries = api.get(f"/api/parameters/{parameter}/values").json()["entries"]
    return next(e["value"] for e in entries if tuple(e["index"]) == tuple(index))


def total_import(api, run_id):
    return api.get(f"/api/runs/{run_id}/outputs/grid_import_energy_total").json()["entries"][0]["value"]


def test_scenario_lifecycle(demo_client):
    created = demo_client.post("/api/scenarios", json={"label": "Base", "description": "Valeurs de départ"})
    assert created.status_code == 201
    scenario = created.json()
    assert scenario["parameter_count"] == 8 and scenario["value_count"] > 8
    assert demo_client.post("/api/scenarios", json={"label": "  "}).status_code == 422

    renamed = demo_client.put(f"/api/scenarios/{scenario['scenario_id']}", json={"label": "Référence", "description": "", "capture_current": False})
    assert renamed.json()["label"] == "Référence"
    copy = demo_client.post(f"/api/scenarios/{scenario['scenario_id']}/duplicate", json={"label": "Copie"}).json()
    assert copy["value_count"] == scenario["value_count"] and copy["scenario_id"] != scenario["scenario_id"]
    assert [s["label"] for s in demo_client.get("/api/scenarios").json()] == ["Référence", "Copie"]

    assert demo_client.delete(f"/api/scenarios/{copy['scenario_id']}").status_code == 204
    assert demo_client.delete(f"/api/scenarios/{copy['scenario_id']}").status_code == 404
    assert demo_client.post("/api/scenarios/inconnu/apply").status_code == 404


def test_apply_restores_values_and_capture_updates_scenario(demo_client):
    base = demo_client.post("/api/scenarios", json={"label": "Base"}).json()
    original = value_of(demo_client, "pv_installed_power")
    demo_client.put("/api/parameters/pv_installed_power/values", json={"entries": [{"index": [], "value": original * 2}]})
    assert value_of(demo_client, "pv_installed_power") == original * 2

    applied = demo_client.post(f"/api/scenarios/{base['scenario_id']}/apply")
    assert applied.status_code == 200 and "pv_installed_power" in applied.json()["applied_parameters"]
    assert value_of(demo_client, "pv_installed_power") == original

    demo_client.put("/api/parameters/pv_installed_power/values", json={"entries": [{"index": [], "value": 99.0}]})
    demo_client.put(f"/api/scenarios/{base['scenario_id']}", json={"label": "Base", "description": "", "capture_current": True})
    demo_client.put("/api/parameters/pv_installed_power/values", json={"entries": [{"index": [], "value": 1.0}]})
    demo_client.post(f"/api/scenarios/{base['scenario_id']}/apply")
    assert value_of(demo_client, "pv_installed_power") == 99.0


def test_differences_between_scenarios_and_current_values(demo_client):
    base = demo_client.post("/api/scenarios", json={"label": "Base"}).json()
    assert demo_client.get("/api/scenarios/differences", params={"left": base["scenario_id"], "right": "current"}).json() == []
    demo_client.put("/api/parameters/pv_installed_power/values", json={"entries": [{"index": [], "value": 123.0}]})
    demo_client.put("/api/parameters/load_power/values", json={"entries": [{"index": ["t01"], "value": 7.0}]})
    differences = demo_client.get("/api/scenarios/differences", params={"left": base["scenario_id"], "right": "current"}).json()
    by_name = {d["parameter_name"]: d for d in differences}
    assert by_name["pv_installed_power"]["changed_count"] == 1
    assert by_name["pv_installed_power"]["examples"][0]["right_value"] == 123.0
    assert by_name["load_power"]["changed_count"] == 1 and by_name["load_power"]["removed_count"] > 0
    assert demo_client.get("/api/scenarios/differences", params={"left": "nope", "right": "current"}).status_code == 404


def test_run_with_scenario_leaves_current_values_untouched_and_changes_results(demo_client):
    base_run = demo_client.post("/api/runs", json={"label": "courant"}).json()
    assert base_run["scenario_id"] is None
    demo_client.put("/api/parameters/pv_installed_power/values", json={"entries": [{"index": [], "value": 0.0}]})
    no_pv = demo_client.post("/api/scenarios", json={"label": "Sans PV"}).json()
    # on remet beaucoup de PV dans les valeurs actuelles : le scénario, lui, reste sans PV
    demo_client.put("/api/parameters/pv_installed_power/values", json={"entries": [{"index": [], "value": 500.0}]})

    scenario_run = demo_client.post("/api/runs", json={"label": "", "scenario_id": no_pv["scenario_id"]}).json()
    assert scenario_run["scenario_id"] == no_pv["scenario_id"] and scenario_run["scenario_label"] == "Sans PV"
    assert scenario_run["label"] == "Sans PV"
    finished = demo_client.get(f"/api/runs/{scenario_run['run_id']}").json()
    assert finished["status"] == "succeeded", finished
    assert value_of(demo_client, "pv_installed_power") == 500.0  # valeurs actuelles inchangées

    current_run = demo_client.post("/api/runs", json={"label": "avec PV"}).json()
    assert total_import(demo_client, scenario_run["run_id"]) > total_import(demo_client, current_run["run_id"])

    demo_client.delete(f"/api/scenarios/{no_pv['scenario_id']}")
    assert demo_client.get(f"/api/runs/{scenario_run['run_id']}").json()["scenario_label"] == "Sans PV"  # libellé conservé
    assert demo_client.post("/api/runs", json={"label": "", "scenario_id": "inconnu"}).status_code == 404


def test_scenario_incompatible_with_changed_structure_is_refused(demo_client):
    base = demo_client.post("/api/scenarios", json={"label": "Base"}).json()
    study = demo_client.get("/api/study").json()
    time_set = next(s for s in study["sets"] if s["name"] == "t")
    demo_client.put("/api/sets/t", json={**time_set, "elements": time_set["elements"][1:]})  # retire le premier pas de temps
    # Les valeurs des paramètres sont élaguées par l'application ; mais le scénario, lui, garde t01.
    refused = demo_client.post(f"/api/scenarios/{base['scenario_id']}/apply")
    assert refused.status_code == 422 and "n'est plus compatible" in refused.json()["detail"]
    assert demo_client.post("/api/runs", json={"label": "", "scenario_id": base["scenario_id"]}).status_code == 422


def test_scenarios_travel_with_the_project(demo_client, tmp_path):
    from fastapi.testclient import TestClient
    from conftest import ImmediateExecutor
    from guimodgms.adapters.inbound.http.app_factory import create_http_app
    from guimodgms.bootstrap import build_application_container

    base = demo_client.post("/api/scenarios", json={"label": "Base", "description": "d"}).json()
    run = demo_client.post("/api/runs", json={"label": "r", "scenario_id": base["scenario_id"]}).json()
    text = demo_client.get("/api/project/export", params={"include_runs": "true"}).text
    document = json.loads(text)
    assert [s["label"] for s in document["scenarios"]] == ["Base"] and document["runs"][0]["scenario_label"] == "Base"

    target = TestClient(create_http_app(build_application_container(tmp_path / "t", background_executor=ImmediateExecutor())))
    preview = target.post("/api/project/import/preview", json={"project_text": text}).json()
    assert preview["blocking_errors"] == [] and preview["file_counts"]["scenarios"] == 1
    assert target.post("/api/project/import", json={"project_text": text}).status_code == 200
    restored = target.get("/api/scenarios").json()
    assert restored[0]["scenario_id"] == base["scenario_id"] and restored[0]["value_count"] == base["value_count"]
    assert target.get("/api/runs").json()[0]["scenario_id"] == base["scenario_id"]
    assert target.post(f"/api/scenarios/{base['scenario_id']}/apply").status_code == 200

    without_values = demo_client.get("/api/project/export", params={"include_values": "false"}).text
    assert json.loads(without_values)["scenarios"] == []


def test_old_database_without_scenario_columns_is_migrated(tmp_path):
    import sqlite3
    from guimodgms.adapters.outbound.persistence.sqlite_repository import SqliteRepository

    database = tmp_path / "study.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE runs (run_id TEXT PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL, runner_kind TEXT NOT NULL, "
            "created_at TEXT NOT NULL, finished_at TEXT, log_text TEXT NOT NULL DEFAULT '', error_message TEXT NOT NULL DEFAULT '')")
        connection.execute("INSERT INTO runs (run_id, label, status, runner_kind, created_at) VALUES ('old', 'ancien', 'succeeded', 'demo', '2026-01-01T00:00:00')")
    repository = SqliteRepository(database)
    old_run = repository.get_run("old")
    assert old_run is not None and old_run.scenario_id is None and old_run.scenario_label == ""

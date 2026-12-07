"""Tests de l'enregistrement/chargement d'un projet complet : aller-retour, validation, remplacement atomique, calculs."""

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from conftest import ImmediateExecutor
from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.adapters.outbound.persistence.sqlite_repository import SqliteRepository
from guimodgms.bootstrap import build_application_container
from guimodgms.domain.entities import RunRecord, RunStatus


def build_client(directory):
    """Application complète sur un dossier de données donné."""
    container = build_application_container(directory, background_executor=ImmediateExecutor())
    return TestClient(create_http_app(container))


def fill_project(api):
    """Un petit projet qui touche toutes les sortes d'éléments."""
    api.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2", "t3"], "is_time_axis": True})
    api.post("/api/sets", json={"name": "u", "label": "Unités", "elements": ["u1", "u2"]})
    api.post("/api/sets", json={"name": "u_sub", "label": "Sous-unités", "elements": ["u1"], "parent_set_name": "u"})
    api.post("/api/sets", json={"name": "map", "label": "Liens", "elements": [], "dimension_set_names": ["u", "t"], "tuples": [["u1", "t1"], ["u2", "t3"]]})
    api.post("/api/components", json={"name": "grid", "label": "Réseau", "color": "#38BDF8"})
    api.post("/api/components", json={"name": "bess", "label": "Batterie", "color": "#22C55E", "parent_component_name": "grid"})
    api.post("/api/parameters", json={"name": "load", "label": "Charge", "unit": "kW", "dimension_set_names": ["t"], "component_name": "grid", "default_value": 1.5})
    api.post("/api/parameters", json={"name": "cap", "label": "Capacité", "dimension_set_names": ["u", "t"], "component_name": "bess"})
    api.post("/api/outputs", json={"name": "power", "label": "Puissance", "dimension_set_names": ["u", "t"], "component_name": "bess"})
    api.put("/api/parameters/load/values", json={"entries": [{"index": ["t1"], "value": 3.0}, {"index": ["t2"], "value": 4.5}]})
    api.put("/api/parameters/cap/values", json={"entries": [{"index": ["u2", "t3"], "value": 9.0}]})
    api.post("/api/curves", json={
        "label": "Charge", "mode": "xy", "chart_type": "step", "component_name": "grid",
        "x_axis": {"source_kind": "set", "source_name": "t"},
        "series": [{"quantity_kind": "parameter", "quantity_name": "load", "dimension_choices": [{"mode": "point", "element": None}]}],
    })


def snapshot(api):
    """Contenu comparable d'un projet : vue d'ensemble + valeurs de chaque paramètre."""
    study = api.get("/api/study").json()
    values = {p["name"]: api.get(f"/api/parameters/{p['name']}/values").json()["entries"] for p in study["parameters"]}
    return study, values


def test_round_trip_into_an_empty_project(tmp_path):
    source, target = build_client(tmp_path / "a"), build_client(tmp_path / "b")
    fill_project(source)
    exported = source.get("/api/project/export")
    assert exported.status_code == 200 and "attachment" in exported.headers["content-disposition"]
    document = exported.json()
    assert document["format"] == "guimodgms-project" and document["version"] == 1

    preview = target.post("/api/project/import/preview", json={"project_text": exported.text}).json()
    assert preview["blocking_errors"] == []
    assert preview["file_counts"]["sets"] == 4 and preview["file_counts"]["parameters_with_values"] == 2
    assert preview["current_counts"]["sets"] == 0

    result = target.post("/api/project/import", json={"project_text": exported.text})
    assert result.status_code == 200 and result.json()["curves"] == 1
    assert snapshot(target) == snapshot(source)


def test_import_replaces_the_current_project(tmp_path):
    source, target = build_client(tmp_path / "a"), build_client(tmp_path / "b")
    fill_project(source)
    target.post("/api/sets", json={"name": "old", "label": "Ancien", "elements": ["x"]})
    target.post("/api/parameters", json={"name": "old_p", "label": "Ancien", "dimension_set_names": ["old"]})
    target.put("/api/parameters/old_p/values", json={"entries": [{"index": ["x"], "value": 1.0}]})

    target.post("/api/project/import", json={"project_text": source.get("/api/project/export").text})
    study = target.get("/api/study").json()
    assert {s["name"] for s in study["sets"]} == {"t", "u", "u_sub", "map"}
    assert all(p["name"] != "old_p" for p in study["parameters"])
    assert target.get("/api/parameters/old_p/values").status_code == 404


def test_export_without_values(tmp_path):
    source, target = build_client(tmp_path / "a"), build_client(tmp_path / "b")
    fill_project(source)
    text = source.get("/api/project/export", params={"include_values": "false"}).text
    assert json.loads(text)["parameter_values"] == {}
    target.post("/api/project/import", json={"project_text": text})
    assert target.get("/api/parameters/load/values").json()["entries"] == []


def test_run_history_is_optional_and_restored(tmp_path):
    source, target = build_client(tmp_path / "a"), build_client(tmp_path / "b")
    fill_project(source)
    repository = SqliteRepository(tmp_path / "a" / "study.sqlite3")
    repository.save_run(RunRecord("r1", "essai", RunStatus.SUCCEEDED, "demo", datetime(2026, 1, 2, 3, 4, 5), datetime(2026, 1, 2, 3, 4, 9), "journal", ""))
    repository.save_run_output_values("r1", "power", {("u1", "t1"): 2.5, ("u2", "t3"): 7.0})

    assert json.loads(source.get("/api/project/export").text)["runs"] == []
    text = source.get("/api/project/export", params={"include_runs": "true"}).text
    target.post("/api/project/import", json={"project_text": text})
    assert [r["run_id"] for r in target.get("/api/runs").json()] == ["r1"]
    restored = target.get("/api/runs/r1/outputs/power").json()["entries"]
    assert sorted((tuple(e["index"]), e["value"]) for e in restored) == [(("u1", "t1"), 2.5), (("u2", "t3"), 7.0)]


def test_running_run_is_not_exported_and_blocks_import(tmp_path):
    source = build_client(tmp_path / "a")
    fill_project(source)
    repository = SqliteRepository(tmp_path / "a" / "study.sqlite3")
    repository.save_run(RunRecord("busy", "en cours", RunStatus.RUNNING, "demo", datetime(2026, 1, 1)))
    text = source.get("/api/project/export", params={"include_runs": "true"}).text
    assert json.loads(text)["runs"] == []

    preview = source.post("/api/project/import/preview", json={"project_text": text}).json()
    assert any("calcul est en cours" in error for error in preview["blocking_errors"])
    refused = source.post("/api/project/import", json={"project_text": text})
    assert refused.status_code == 409
    assert [s["name"] for s in source.get("/api/study").json()["sets"]] == ["t", "u", "u_sub", "map"]


def break_document(text, mutate):
    """Charge le JSON exporté, le modifie, et le re-sérialise."""
    document = json.loads(text)
    mutate(document)
    return json.dumps(document)


@pytest.mark.parametrize("mutate, expected", [
    (lambda d: d["parameters"][0].update(dimension_set_names=["inconnu"]), "inconnu"),
    (lambda d: d["sets"][2].update(parent_set_name="nope"), "parent"),
    (lambda d: d["sets"][0].update(parent_set_name="t"), "propre parent"),
    (lambda d: d["components"][1].update(parent_component_name="ghost"), "ghost"),
    (lambda d: d["components"][0].update(parent_component_name="bess"), "Boucle"),
    (lambda d: d["parameters"][0].update(component_name="ghost"), "absent du fichier"),
    (lambda d: d["parameter_values"]["load"]["keys"].__setitem__(0, ["zzz"]), "n'appartient pas"),
    (lambda d: d["parameter_values"].update(ghost={"keys": [[]], "values": [1]}), "paramètre inconnu"),
    (lambda d: d["sets"].append(dict(d["sets"][0])), "deux ensembles"),
    (lambda d: d["curves"][0]["series"][0].update(quantity_name="ghost"), "ghost"),
    (lambda d: d.update(format="autre"), "pas un fichier de projet"),
    (lambda d: d.update(version=99), "plus récente"),
    (lambda d: d["components"][0].update(color="rouge"), "Couleur"),
])
def test_invalid_files_are_reported_and_change_nothing(tmp_path, mutate, expected):
    source, target = build_client(tmp_path / "a"), build_client(tmp_path / "b")
    fill_project(source)
    target.post("/api/sets", json={"name": "keep", "label": "À conserver", "elements": ["k"]})
    broken = break_document(source.get("/api/project/export").text, mutate)

    preview = target.post("/api/project/import/preview", json={"project_text": broken}).json()
    assert preview["file_counts"] is None and any(expected in error for error in preview["blocking_errors"])
    refused = target.post("/api/project/import", json={"project_text": broken})
    assert refused.status_code == 422 and expected in refused.json()["detail"]
    assert [s["name"] for s in target.get("/api/study").json()["sets"]] == ["keep"]


def test_not_json_is_a_readable_error(tmp_path):
    target = build_client(tmp_path / "b")
    preview = target.post("/api/project/import/preview", json={"project_text": "<xml/>"}).json()
    assert "JSON illisible" in preview["blocking_errors"][0]


def test_failed_write_rolls_back(tmp_path, monkeypatch):
    """Une erreur au milieu de l'écriture SQL ne doit laisser aucune trace (transaction)."""
    source = build_client(tmp_path / "a")
    fill_project(source)
    text = source.get("/api/project/export").text
    target_directory = tmp_path / "b"
    target = build_client(target_directory)
    target.post("/api/sets", json={"name": "keep", "label": "À conserver", "elements": ["k"]})

    import guimodgms.adapters.outbound.persistence.sqlite_repository as module
    original = module.encode_curve_definition
    monkeypatch.setattr(module, "encode_curve_definition", lambda curve: (_ for _ in ()).throw(RuntimeError("panne simulée")))
    with pytest.raises(RuntimeError):
        target.post("/api/project/import", json={"project_text": text})
    monkeypatch.setattr(module, "encode_curve_definition", original)
    assert [s["name"] for s in target.get("/api/study").json()["sets"]] == ["keep"]


def test_run_settings_are_not_part_of_the_project(tmp_path):
    source, target = build_client(tmp_path / "a"), build_client(tmp_path / "b")
    fill_project(source)
    source.put("/api/run-settings", json={**source.get("/api/run-settings").json(), "gams_executable_path": "/opt/gams/gams"})
    target.post("/api/project/import", json={"project_text": source.get("/api/project/export").text})
    assert target.get("/api/run-settings").json()["gams_executable_path"] != "/opt/gams/gams"

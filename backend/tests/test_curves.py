"""Tests des courbes personnalisées : validation des axes et des dimensions, API, persistance et dépendances."""

import pytest
from fastapi.testclient import TestClient

from conftest import ImmediateExecutor
from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.bootstrap import build_application_container


@pytest.fixture()
def client(tmp_path):
    container = build_application_container(tmp_path / "data", background_executor=ImmediateExecutor())
    api = TestClient(create_http_app(container))
    api.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2", "t3"], "is_time_axis": True})
    api.post("/api/sets", json={"name": "u", "label": "Unités", "elements": ["u1", "u2"]})
    api.post("/api/components", json={"name": "grid", "label": "Réseau", "color": "#38BDF8"})
    api.post("/api/parameters", json={"name": "load", "label": "Charge", "unit": "kW", "dimension_set_names": ["t"], "component_name": "grid"})
    api.post("/api/parameters", json={"name": "price", "label": "Prix", "unit": "€", "dimension_set_names": ["t"]})
    api.post("/api/parameters", json={"name": "cap", "label": "Capacité", "dimension_set_names": ["u", "t"]})
    api.post("/api/outputs", json={"name": "power", "label": "Puissance", "unit": "kW", "dimension_set_names": ["u", "t"]})
    return api


def choice(mode, element=None):
    return {"mode": mode, "element": element}


def series(name, choices, kind="parameter", **extra):
    return {"quantity_kind": kind, "quantity_name": name, "dimension_choices": choices, **extra}


def xy_curve(**overrides):
    base = {
        "label": "Charge dans le temps", "mode": "xy", "chart_type": "line", "component_name": "grid",
        "x_axis": {"source_kind": "set", "source_name": "t"}, "series": [series("load", [choice("point")])],
    }
    base.update(overrides)
    return base


def test_curve_lifecycle_and_study_overview(client):
    created = client.post("/api/curves", json=xy_curve())
    assert created.status_code == 201, created.text
    curve = created.json()
    assert len(curve["curve_id"]) == 12 and curve["series"][0]["dimension_choices"] == [{"mode": "point", "element": None}]
    assert [c["curve_id"] for c in client.get("/api/study").json()["curves"]] == [curve["curve_id"]]

    curve["chart_type"], curve["label"] = "step", "Charge (escalier)"
    updated = client.put(f"/api/curves/{curve['curve_id']}", json=curve)
    assert updated.status_code == 200 and client.get("/api/study").json()["curves"][0]["chart_type"] == "step"
    assert client.put("/api/curves/autre", json=curve).status_code == 422
    assert client.delete(f"/api/curves/{curve['curve_id']}").status_code == 204
    assert client.delete(f"/api/curves/{curve['curve_id']}").status_code == 404
    assert client.get("/api/study").json()["curves"] == []


def test_two_series_on_two_value_axes_with_mixed_types(client):
    payload = xy_curve(series=[
        series("load", [choice("point")], chart_type="bar"),
        series("price", [choice("point")], chart_type="step", value_axis="right"),
        series("power", [choice("all"), choice("point")], kind="output"),
        series("cap", [choice("element", "u2"), choice("point")]),
    ])
    assert client.post("/api/curves", json=payload).status_code == 201


def test_curve_against_another_quantity_and_surfaces(client):
    scatter = xy_curve(chart_type="scatter", x_axis={"source_kind": "parameter", "source_name": "price", "dimension_choices": [choice("point")]},
                       series=[series("load", [choice("point")])])
    assert client.post("/api/curves", json=scatter).status_code == 201
    surface = {"label": "Capacité u × t", "mode": "surface", "chart_type": "surface3d",
               "x_axis": {"source_kind": "set", "source_name": "t"}, "y_axis": {"source_kind": "set", "source_name": "u"},
               "series": [series("cap", [choice("point"), choice("point")])]}
    assert client.post("/api/curves", json=surface).status_code == 201
    scattered = {"label": "Nuage", "mode": "surface", "chart_type": "scatter3d",
                 "x_axis": {"source_kind": "parameter", "source_name": "load", "dimension_choices": [choice("point")]},
                 "y_axis": {"source_kind": "parameter", "source_name": "price", "dimension_choices": [choice("point")]},
                 "series": [series("price", [choice("point")])]}
    assert client.post("/api/curves", json=scattered).status_code == 201


@pytest.mark.parametrize("overrides, fragment", [
    ({"label": " "}, "libellé"),
    ({"mode": "volume"}, "Mode de courbe"),
    ({"chart_type": "heatmap"}, "Type de tracé"),
    ({"series": []}, "1 à"),
    ({"x_axis": {"source_kind": "set", "source_name": "nope"}}, "introuvable"),
    ({"series": [series("ghost", [choice("point")])]}, "introuvable"),
    ({"series": [series("load", [])]}, "dimension(s) attendue(s)"),
    ({"series": [series("load", [choice("zigzag")])]}, "inconnu"),
    ({"series": [series("load", [choice("all")])]}, "aucune dimension « t » à parcourir"),
    ({"series": [series("cap", [choice("point"), choice("point")])]}, "en trop"),
    ({"series": [series("cap", [choice("element", "zz"), choice("point")])]}, "absent de l'ensemble"),
    ({"series": [series("load", [choice("point")], value_axis="up")]}, "axe des ordonnées"),
    ({"series": [series("load", [choice("point")], chart_type="heatmap")]}, "type de tracé"),
    ({"y_axis": {"source_kind": "set", "source_name": "u"}}, "qu'un axe"),
    ({"component_name": "ghost"}, "introuvable"),
    ({"chart_type": "bar", "x_axis": {"source_kind": "parameter", "source_name": "price", "dimension_choices": [choice("point")]}}, "catégories"),
    ({"x_axis": {"source_kind": "parameter", "source_name": "price", "dimension_choices": [choice("sum")]}}, "au moins une dimension"),
])
def test_invalid_curves_are_refused(client, overrides, fragment):
    response = client.post("/api/curves", json=xy_curve(**overrides))
    assert response.status_code in (404, 422), response.text
    assert fragment.lower() in response.text.lower()
    assert client.get("/api/study").json()["curves"] == []


def test_surface_rules(client):
    base = {"label": "S", "mode": "surface", "chart_type": "heatmap",
            "x_axis": {"source_kind": "set", "source_name": "t"}, "y_axis": {"source_kind": "set", "source_name": "u"},
            "series": [series("cap", [choice("point"), choice("point")])]}
    assert client.post("/api/curves", json={**base, "y_axis": None}).status_code == 422                # second axe manquant
    assert client.post("/api/curves", json={**base, "y_axis": base["x_axis"]}).status_code == 422       # deux axes identiques
    assert client.post("/api/curves", json={**base, "series": base["series"] * 2}).status_code == 422   # une seule grandeur
    assert client.post("/api/curves", json={**base, "chart_type": "line"}).status_code == 422
    all_choice = series("power", [choice("all"), choice("point")], kind="output")
    assert client.post("/api/curves", json={**base, "series": [all_choice]}).status_code == 422
    assert client.post("/api/curves", json=base).status_code == 201


def test_dependencies_are_protected_and_components_release_their_curves(client):
    curve = client.post("/api/curves", json=xy_curve()).json()
    other = client.post("/api/curves", json=xy_curve(label="Sur le prix", series=[series("price", [choice("point")])], component_name=None)).json()
    assert client.delete("/api/parameters/load").status_code == 409
    assert client.delete("/api/sets/t").status_code in (409,)
    client.delete(f"/api/curves/{curve['curve_id']}")
    assert client.delete("/api/parameters/load").status_code == 204
    assert client.delete("/api/parameters/price").status_code == 409 and other["label"] in client.delete("/api/parameters/price").text
    # Supprimer un composant détache ses courbes
    attached = client.post("/api/curves", json=xy_curve(label="Rattachée", series=[series("price", [choice("point")])])).json()
    assert attached["component_name"] == "grid"
    client.delete("/api/components/grid")
    assert {c["label"]: c["component_name"] for c in client.get("/api/study").json()["curves"]}["Rattachée"] is None


def test_curves_survive_a_restart(tmp_path):
    container = build_application_container(tmp_path / "data", background_executor=ImmediateExecutor())
    api = TestClient(create_http_app(container))
    api.post("/api/sets", json={"name": "t", "label": "T", "elements": ["a"]})
    api.post("/api/parameters", json={"name": "p", "label": "P", "dimension_set_names": ["t"]})
    created = api.post("/api/curves", json=xy_curve(component_name=None, series=[series("p", [choice("point")], label="Mon P", value_axis="right")])).json()
    reopened = TestClient(create_http_app(build_application_container(tmp_path / "data", background_executor=ImmediateExecutor())))
    assert reopened.get("/api/study").json()["curves"] == [created]

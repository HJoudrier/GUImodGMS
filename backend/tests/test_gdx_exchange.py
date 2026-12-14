"""Tests de l'export / import GDX (logique avec un GDX simulé ; aller-retour réel si GAMS Transfer est installé)."""

import base64
import pickle
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import ImmediateExecutor
from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.adapters.outbound.persistence.sqlite_repository import SqliteRepository
from guimodgms.bootstrap import build_application_container
from guimodgms.domain.entities import (
    GdxContent, GdxDataSymbol, GdxRelationSymbol, GdxSetSymbol, GdxUnsupportedSymbol, RunRecord, RunStatus,
)
from guimodgms.domain.errors import ExternalToolUnavailableError


class InMemoryGdxGateway:
    """GDX simulé : « écrire » sérialise le contenu, « lire » le restitue (aucune dépendance GAMS)."""

    def __init__(self):
        self.last_written: GdxContent | None = None

    def write(self, content):
        self.last_written = content
        return pickle.dumps(content)

    def read(self, gdx_bytes):
        return pickle.loads(gdx_bytes)


def make_client(tmp_path, gateway):
    """Application complète branchée sur la passerelle GDX donnée."""
    container = build_application_container(tmp_path / "data", background_executor=ImmediateExecutor(), gdx_gateway=gateway)
    return TestClient(create_http_app(container))


@pytest.fixture()
def gateway():
    return InMemoryGdxGateway()


@pytest.fixture()
def client(tmp_path, gateway):
    return make_client(tmp_path, gateway)


def as_base64(content: GdxContent) -> str:
    return base64.b64encode(pickle.dumps(content)).decode()


def sample_gdx() -> GdxContent:
    """Un GDX typique : parent/sous-ensemble, paramètres typés et non typés, scalaire, variable, équation, ensemble 2-D."""
    return GdxContent(
        sets=[GdxSetSymbol("units", "Unités", "*", ("B1", "B2", "G1")), GdxSetSymbol("bess", "Batteries", "units", ("B1", "B2")),
              GdxSetSymbol("t", "Temps", "*", ("t1", "t2"))],
        data_symbols=[
            GdxDataSymbol("pmax", "parameter", "Puissance max", ("bess",), {("B1",): 40.5, ("B2",): 10.0}),
            GdxDataSymbol("avail", "parameter", "", ("bess", "t"), {("B1", "t1"): 1.0, ("B2", "t2"): 0.5}),
            GdxDataSymbol("eff", "parameter", "Rendement", (), {(): 0.9}),
            GdxDataSymbol("loose", "parameter", "Colonnes libres", ("*", "*"), {("a", "x"): 1.0, ("b", "x"): 2.0, ("a", "y"): 3.0}),
            GdxDataSymbol("soc", "variable", "Énergie", ("bess", "t"), {("B1", "t1"): 3.0, ("B2", "t2"): 4.5}),
        ],
        unsupported=[GdxUnsupportedSymbol("balance", "equation", "les équations ne sont pas importées")],
    )


def selection(**overrides):
    base = {"sets": [], "symbols": [], "new_components": [], "conflict_policy": "keep_existing"}
    base.update(overrides)
    return base


def post(client, path, content, **selection_overrides):
    body = {"gdx_base64": as_base64(content), "selection": selection(**selection_overrides)}
    if path.endswith("/data/import"):
        body["file_name"] = "demo.gdx"
    return client.post(path, json=body)


def data_selection(**overrides):
    base = {"set_names": [], "symbol_names": [], "elements_policy": "merge", "values_policy": "replace"}
    base.update(overrides)
    return base


def post_data(client, path, content, **selection_overrides):
    """Import de DONNÉES : sélection d'ensembles et de symboles à remplir dans le modèle déjà déclaré."""
    body = {"gdx_base64": as_base64(content), "selection": data_selection(**selection_overrides)}
    if path.endswith("/import"):
        body["file_name"] = "demo.gdx"
    return client.post(path, json=body)


# ---------------------------------------------------------------------- export


def test_export_contains_all_sets_parameters_and_optionally_run_outputs(tmp_path, client, gateway):
    client.post("/api/sets", json={"name": "units", "label": "Unités", "elements": ["B1", "B2"]})
    client.post("/api/sets", json={"name": "bess", "label": "Batteries", "elements": ["B1"], "parent_set_name": "units"})
    client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1"], "is_time_axis": True})
    client.post("/api/parameters", json={"name": "pmax", "label": "Pmax", "unit": "kW", "dimension_set_names": ["bess"]})
    client.post("/api/parameters", json={"name": "eff", "label": "Rendement", "dimension_set_names": []})
    client.put("/api/parameters/pmax/values", json={"entries": [{"index": ["B1"], "value": 40.5}]})
    client.post("/api/outputs", json={"name": "soc", "label": "Énergie", "unit": "kWh", "dimension_set_names": ["bess", "t"]})
    # Un calcul réussi avec des valeurs pour « soc » (écrit directement dans la base de test)
    repository = SqliteRepository(tmp_path / "data" / "study.sqlite3")
    now = datetime.now(timezone.utc)
    repository.save_run(RunRecord("run1", "essai", RunStatus.SUCCEEDED, "demo", now, now))
    repository.save_run_output_values("run1", "soc", {("B1", "t1"): 2.0})
    run_id = "run1"

    response = client.get("/api/gdx/export")
    assert response.status_code == 200 and 'filename="etude.gdx"' in response.headers["content-disposition"]
    content = gateway.last_written
    set_names = [s.name for s in content.sets]
    assert set_names.index("units") < set_names.index("bess") and "t" in set_names
    assert next(s for s in content.sets if s.name == "bess").parent_name == "units"
    assert next(s for s in content.sets if s.name == "units").parent_name == "*"
    pmax = next(s for s in content.data_symbols if s.name == "pmax")
    assert pmax.kind == "parameter" and pmax.records == {("B1",): 40.5} and pmax.description == "Pmax [kW]"
    assert next(s for s in content.data_symbols if s.name == "eff").records == {}  # sans valeur saisie : aucun enregistrement
    assert all(s.kind == "parameter" for s in content.data_symbols)  # pas de sorties sans calcul demandé

    client.get(f"/api/gdx/export?run_id={run_id}")
    exported = {s.name: s for s in gateway.last_written.data_symbols}
    assert exported["soc"].kind == "variable" and exported["soc"].records == {("B1", "t1"): 2.0}
    assert exported["pmax"].kind == "parameter"
    assert client.get("/api/gdx/export?run_id=nope").status_code == 404


# ---------------------------------------------------------------------- inspection et import


def test_inspect_lists_symbols_and_what_already_exists(client):
    client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1"]})
    client.post("/api/parameters", json={"name": "pmax", "label": "x", "dimension_set_names": []})
    body = client.post("/api/gdx/inspect", json={"gdx_base64": as_base64(sample_gdx())}).json()
    assert {s["name"]: s["exists_in_study"] for s in body["sets"]} == {"units": False, "bess": False, "t": True}
    symbols = {s["name"]: s for s in body["symbols"]}
    assert symbols["pmax"]["exists_in_study_as"] == "parameter" and symbols["soc"]["suggested_role"] == "output"
    assert symbols["avail"]["domain_names"] == ["bess", "t"] and symbols["loose"]["record_count"] == 3
    assert body["unsupported"] == [{"name": "balance", "kind": "equation", "reason": "les équations ne sont pas importées"}]


def test_import_selected_symbols_into_new_component_and_subcomponent(client):
    chosen = dict(
        new_components=[{"name": "storage", "label": "Stockage"}, {"name": "bess_sub", "label": "Batteries", "parent_component_name": "storage"}],
        sets=[{"name": "t", "is_time_axis": True}],
        symbols=[{"name": "pmax", "role": "parameter", "component_name": "bess_sub"},
                 {"name": "eff", "role": "parameter", "component_name": "storage"},
                 {"name": "soc", "role": "output", "component_name": "bess_sub"}],
    )
    preview = post(client, "/api/gdx/model/preview", sample_gdx(), **chosen).json()
    assert preview["blocking_errors"] == []
    by_name = {i["name"]: i for i in preview["items"]}
    # « bess » et son parent « units » sont ajoutés d'office parce que pmax et soc en dépendent
    assert "requis par" in by_name["bess"]["detail"] and "requis par" in by_name["units"]["detail"]
    assert client.get("/api/study").json()["sets"] == []  # l'aperçu n'écrit rien

    result = post(client, "/api/gdx/model/import", sample_gdx(), **chosen)
    assert result.status_code == 200, result.text
    study = client.get("/api/study").json()
    components = {c["name"]: c for c in study["components"]}
    assert components["bess_sub"]["parent_component_name"] == "storage"
    sets = {s["name"]: s for s in study["sets"]}
    assert set(sets) == {"units", "bess", "t"} and sets["bess"]["parent_set_name"] == "units" and sets["t"]["is_time_axis"] is True
    parameters = {p["name"]: p for p in study["parameters"]}
    assert set(parameters) == {"pmax", "eff"} and parameters["pmax"]["component_name"] == "bess_sub"
    assert parameters["pmax"]["label"] == "Puissance max"
    output = study["outputs"][0]
    assert output["name"] == "soc" and output["component_name"] == "bess_sub"
    # Import de MODÈLE : structure seulement. Ensembles vides, aucune valeur, aucun calcul « importé ».
    assert all(s["elements"] == [] for s in sets.values())
    assert client.get("/api/parameters/pmax/values").json()["entries"] == []
    assert client.get("/api/parameters/eff/values").json()["entries"] == []
    assert result.json()["run_id"] is None and client.get("/api/runs").json() == []


def test_data_import_fills_the_declared_model(client):
    client.post("/api/gdx/model/import", json={"gdx_base64": as_base64(sample_gdx()), "selection": selection(
        new_components=[{"name": "storage", "label": "Stockage"}],
        symbols=[{"name": "pmax", "component_name": "storage"}, {"name": "avail"}, {"name": "eff"}, {"name": "soc", "role": "output"}])})
    names = ["units", "bess", "t"]
    chosen = dict(set_names=names, symbol_names=["pmax", "avail", "eff", "soc"])
    preview = post_data(client, "/api/gdx/data/preview", sample_gdx(), **chosen).json()
    assert preview["blocking_errors"] == []
    by_name = {i["name"]: i for i in preview["items"]}
    assert by_name["units"]["detail"] == "éléments : +3 / −0" and by_name["pmax"]["detail"] == "2 valeur(s)"
    assert "Import GDX" in by_name["soc"]["detail"]
    assert client.get("/api/parameters/pmax/values").json()["entries"] == []  # l'aperçu n'écrit rien

    result = post_data(client, "/api/gdx/data/import", sample_gdx(), **chosen)
    assert result.status_code == 200, result.text
    sets = {s["name"]: s for s in client.get("/api/study").json()["sets"]}
    assert sets["units"]["elements"] == ["B1", "B2", "G1"] and sets["bess"]["elements"] == ["B1", "B2"] and sets["t"]["elements"] == ["t1", "t2"]
    assert client.get("/api/parameters/pmax/values").json()["entries"] == [
        {"index": ["B1"], "value": 40.5}, {"index": ["B2"], "value": 10.0}]
    assert client.get("/api/parameters/eff/values").json()["entries"] == [{"index": [], "value": 0.9}]
    # La sortie a ses valeurs dans un calcul « importé »
    run_id = result.json()["run_id"]
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["runner_kind"] == "gdx_import" and run["status"] == "succeeded" and run["label"].startswith("Import GDX")
    values = client.get(f"/api/runs/{run_id}/outputs/soc").json()["entries"]
    assert {tuple(e["index"]): e["value"] for e in values} == {("B1", "t1"): 3.0, ("B2", "t2"): 4.5}
    # Les définitions du modèle n'ont pas bougé
    assert next(p for p in client.get("/api/study").json()["parameters"] if p["name"] == "pmax")["component_name"] == "storage"


def test_data_import_never_creates_or_changes_the_model(client):
    assert client.get("/api/study").json()["parameters"] == []
    unknown = post_data(client, "/api/gdx/data/preview", sample_gdx(), set_names=["t"], symbol_names=["pmax"]).json()
    assert any("n'existe pas dans le modèle" in e for e in unknown["blocking_errors"])
    refused = post_data(client, "/api/gdx/data/import", sample_gdx(), symbol_names=["pmax"])
    assert refused.status_code == 422 and client.get("/api/study").json()["parameters"] == []
    assert post_data(client, "/api/gdx/data/preview", sample_gdx()).json()["blocking_errors"] == ["Aucun ensemble ni symbole sélectionné."]


def test_data_import_checks_dimensions_elements_and_file_content(client):
    client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1"]})
    client.post("/api/sets", json={"name": "bess", "label": "Batteries", "elements": ["B1"]})
    client.post("/api/parameters", json={"name": "pmax", "label": "x", "dimension_set_names": ["bess"]})
    client.post("/api/parameters", json={"name": "avail", "label": "x", "dimension_set_names": ["bess"]})  # 1 dimension, 2 dans le fichier
    client.post("/api/parameters", json={"name": "eff", "label": "x", "dimension_set_names": []})
    content = sample_gdx()
    content.data_symbols.append(GdxDataSymbol("bad", "parameter", "", ("t",), {("t1",): float("inf")}))
    client.post("/api/parameters", json={"name": "bad", "label": "x", "dimension_set_names": ["t"]})

    wrong_dimensions = post_data(client, "/api/gdx/data/preview", content, symbol_names=["avail"]).json()
    assert any("dimension(s) dans le fichier" in e for e in wrong_dimensions["blocking_errors"])
    # B2 n'est pas dans l'ensemble « bess » du modèle : il faut charger l'ensemble aussi
    missing_element = post_data(client, "/api/gdx/data/preview", content, symbol_names=["pmax"]).json()
    assert any("B2" in e for e in missing_element["blocking_errors"])
    assert post_data(client, "/api/gdx/data/preview", content, symbol_names=["pmax"], set_names=["bess"]).json()["blocking_errors"] == []
    infinite = post_data(client, "/api/gdx/data/preview", content, symbol_names=["bad"]).json()
    assert any("fini" in e.lower() for e in infinite["blocking_errors"])
    assert any("équations" in e for e in post_data(client, "/api/gdx/data/preview", content, symbol_names=["balance"]).json()["blocking_errors"])
    assert any("absent du fichier" in e for e in post_data(client, "/api/gdx/data/preview", content, set_names=["nope"]).json()["blocking_errors"])


def test_data_policies_merge_or_replace_elements_and_values(client):
    client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t2", "t9"]})
    client.post("/api/sets", json={"name": "units", "label": "Unités", "elements": []})
    client.post("/api/sets", json={"name": "bess", "label": "Batteries", "elements": [], "parent_set_name": "units"})
    client.post("/api/parameters", json={"name": "pmax", "label": "x", "dimension_set_names": ["bess"]})
    client.put("/api/parameters/pmax/values", json={"entries": []})
    base = dict(set_names=["units", "bess", "t"], symbol_names=["pmax"])
    post_data(client, "/api/gdx/data/import", sample_gdx(), **base)
    sets = {s["name"]: s["elements"] for s in client.get("/api/study").json()["sets"]}
    assert sets["t"] == ["t2", "t9", "t1"]  # fusion : éléments actuels puis nouveaux
    post_data(client, "/api/gdx/data/import", sample_gdx(), elements_policy="replace", **base)
    assert {s["name"]: s["elements"] for s in client.get("/api/study").json()["sets"]}["t"] == ["t1", "t2"]

    # valeurs : « fusionner » conserve les index absents du fichier ; « remplacer » les efface
    client.put("/api/parameters/pmax/values", json={"entries": [{"index": ["B1"], "value": 1.0}, {"index": ["B2"], "value": 2.0}]})
    smaller = sample_gdx()
    smaller.data_symbols[0] = GdxDataSymbol("pmax", "parameter", "", ("bess",), {("B1",): 99.0})
    post_data(client, "/api/gdx/data/import", smaller, symbol_names=["pmax"], values_policy="merge")
    assert {tuple(e["index"]): e["value"] for e in client.get("/api/parameters/pmax/values").json()["entries"]} == {("B1",): 99.0, ("B2",): 2.0}
    post_data(client, "/api/gdx/data/import", smaller, symbol_names=["pmax"], values_policy="replace")
    assert client.get("/api/parameters/pmax/values").json()["entries"] == [{"index": ["B1"], "value": 99.0}]
    assert post_data(client, "/api/gdx/data/preview", smaller, symbol_names=["pmax"], values_policy="bizarre").json()["blocking_errors"]


def test_untyped_domains_are_inferred_or_mapped_to_an_existing_set(client):
    client.post("/api/sets", json={"name": "letters", "label": "Lettres", "elements": ["a", "b"]})
    chosen = dict(symbols=[{"name": "loose", "role": "parameter", "dimension_set_names": ["letters", "loose_cols"]}])
    assert post(client, "/api/gdx/model/import", sample_gdx(), include_set_elements=True, **chosen).status_code == 200
    study = client.get("/api/study").json()
    inferred = next(s for s in study["sets"] if s["name"] == "loose_cols")
    assert inferred["elements"] == ["x", "y"]  # éléments déduits du fichier, car demandés
    assert next(p for p in study["parameters"] if p["name"] == "loose")["dimension_set_names"] == ["letters", "loose_cols"]
    # Valeur de dimension non typée sans choix : ensemble par défaut « <nom>_dim<k> » déduit
    assert post(client, "/api/gdx/model/preview", sample_gdx(), symbols=[{"name": "loose"}]).json()["blocking_errors"] == []


def test_selection_errors_are_reported_without_writing(client):
    content = sample_gdx()
    content.data_symbols.append(GdxDataSymbol("bad", "parameter", "", ("t",), {("t1",): float("inf")}))
    content.sets.append(GdxSetSymbol("dirty", "", "*", ("ok", "a.b")))
    unknown_component = post(client, "/api/gdx/model/preview", content, symbols=[{"name": "eff", "component_name": "ghost"}]).json()
    assert any("ghost" in e for e in unknown_component["blocking_errors"])
    not_importable = post(client, "/api/gdx/model/preview", content, symbols=[{"name": "balance"}, {"name": "absent"}]).json()
    assert any("équations" in e for e in not_importable["blocking_errors"]) and any("absent du fichier" in e for e in not_importable["blocking_errors"])
    # Les éléments sont des données : ils ne sont contrôlés que si on demande à les reprendre dans le modèle.
    assert post(client, "/api/gdx/model/preview", content, sets=[{"name": "dirty"}]).json()["blocking_errors"] == []
    dirty = post(client, "/api/gdx/model/preview", content, sets=[{"name": "dirty"}], include_set_elements=True).json()
    assert any("a.b" in e for e in dirty["blocking_errors"])
    assert post(client, "/api/gdx/model/preview", content).json()["blocking_errors"] == ["Aucun symbole sélectionné."]
    refused = post(client, "/api/gdx/model/import", content, symbols=[{"name": "balance"}])
    assert refused.status_code == 422
    assert client.get("/api/study").json()["parameters"] == [] and client.get("/api/runs").json() == []


def cyclic_gdx() -> GdxContent:
    """GDX aux domaines problématiques : lui-même, cycle a ↔ b, domaine par alias, domaine introuvable, relation."""
    return GdxContent(
        sets=[
            GdxSetSymbol("self_ref", "Domaine lui-même", "self_ref", ("s1", "s2")),
            GdxSetSymbol("a", "A", "b", ("x", "y")),
            GdxSetSymbol("b", "B", "a", ("x", "y")),
            GdxSetSymbol("via_alias", "Par alias", "alias_of_i", ("i1",)),
            GdxSetSymbol("i", "I", "*", ("i1", "i2")),
            GdxSetSymbol("j", "J", "*", ("j1", "j2")),
            GdxSetSymbol("orphan", "Orphelin", "missing", ("o1",)),
            GdxSetSymbol("child_of_a", "Fils de a", "a", ("x",)),
        ],
        relations=[GdxRelationSymbol("link", "Lien i-j", ("i", "j"), (("i1", "j1"), ("i2", "j2"))),
                   GdxRelationSymbol("loose_map", "Libre", ("*", "*"), (("p", "q"),)),
                   GdxRelationSymbol("under_alias", "Via alias", ("alias_of_i", "j"), (("i1", "j2"),))],
        aliases={"alias_of_i": "i"},
    )


def test_sets_whose_domain_is_themselves_or_cyclic_fall_back_to_the_universe(client):
    inspected = {s["name"]: s for s in client.post("/api/gdx/inspect", json={"gdx_base64": as_base64(cyclic_gdx())}).json()["sets"]}
    assert "lui-même" in inspected["self_ref"]["parent_problem"] and "cycle" in inspected["a"]["parent_problem"]
    assert "introuvable" in inspected["orphan"]["parent_problem"]
    assert inspected["via_alias"]["parent_name"] == "i" and inspected["via_alias"]["parent_problem"] is None
    assert inspected["child_of_a"]["parent_problem"] is None  # fils d'un membre du cycle : son parent reste utilisable
    assert inspected["link"]["dimension"] == 2 and inspected["link"]["domain_names"] == ["i", "j"] and inspected["link"]["element_count"] == 2
    assert inspected["under_alias"]["domain_names"] == ["i", "j"]

    names = ["self_ref", "a", "b", "via_alias", "orphan", "child_of_a", "i"]
    preview = post(client, "/api/gdx/model/preview", cyclic_gdx(), sets=[{"name": n} for n in names]).json()
    assert preview["blocking_errors"] == []
    assert post(client, "/api/gdx/model/import", cyclic_gdx(), sets=[{"name": n} for n in names]).status_code == 200
    sets = {s["name"]: s for s in client.get("/api/study").json()["sets"]}
    assert all(sets[n]["parent_set_name"] is None for n in ("self_ref", "a", "b", "orphan", "i"))
    assert sets["via_alias"]["parent_set_name"] == "i" and sets["child_of_a"]["parent_set_name"] == "a"


def test_user_can_force_a_set_onto_the_universe(client):
    content = GdxContent(sets=[GdxSetSymbol("units", "", "*", ("B1", "B2")), GdxSetSymbol("bess", "", "units", ("B1",))])
    preview = post(client, "/api/gdx/model/preview", content, sets=[{"name": "bess", "use_universe": True}]).json()
    assert preview["blocking_errors"] == [] and [i["name"] for i in preview["items"]] == ["bess"]  # « units » n'est plus requis
    assert "universel" in preview["items"][0]["detail"]
    assert post(client, "/api/gdx/model/import", content, sets=[{"name": "bess", "use_universe": True}]).status_code == 200
    assert client.get("/api/study").json()["sets"][0]["parent_set_name"] is None


def test_multidimensional_sets_are_imported_with_their_dimensions(client):
    chosen = dict(sets=[{"name": "link"}, {"name": "under_alias"}, {"name": "loose_map", "dimension_set_names": ["p_set", "q_set"]}],
                  include_set_elements=True)
    preview = post(client, "/api/gdx/model/preview", cyclic_gdx(), **chosen).json()
    assert preview["blocking_errors"] == []
    by_name = {i["name"]: i for i in preview["items"]}
    assert "n-uplet" in by_name["link"]["detail"] and "requis par" in by_name["i"]["detail"] and "déduit" in by_name["p_set"]["detail"]
    assert post(client, "/api/gdx/model/import", cyclic_gdx(), **chosen).status_code == 200
    sets = {s["name"]: s for s in client.get("/api/study").json()["sets"]}
    assert sets["link"]["dimension_set_names"] == ["i", "j"] and sets["link"]["tuples"] == [["i1", "j1"], ["i2", "j2"]]
    assert sets["under_alias"]["dimension_set_names"] == ["i", "j"]
    assert sets["loose_map"]["dimension_set_names"] == ["p_set", "q_set"] and sets["p_set"]["elements"] == ["p"]
    # Réimport : rien à changer
    again = post(client, "/api/gdx/model/preview", cyclic_gdx(), **chosen).json()
    assert {i["status"] for i in again["items"]} == {"identical"}


def test_a_multidimensional_set_cannot_be_used_as_a_symbol_dimension(client):
    content = cyclic_gdx()
    content.data_symbols.append(GdxDataSymbol("bad", "parameter", "", ("link",), {("i1",): 1.0}))
    preview = post(client, "/api/gdx/model/preview", content, symbols=[{"name": "bad"}]).json()
    assert any("multidimensionnel" in e for e in preview["blocking_errors"])


def test_relations_are_exported_and_survive_a_round_trip(client, gateway):
    client.post("/api/sets", json={"name": "i", "label": "I", "elements": ["i1", "i2"]})
    client.post("/api/sets", json={"name": "j", "label": "J", "elements": ["j1"]})
    client.post("/api/sets", json={"name": "link", "label": "Lien", "dimension_set_names": ["i", "j"], "tuples": [["i1", "j1"]]})
    assert client.get("/api/gdx/export").status_code == 200
    exported = gateway.last_written
    assert [r.name for r in exported.relations] == ["link"] and exported.relations[0].tuples == (("i1", "j1"),)
    assert [s.name for s in exported.sets] == ["i", "j"]


def test_existing_names_follow_the_keep_or_overwrite_policy(client):
    client.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"]})
    client.post("/api/sets", json={"name": "units", "label": "Unités", "elements": ["B1", "B2", "G1"]})
    client.post("/api/sets", json={"name": "bess", "label": "Batteries", "elements": ["B1", "B2"], "parent_set_name": "units"})
    client.post("/api/parameters", json={"name": "pmax", "label": "Mon libellé", "dimension_set_names": ["bess"]})
    client.put("/api/parameters/pmax/values", json={"entries": [{"index": ["B1"], "value": 1.0}]})
    chosen = dict(symbols=[{"name": "pmax"}])
    preview = post(client, "/api/gdx/model/preview", sample_gdx(), **chosen).json()
    assert preview["has_differences"] is True and {i["name"]: i["status"] for i in preview["items"]}["pmax"] == "different"

    post(client, "/api/gdx/model/import", sample_gdx(), **chosen)  # garder l'existant
    assert client.get("/api/parameters/pmax/values").json()["entries"] == [{"index": ["B1"], "value": 1.0}]
    post(client, "/api/gdx/model/import", sample_gdx(), conflict_policy="overwrite", **chosen)
    # « remplacer » met à jour la définition, jamais les valeurs (c'est le rôle de l'import de données)
    assert client.get("/api/parameters/pmax/values").json()["entries"] == [{"index": ["B1"], "value": 1.0}]
    assert next(p for p in client.get("/api/study").json()["parameters"] if p["name"] == "pmax")["label"] == "Puissance max"

    clash = post(client, "/api/gdx/model/preview", sample_gdx(), symbols=[{"name": "pmax", "role": "output"}]).json()
    assert clash["blocking_errors"] and {i["name"]: i["status"] for i in clash["items"]}["pmax"] == "conflict"


def test_invalid_payloads_and_missing_library_are_reported(tmp_path, client):
    assert client.post("/api/gdx/inspect", json={"gdx_base64": "***pas du base64***"}).status_code == 422

    class MissingLibraryGateway:
        def read(self, gdx_bytes):
            raise ExternalToolUnavailableError("Bibliothèque GAMS Transfer introuvable. Installez-la.")

        write = read

    missing = make_client(tmp_path / "missing", MissingLibraryGateway())
    response = missing.get("/api/gdx/export")
    assert response.status_code == 503 and "GAMS Transfer" in response.json()["detail"]


# ---------------------------------------------------------------------- vrai fichier GDX (si GAMS Transfer est installé)


def test_real_gdx_round_trip_through_the_api(tmp_path):
    pytest.importorskip("gams.transfer")
    from guimodgms.adapters.outbound.gdx.gams_transfer_gdx_gateway import GamsTransferGdxGateway
    from guimodgms.domain.errors import ExternalToolUnavailableError as Unavailable

    real_gateway = GamsTransferGdxGateway()
    try:
        real_gateway.write(GdxContent())
    except Unavailable:
        pytest.skip("aucun dossier système GAMS utilisable")
    source = make_client(tmp_path / "a", real_gateway)
    source.post("/api/sets", json={"name": "units", "label": "Unités é", "elements": ["B1", "B2"]})
    source.post("/api/sets", json={"name": "bess", "label": "Batteries", "elements": ["B1"], "parent_set_name": "units"})
    source.post("/api/sets", json={"name": "t", "label": "Temps", "elements": ["t1", "t2"], "is_time_axis": True})
    source.post("/api/parameters", json={"name": "pmax", "label": "Pmax", "unit": "kW", "dimension_set_names": ["bess"]})
    source.post("/api/parameters", json={"name": "eff", "label": "Rendement", "dimension_set_names": []})
    source.put("/api/parameters/pmax/values", json={"entries": [{"index": ["B1"], "value": 40.5}]})
    source.put("/api/parameters/eff/values", json={"entries": [{"index": [], "value": 0.9}]})
    source.post("/api/outputs", json={"name": "soc", "label": "Énergie", "dimension_set_names": ["bess", "t"]})
    gdx_bytes = source.get("/api/gdx/export").content
    assert gdx_bytes[:4] != b"" and len(gdx_bytes) > 100
    inspection = source.post("/api/gdx/inspect", json={"gdx_base64": base64.b64encode(gdx_bytes).decode()}).json()
    assert {s["name"] for s in inspection["sets"]} == {"units", "bess", "t"}
    assert {s["name"]: s["kind"] for s in inspection["symbols"]} == {"pmax": "parameter", "eff": "parameter"}

    target = make_client(tmp_path / "b", real_gateway)
    encoded = base64.b64encode(gdx_bytes).decode()
    body = {"gdx_base64": encoded, "selection": selection(
        sets=[{"name": "t", "is_time_axis": True}], new_components=[{"name": "storage", "label": "Stockage"}],
        symbols=[{"name": "pmax", "component_name": "storage"}, {"name": "eff", "component_name": "storage"}])}
    assert target.post("/api/gdx/model/import", json=body).status_code == 200
    assert target.get("/api/parameters/pmax/values").json()["entries"] == []  # le modèle est déclaré, sans données
    assert next(s for s in target.get("/api/study").json()["sets"] if s["name"] == "t")["elements"] == []
    data = {"gdx_base64": encoded, "file_name": "etude.gdx", "selection": data_selection(set_names=["units", "bess", "t"], symbol_names=["pmax", "eff"])}
    assert target.post("/api/gdx/data/import", json=data).status_code == 200
    assert next(s for s in target.get("/api/study").json()["sets"] if s["name"] == "t")["elements"] == ["t1", "t2"]
    assert target.get("/api/parameters/pmax/values").json()["entries"] == [{"index": ["B1"], "value": 40.5}]
    assert target.get("/api/parameters/eff/values").json()["entries"] == [{"index": [], "value": 0.9}]
    assert next(s for s in target.get("/api/study").json()["sets"] if s["name"] == "units")["label"] == "Unités é"


def test_real_gdx_with_alias_and_multidimensional_sets(tmp_path):
    """Un vrai GDX : ensemble défini sur un alias, relations (typées ou non) importées via l'API."""
    pytest.importorskip("gams.transfer")
    import gams.transfer as gams_transfer
    from guimodgms.adapters.outbound.gdx.gams_transfer_gdx_gateway import GamsTransferGdxGateway
    from guimodgms.domain.errors import ExternalToolUnavailableError as Unavailable

    real_gateway = GamsTransferGdxGateway()
    try:
        container = real_gateway._new_container(gams_transfer)
    except Unavailable:
        pytest.skip("aucun dossier système GAMS utilisable")
    i = gams_transfer.Set(container, "i", records=["i1", "i2"])
    j = gams_transfer.Set(container, "j", records=["j1", "j2"])
    alias_of_i = gams_transfer.Alias(container, "ai", i)
    gams_transfer.Set(container, "map", domain=[i, j], records=[("i1", "j1"), ("i2", "j2")], description="Carte")
    gams_transfer.Set(container, "map2", domain=[alias_of_i, j], records=[("i1", "j2")])
    gams_transfer.Set(container, "sub", domain=[alias_of_i], records=["i1"])
    gams_transfer.Set(container, "loose", domain=["*", "*"], records=[("p", "q")])
    gdx_path = tmp_path / "source.gdx"
    container.write(str(gdx_path))
    encoded = base64.b64encode(gdx_path.read_bytes()).decode()

    client = make_client(tmp_path / "app", real_gateway)
    inspection = {s["name"]: s for s in client.post("/api/gdx/inspect", json={"gdx_base64": encoded}).json()["sets"]}
    assert inspection["map"]["dimension"] == 2 and inspection["map2"]["domain_names"] == ["i", "j"]
    assert inspection["sub"]["parent_name"] == "i" and inspection["sub"]["parent_problem"] is None
    body = {"gdx_base64": encoded, "selection": selection(
        sets=[{"name": "map"}, {"name": "map2"}, {"name": "sub"}, {"name": "loose", "dimension_set_names": ["p_set", "q_set"]}],
        include_set_elements=True)}
    assert client.post("/api/gdx/model/import", json=body).status_code == 200
    sets = {s["name"]: s for s in client.get("/api/study").json()["sets"]}
    assert sets["map"]["tuples"] == [["i1", "j1"], ["i2", "j2"]] and sets["map2"]["dimension_set_names"] == ["i", "j"]
    assert sets["sub"]["parent_set_name"] == "i" and sets["loose"]["dimension_set_names"] == ["p_set", "q_set"]
    # Et la relation ressort dans un GDX
    exported = client.get("/api/gdx/export").content
    reread = real_gateway.read(exported)
    assert {r.name for r in reread.relations} == {"map", "map2", "loose"}

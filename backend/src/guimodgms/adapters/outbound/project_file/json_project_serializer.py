"""Adaptateur JSON : écrit et lit un projet complet (`ProjectContent`) dans un fichier texte lisible et versionné."""

from __future__ import annotations

import json
import math
from datetime import datetime
from typing import Any

from guimodgms.domain.entities import (
    ComponentDefinition,
    CurveAxisDefinition,
    CurveDefinition,
    CurveSeriesDefinition,
    DimensionChoice,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    ProjectContent,
    ProjectRun,
    RunRecord,
    RunStatus,
    ScenarioDefinition,
    SetDefinition,
)
from guimodgms.domain.errors import ValidationFailure

PROJECT_FORMAT_NAME = "guimodgms-project"
PROJECT_FORMAT_VERSION = 1


# ---------------------------------------------------------------------- écriture

def _values_to_json(values: IndexedValues) -> dict[str, list]:
    """Valeurs indexées -> {"keys": [[...]], "values": [...]} (compact, ordre conservé)."""
    return {"keys": [list(key) for key in values], "values": list(values.values())}


def _choices_to_json(choices: tuple[DimensionChoice, ...]) -> list[dict]:
    """Traitements de dimensions -> liste JSON."""
    return [{"mode": choice.mode, "element": choice.element} for choice in choices]


def _axis_to_json(axis: CurveAxisDefinition | None) -> dict | None:
    """Axe de courbe -> dictionnaire JSON."""
    if axis is None:
        return None
    return {"source_kind": axis.source_kind, "source_name": axis.source_name, "label": axis.label,
            "dimension_choices": _choices_to_json(axis.dimension_choices)}


def _curve_to_json(curve: CurveDefinition) -> dict:
    """Courbe personnalisée -> dictionnaire JSON."""
    return {
        "curve_id": curve.curve_id, "label": curve.label, "description": curve.description,
        "component_name": curve.component_name, "mode": curve.mode, "chart_type": curve.chart_type,
        "x_axis": _axis_to_json(curve.x_axis), "y_axis": _axis_to_json(curve.y_axis),
        "series": [{
            "quantity_kind": series.quantity_kind, "quantity_name": series.quantity_name, "label": series.label,
            "chart_type": series.chart_type, "value_axis": series.value_axis,
            "dimension_choices": _choices_to_json(series.dimension_choices),
        } for series in curve.series],
    }


def _run_to_json(project_run: ProjectRun) -> dict:
    """Calcul de l'historique (trace + valeurs de sortie) -> dictionnaire JSON."""
    record = project_run.record
    return {
        "run_id": record.run_id, "label": record.label, "status": record.status.value, "runner_kind": record.runner_kind,
        "created_at": record.created_at.isoformat(),
        "finished_at": record.finished_at.isoformat() if record.finished_at else None,
        "log_text": record.log_text, "error_message": record.error_message,
        "scenario_id": record.scenario_id, "scenario_label": record.scenario_label,
        "output_values": {name: _values_to_json(values) for name, values in project_run.output_values.items()},
    }


# ---------------------------------------------------------------------- lecture

def _require(condition: bool, message: str) -> None:
    """Lève une erreur de validation lisible si la condition n'est pas remplie."""
    if not condition:
        raise ValidationFailure(f"Fichier de projet invalide : {message}")


def _as_list(raw: Any, where: str) -> list:
    """Vérifie qu'une valeur lue est une liste."""
    _require(isinstance(raw, list), f"« {where} » doit être une liste.")
    return raw


def _as_dict(raw: Any, where: str) -> dict:
    """Vérifie qu'une valeur lue est un objet JSON."""
    _require(isinstance(raw, dict), f"« {where} » doit être un objet.")
    return raw


def _as_str_tuple(raw: Any, where: str) -> tuple[str, ...]:
    """Vérifie qu'une valeur lue est une liste de textes et la convertit en tuple."""
    items = _as_list(raw, where)
    _require(all(isinstance(item, str) for item in items), f"« {where} » doit contenir uniquement du texte.")
    return tuple(items)


def _values_from_json(raw: Any, where: str) -> IndexedValues:
    """{"keys": [[...]], "values": [...]} -> valeurs indexées (nombres finis exigés)."""
    block = _as_dict(raw, where)
    keys, values = _as_list(block.get("keys"), f"{where}.keys"), _as_list(block.get("values"), f"{where}.values")
    _require(len(keys) == len(values), f"« {where} » : autant de clés que de valeurs attendues.")
    result: IndexedValues = {}
    for key, value in zip(keys, values):
        index_tuple = _as_str_tuple(key, f"{where}.keys")
        _require(isinstance(value, (int, float)) and not isinstance(value, bool), f"« {where} » : valeur non numérique.")
        _require(math.isfinite(float(value)), f"« {where} » : valeur non finie.")
        _require(index_tuple not in result, f"« {where} » : index {list(index_tuple)} en double.")
        result[index_tuple] = float(value)
    return result


def _choices_from_json(raw: Any, where: str) -> tuple[DimensionChoice, ...]:
    """Liste JSON -> traitements de dimensions."""
    choices = []
    for item in _as_list(raw, where):
        item = _as_dict(item, where)
        choices.append(DimensionChoice(mode=str(item.get("mode", "")), element=item.get("element")))
    return tuple(choices)


def _axis_from_json(raw: Any, where: str) -> CurveAxisDefinition | None:
    """Dictionnaire JSON -> axe de courbe (None si absent)."""
    if raw is None:
        return None
    item = _as_dict(raw, where)
    return CurveAxisDefinition(
        source_kind=str(item.get("source_kind", "")), source_name=str(item.get("source_name", "")),
        label=str(item.get("label", "")), dimension_choices=_choices_from_json(item.get("dimension_choices", []), where),
    )


def _curve_from_json(raw: Any) -> CurveDefinition:
    """Dictionnaire JSON -> courbe personnalisée."""
    item = _as_dict(raw, "curves[]")
    x_axis = _axis_from_json(item.get("x_axis"), "curves[].x_axis")
    _require(x_axis is not None, "une courbe n'a pas d'axe des abscisses.")
    return CurveDefinition(
        curve_id=str(item["curve_id"]), label=str(item.get("label", "")), description=str(item.get("description", "")),
        component_name=item.get("component_name"), mode=str(item.get("mode", "")), chart_type=str(item.get("chart_type", "")),
        x_axis=x_axis, y_axis=_axis_from_json(item.get("y_axis"), "curves[].y_axis"),
        series=tuple(
            CurveSeriesDefinition(
                quantity_kind=str(series.get("quantity_kind", "")), quantity_name=str(series.get("quantity_name", "")),
                label=str(series.get("label", "")), chart_type=series.get("chart_type"),
                value_axis=str(series.get("value_axis", "left")),
                dimension_choices=_choices_from_json(series.get("dimension_choices", []), "curves[].series[]"),
            ) for series in (_as_dict(entry, "curves[].series[]") for entry in _as_list(item.get("series", []), "curves[].series")
                             )
        ),
    )


def _run_from_json(raw: Any) -> ProjectRun:
    """Dictionnaire JSON -> calcul de l'historique."""
    item = _as_dict(raw, "runs[]")
    try:
        status = RunStatus(item["status"])
        record = RunRecord(
            run_id=str(item["run_id"]), label=str(item.get("label", "")), status=status, runner_kind=str(item.get("runner_kind", "")),
            created_at=datetime.fromisoformat(item["created_at"]),
            finished_at=datetime.fromisoformat(item["finished_at"]) if item.get("finished_at") else None,
            log_text=str(item.get("log_text", "")), error_message=str(item.get("error_message", "")),
            scenario_id=item.get("scenario_id"), scenario_label=str(item.get("scenario_label", "")),
        )
    except (KeyError, ValueError, TypeError) as error:
        raise ValidationFailure(f"Fichier de projet invalide : calcul illisible ({error}).") from error
    output_values = {
        str(name): _values_from_json(values, f"runs[{record.run_id}].output_values.{name}")
        for name, values in _as_dict(item.get("output_values", {}), "runs[].output_values").items()
    }
    return ProjectRun(record=record, output_values=output_values)


def _scenario_to_json(scenario: ScenarioDefinition) -> dict:
    """Scénario -> dictionnaire JSON."""
    return {
        "scenario_id": scenario.scenario_id, "label": scenario.label, "description": scenario.description,
        "created_at": scenario.created_at.isoformat(),
        "parameter_values": {name: _values_to_json(values) for name, values in scenario.parameter_values.items()},
    }


def _scenario_from_json(raw: Any) -> ScenarioDefinition:
    """Dictionnaire JSON -> scénario."""
    item = _as_dict(raw, "scenarios[]")
    return ScenarioDefinition(
        scenario_id=str(item["scenario_id"]), label=str(item.get("label", "")), description=str(item.get("description", "")),
        created_at=datetime.fromisoformat(item["created_at"]),
        parameter_values={
            str(name): _values_from_json(values, f"scenarios[{item['scenario_id']}].parameter_values.{name}")
            for name, values in _as_dict(item.get("parameter_values", {}), "scenarios[].parameter_values").items()
        },
    )


class JsonProjectSerializer:
    """Implémente `ProjectSerializer` : un seul document JSON portant le nom et la version du format."""

    def to_text(self, content: ProjectContent) -> str:
        """Produit le texte JSON complet du projet (indenté pour rester lisible et comparable)."""
        document = {
            "format": PROJECT_FORMAT_NAME, "version": PROJECT_FORMAT_VERSION,
            "exported_at": (content.exported_at or datetime.now()).isoformat(timespec="seconds"),
            "sets": [{
                "name": s.name, "label": s.label, "description": s.description, "parent_set_name": s.parent_set_name,
                "is_time_axis": s.is_time_axis, "elements": list(s.elements),
                "dimension_set_names": list(s.dimension_set_names), "tuples": [list(member) for member in s.tuples],
            } for s in content.sets],
            "components": [{
                "name": c.name, "label": c.label, "description": c.description, "color": c.color,
                "parent_component_name": c.parent_component_name,
            } for c in content.components],
            "parameters": [{
                "name": p.name, "label": p.label, "unit": p.unit, "description": p.description,
                "dimension_set_names": list(p.dimension_set_names), "component_name": p.component_name,
                "default_value": p.default_value,
            } for p in content.parameters],
            "parameter_values": {name: _values_to_json(values) for name, values in content.parameter_values.items()},
            "outputs": [{
                "name": o.name, "label": o.label, "unit": o.unit, "description": o.description,
                "dimension_set_names": list(o.dimension_set_names), "component_name": o.component_name,
            } for o in content.outputs],
            "curves": [_curve_to_json(curve) for curve in content.curves],
            "runs": [_run_to_json(project_run) for project_run in content.runs],
            "scenarios": [_scenario_to_json(scenario) for scenario in content.scenarios],
        }
        return json.dumps(document, ensure_ascii=False, indent=1)

    def from_text(self, text: str) -> ProjectContent:
        """Lit un projet ; lève `ValidationFailure` si le texte n'est pas du JSON de ce format (la cohérence métier est
        vérifiée ensuite par `validate_project_content`)."""
        try:
            document = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValidationFailure(f"Ce fichier n'est pas un projet : JSON illisible ({error.msg}, ligne {error.lineno}).") from error
        _require(isinstance(document, dict) and document.get("format") == PROJECT_FORMAT_NAME,
                 "ce n'est pas un fichier de projet GUImodGMS.")
        version = document.get("version")
        _require(isinstance(version, int) and version <= PROJECT_FORMAT_VERSION,
                 f"version du format ({version}) plus récente que celle prise en charge ({PROJECT_FORMAT_VERSION}).")
        try:
            return ProjectContent(
                sets=[
                    SetDefinition(
                        name=str(item["name"]), label=str(item.get("label", item["name"])), description=str(item.get("description", "")),
                        parent_set_name=item.get("parent_set_name"), is_time_axis=bool(item.get("is_time_axis", False)),
                        elements=_as_str_tuple(item.get("elements", []), "sets[].elements"),
                        dimension_set_names=_as_str_tuple(item.get("dimension_set_names", []), "sets[].dimension_set_names"),
                        tuples=tuple(_as_str_tuple(member, "sets[].tuples") for member in _as_list(item.get("tuples", []), "sets[].tuples")),
                    ) for item in (_as_dict(entry, "sets[]") for entry in _as_list(document.get("sets", []), "sets"))
                ],
                components=[
                    ComponentDefinition(
                        name=str(item["name"]), label=str(item.get("label", item["name"])), description=str(item.get("description", "")),
                        color=str(item.get("color", "#38BDF8")), parent_component_name=item.get("parent_component_name"),
                    ) for item in (_as_dict(entry, "components[]") for entry in _as_list(document.get("components", []), "components"))
                ],
                parameters=[
                    ParameterDefinition(
                        name=str(item["name"]), label=str(item.get("label", item["name"])), unit=str(item.get("unit", "")),
                        description=str(item.get("description", "")),
                        dimension_set_names=_as_str_tuple(item.get("dimension_set_names", []), "parameters[].dimension_set_names"),
                        component_name=item.get("component_name"),
                        default_value=float(item["default_value"]) if item.get("default_value") is not None else None,
                    ) for item in (_as_dict(entry, "parameters[]") for entry in _as_list(document.get("parameters", []), "parameters"))
                ],
                outputs=[
                    OutputDefinition(
                        name=str(item["name"]), label=str(item.get("label", item["name"])), unit=str(item.get("unit", "")),
                        description=str(item.get("description", "")),
                        dimension_set_names=_as_str_tuple(item.get("dimension_set_names", []), "outputs[].dimension_set_names"),
                        component_name=item.get("component_name"),
                    ) for item in (_as_dict(entry, "outputs[]") for entry in _as_list(document.get("outputs", []), "outputs"))
                ],
                curves=[_curve_from_json(entry) for entry in _as_list(document.get("curves", []), "curves")],
                parameter_values={
                    str(name): _values_from_json(values, f"parameter_values.{name}")
                    for name, values in _as_dict(document.get("parameter_values", {}), "parameter_values").items()
                },
                runs=[_run_from_json(entry) for entry in _as_list(document.get("runs", []), "runs")],
                scenarios=[_scenario_from_json(entry) for entry in _as_list(document.get("scenarios", []), "scenarios")],
                exported_at=datetime.fromisoformat(document["exported_at"]) if document.get("exported_at") else None,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValidationFailure(f"Fichier de projet invalide : élément incomplet ou mal formé ({error!r}).") from error

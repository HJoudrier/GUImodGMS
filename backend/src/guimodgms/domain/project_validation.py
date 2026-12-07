"""Validation d'un projet complet (fichier à charger) : cohérence de toutes ses parties, sans rien écrire."""

from __future__ import annotations

import math

from guimodgms.domain.entities import IndexedValues, ProjectContent, RunStatus
from guimodgms.domain.errors import ValidationFailure
from guimodgms.domain.validation import (
    sort_sets_parents_first,
    validate_color,
    validate_curve_definition,
    validate_identifier,
    validate_indexed_values,
    validate_output_definition,
    validate_parameter_definition,
    validate_set_definition,
)


def _ensure_unique(names: list[str], kind: str) -> None:
    """Refuse les doublons : deux éléments du même type ne peuvent pas porter le même nom."""
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise ValidationFailure(f"Le fichier contient deux {kind} nommés « {name} ».")
        seen.add(name)


def validate_project_content(content: ProjectContent) -> None:
    """Vérifie qu'un projet est cohérent de bout en bout ; lève `ValidationFailure` avec un message lisible sinon.

    Les mêmes règles que lors d'une saisie manuelle s'appliquent (noms, parents, dimensions, valeurs, courbes).
    Les valeurs de l'historique des calculs sont seulement contrôlées sur leur forme : elles décrivent l'étude telle
    qu'elle était au moment du calcul et peuvent légitimement différer de la structure actuelle.
    """
    _ensure_unique([s.name for s in content.sets], "ensembles")
    _ensure_unique([c.name for c in content.components], "composants")
    _ensure_unique([p.name for p in content.parameters], "paramètres")
    _ensure_unique([o.name for o in content.outputs], "sorties")
    _ensure_unique([c.curve_id for c in content.curves], "courbes (identifiant)")
    _ensure_unique([r.record.run_id for r in content.runs], "calculs")
    _ensure_unique([sc.scenario_id for sc in content.scenarios], "scénarios (identifiant)")

    sets_by_name = {set_definition.name: set_definition for set_definition in content.sets}
    for set_definition in content.sets:
        validate_set_definition(set_definition, sets_by_name)
    sort_sets_parents_first(content.sets)  # détecte les cycles entre ensembles

    components_by_name = {component.name: component for component in content.components}
    for component in content.components:
        validate_identifier(component.name, "composant")
        validate_color(component.color)
        ancestor_name, visited = component.parent_component_name, {component.name}
        while ancestor_name is not None:
            if ancestor_name not in components_by_name:
                raise ValidationFailure(f"Composant parent « {ancestor_name} » introuvable (sous-composant « {component.name} »).")
            if ancestor_name in visited:
                raise ValidationFailure(f"Boucle dans la hiérarchie des composants autour de « {component.name} ».")
            visited.add(ancestor_name)
            ancestor_name = components_by_name[ancestor_name].parent_component_name

    for parameter in content.parameters:
        validate_parameter_definition(parameter, sets_by_name)
        _ensure_component_known(parameter.component_name, components_by_name, f"paramètre « {parameter.name} »")
    for output in content.outputs:
        validate_output_definition(output, sets_by_name)
        _ensure_component_known(output.component_name, components_by_name, f"sortie « {output.name} »")

    parameters_by_name = {parameter.name: parameter for parameter in content.parameters}
    outputs_by_name = {output.name: output for output in content.outputs}
    for curve in content.curves:
        validate_curve_definition(curve, sets_by_name, parameters_by_name, outputs_by_name)
        _ensure_component_known(curve.component_name, components_by_name, f"courbe « {curve.label} »")

    for parameter_name, values in content.parameter_values.items():
        parameter = parameters_by_name.get(parameter_name)
        if parameter is None:
            raise ValidationFailure(f"Des valeurs sont fournies pour le paramètre inconnu « {parameter_name} ».")
        validate_indexed_values(parameter.dimension_set_names, values, sets_by_name)

    for project_run in content.runs:
        if project_run.record.status == RunStatus.RUNNING:
            raise ValidationFailure(f"Le calcul « {project_run.record.run_id} » est en cours : il ne peut pas figurer dans un projet.")
        for output_name, values in project_run.output_values.items():
            _validate_run_values_shape(project_run.record.run_id, output_name, values)

    # Les valeurs d'un scénario décrivent l'étude telle qu'elle était : seule leur forme est contrôlée ici. Leur
    # compatibilité avec la structure est vérifiée au moment de les appliquer ou de les lancer.
    for scenario in content.scenarios:
        if not scenario.label.strip():
            raise ValidationFailure(f"Le scénario « {scenario.scenario_id} » n'a pas de nom.")
        for parameter_name, values in scenario.parameter_values.items():
            _validate_run_values_shape(f"scénario {scenario.label}", parameter_name, values)


def _ensure_component_known(component_name: str | None, components_by_name: dict, owner: str) -> None:
    """Vérifie qu'un rattachement à un composant désigne un composant présent dans le fichier."""
    if component_name is not None and component_name not in components_by_name:
        raise ValidationFailure(f"Le composant « {component_name} » (rattachement du {owner}) est absent du fichier.")


def _validate_run_values_shape(run_id: str, output_name: str, values: IndexedValues) -> None:
    """Contrôle minimal des valeurs d'un calcul passé : index homogènes et valeurs finies."""
    index_lengths = {len(index_tuple) for index_tuple in values}
    if len(index_lengths) > 1:
        raise ValidationFailure(f"Calcul « {run_id} », sortie « {output_name} » : index de tailles différentes.")
    if any(not math.isfinite(value) for value in values.values()):
        raise ValidationFailure(f"Calcul « {run_id} », sortie « {output_name} » : valeur non finie.")

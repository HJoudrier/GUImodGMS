"""Cas d'usage : définir la structure de l'étude (ensembles, composants, paramètres, sorties)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace

from guimodgms.application.ports.repositories import ParameterValueRepository, StructureRepository
from guimodgms.domain.entities import (
    ComponentDefinition,
    CurveDefinition,
    OutputDefinition,
    ParameterDefinition,
    SetDefinition,
)
from guimodgms.domain.errors import ConflictError, EntityNotFoundError, ValidationFailure
from guimodgms.domain.validation import (
    validate_color,
    validate_curve_definition,
    validate_identifier,
    validate_output_definition,
    validate_parameter_definition,
    validate_set_definition,
)


@dataclass(frozen=True)
class StudyOverview:
    """Vue d'ensemble de la structure de l'étude, utilisée pour construire tout l'écran d'accueil."""

    sets: list[SetDefinition]
    components: list[ComponentDefinition]
    parameters: list[ParameterDefinition]
    outputs: list[OutputDefinition]
    curves: list[CurveDefinition]


class StructureUseCases:
    """Création, modification et suppression des éléments structurants de l'étude."""

    def __init__(
        self, structure_repository: StructureRepository, value_repository: ParameterValueRepository
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository

    # ------------------------------------------------------------------ vue d'ensemble

    def get_study_overview(self) -> StudyOverview:
        """Renvoie tous les ensembles, composants, paramètres et sorties définis."""
        return StudyOverview(
            sets=self._structure_repository.list_sets(),
            components=self._structure_repository.list_components(),
            parameters=self._structure_repository.list_parameters(),
            outputs=self._structure_repository.list_outputs(),
            curves=self._structure_repository.list_curves(),
        )

    # ------------------------------------------------------------------ ensembles

    def create_set(self, set_definition: SetDefinition) -> SetDefinition:
        """Crée un ensemble. Son nom doit être libre parmi les symboles GAMS (ensembles, paramètres, sorties)."""
        self._ensure_symbol_name_is_free(set_definition.name)
        validate_set_definition(set_definition, self._sets_by_name())
        self._structure_repository.save_set(set_definition)
        return set_definition

    def update_set(self, set_definition: SetDefinition) -> SetDefinition:
        """Modifie un ensemble existant (libellé, éléments, parent, axe de temps).

        Les éléments retirés disparaissent des valeurs de paramètres qui les utilisaient.
        Un sous-ensemble qui n'est plus inclus dans son parent fait échouer la modification.
        """
        previous_set = self._get_set_or_raise(set_definition.name)
        if previous_set.is_multidimensional != set_definition.is_multidimensional:
            raise ValidationFailure(
                "Un ensemble ne peut pas passer de simple à multidimensionnel (ni l'inverse) : supprimez-le puis recréez-le."
            )
        all_sets_by_name = self._sets_by_name()
        all_sets_by_name[set_definition.name] = set_definition
        validate_set_definition(set_definition, all_sets_by_name)

        removed_elements = set(previous_set.elements) - set(set_definition.elements)
        if removed_elements:
            self._ensure_child_sets_remain_included(set_definition)
            self._prune_parameter_values_using_removed_elements(set_definition.name, removed_elements, all_sets_by_name)
            self._prune_multidimensional_sets_using_removed_elements(set_definition.name, removed_elements)
        self._structure_repository.save_set(set_definition)
        return set_definition

    def delete_set(self, set_name: str) -> None:
        """Supprime un ensemble s'il n'est ni parent d'un autre, ni dimension d'un paramètre ou d'une sortie."""
        self._get_set_or_raise(set_name)
        child_set_names = [s.name for s in self._structure_repository.list_sets() if s.parent_set_name == set_name]
        if child_set_names:
            raise ConflictError(f"Ensemble utilisé comme parent par : {', '.join(child_set_names)}.")
        relation_names = [s.name for s in self._structure_repository.list_sets() if set_name in s.dimension_set_names]
        if relation_names:
            raise ConflictError(f"Ensemble utilisé comme dimension par les ensembles multidimensionnels : {', '.join(relation_names)}.")
        parameter_names = [p.name for p in self._structure_repository.list_parameters() if set_name in p.dimension_set_names]
        output_names = [o.name for o in self._structure_repository.list_outputs() if set_name in o.dimension_set_names]
        if parameter_names or output_names:
            raise ConflictError(
                f"Ensemble utilisé par les paramètres/sorties : {', '.join(parameter_names + output_names)}."
            )
        self._ensure_not_used_by_curves(set_name, lambda curve: any(
            axis is not None and axis.source_kind == "set" and axis.source_name == set_name for axis in (curve.x_axis, curve.y_axis)))
        self._structure_repository.delete_set(set_name)

    # ------------------------------------------------------------------ composants

    def create_component(self, component: ComponentDefinition) -> ComponentDefinition:
        """Crée un composant (regroupement de paramètres et de sorties)."""
        validate_identifier(component.name, "composant")
        validate_color(component.color)
        if self._structure_repository.get_component(component.name) is not None:
            raise ConflictError(f"Le composant « {component.name} » existe déjà.")
        self._ensure_parent_component_is_valid(component)
        self._structure_repository.save_component(component)
        return component

    def update_component(self, component: ComponentDefinition) -> ComponentDefinition:
        """Modifie le libellé, la description, la couleur ou le composant parent d'un composant."""
        validate_color(component.color)
        self._get_component_or_raise(component.name)
        self._ensure_parent_component_is_valid(component)
        self._structure_repository.save_component(component)
        return component

    def delete_component(self, component_name: str) -> None:
        """Supprime un composant ; ses paramètres et sorties deviennent « non rattachés » et ses sous-composants
        remontent d'un niveau (ils prennent pour parent le parent du composant supprimé)."""
        deleted_component = self._get_component_or_raise(component_name)
        for child_component in self._structure_repository.list_components():
            if child_component.parent_component_name == component_name:
                self._structure_repository.save_component(
                    replace(child_component, parent_component_name=deleted_component.parent_component_name)
                )
        for parameter in self._structure_repository.list_parameters():
            if parameter.component_name == component_name:
                self._structure_repository.save_parameter(replace(parameter, component_name=None))
        for output in self._structure_repository.list_outputs():
            if output.component_name == component_name:
                self._structure_repository.save_output(replace(output, component_name=None))
        for curve in self._structure_repository.list_curves():
            if curve.component_name == component_name:
                self._structure_repository.save_curve(replace(curve, component_name=None))
        self._structure_repository.delete_component(component_name)

    # ------------------------------------------------------------------ paramètres

    def create_parameter(self, parameter: ParameterDefinition) -> ParameterDefinition:
        """Crée la définition d'un paramètre (les valeurs se saisissent ensuite)."""
        self._ensure_symbol_name_is_free(parameter.name)
        validate_parameter_definition(parameter, self._sets_by_name())
        self._ensure_component_exists_if_given(parameter.component_name)
        self._structure_repository.save_parameter(parameter)
        return parameter

    def update_parameter(self, parameter: ParameterDefinition) -> ParameterDefinition:
        """Modifie libellé, unité, composant, valeur par défaut. Les dimensions ne peuvent pas changer."""
        previous_parameter = self._structure_repository.get_parameter(parameter.name)
        if previous_parameter is None:
            raise EntityNotFoundError(f"Paramètre « {parameter.name} » introuvable.")
        if previous_parameter.dimension_set_names != parameter.dimension_set_names:
            raise ValidationFailure(
                "Les dimensions d'un paramètre ne sont pas modifiables : supprimez-le puis recréez-le."
            )
        validate_parameter_definition(parameter, self._sets_by_name())
        self._ensure_component_exists_if_given(parameter.component_name)
        self._structure_repository.save_parameter(parameter)
        return parameter

    def delete_parameter(self, parameter_name: str) -> None:
        """Supprime un paramètre et toutes ses valeurs."""
        if self._structure_repository.get_parameter(parameter_name) is None:
            raise EntityNotFoundError(f"Paramètre « {parameter_name} » introuvable.")
        self._ensure_not_used_by_curves(parameter_name, lambda curve: self._curve_uses_quantity(curve, "parameter", parameter_name))
        self._value_repository.delete_parameter_values(parameter_name)
        self._structure_repository.delete_parameter(parameter_name)

    # ------------------------------------------------------------------ sorties

    def create_output(self, output: OutputDefinition) -> OutputDefinition:
        """Déclare une sortie à récupérer après calcul."""
        self._ensure_symbol_name_is_free(output.name)
        validate_output_definition(output, self._sets_by_name())
        self._ensure_component_exists_if_given(output.component_name)
        self._structure_repository.save_output(output)
        return output

    def update_output(self, output: OutputDefinition) -> OutputDefinition:
        """Modifie libellé, unité ou composant d'une sortie. Les dimensions ne peuvent pas changer."""
        previous_output = self._structure_repository.get_output(output.name)
        if previous_output is None:
            raise EntityNotFoundError(f"Sortie « {output.name} » introuvable.")
        if previous_output.dimension_set_names != output.dimension_set_names:
            raise ValidationFailure("Les dimensions d'une sortie ne sont pas modifiables : supprimez-la puis recréez-la.")
        self._ensure_component_exists_if_given(output.component_name)
        self._structure_repository.save_output(output)
        return output

    def delete_output(self, output_name: str) -> None:
        """Supprime la déclaration d'une sortie (les anciens calculs conservent leurs valeurs)."""
        if self._structure_repository.get_output(output_name) is None:
            raise EntityNotFoundError(f"Sortie « {output_name} » introuvable.")
        self._ensure_not_used_by_curves(output_name, lambda curve: self._curve_uses_quantity(curve, "output", output_name))
        self._structure_repository.delete_output(output_name)

    # ------------------------------------------------------------------ courbes personnalisées

    def create_curve(self, curve: CurveDefinition) -> CurveDefinition:
        """Crée une courbe personnalisée ; un identifiant est généré si `curve_id` est vide."""
        curve = replace(curve, curve_id=curve.curve_id or uuid.uuid4().hex[:12], label=curve.label.strip())
        if self._structure_repository.get_curve(curve.curve_id) is not None:
            raise ConflictError(f"La courbe « {curve.curve_id} » existe déjà.")
        self._validate_curve(curve)
        self._structure_repository.save_curve(curve)
        return curve

    def update_curve(self, curve: CurveDefinition) -> CurveDefinition:
        """Remplace entièrement la définition d'une courbe existante."""
        if self._structure_repository.get_curve(curve.curve_id) is None:
            raise EntityNotFoundError(f"Courbe « {curve.curve_id} » introuvable.")
        curve = replace(curve, label=curve.label.strip())
        self._validate_curve(curve)
        self._structure_repository.save_curve(curve)
        return curve

    def delete_curve(self, curve_id: str) -> None:
        """Supprime une courbe (aucune donnée n'est touchée)."""
        if self._structure_repository.get_curve(curve_id) is None:
            raise EntityNotFoundError(f"Courbe « {curve_id} » introuvable.")
        self._structure_repository.delete_curve(curve_id)

    def _validate_curve(self, curve: CurveDefinition) -> None:
        """Valide la courbe par rapport à l'étude actuelle (ensembles, grandeurs, composant)."""
        validate_curve_definition(
            curve, self._sets_by_name(),
            {p.name: p for p in self._structure_repository.list_parameters()},
            {o.name: o for o in self._structure_repository.list_outputs()},
        )
        self._ensure_component_exists_if_given(curve.component_name)

    @staticmethod
    def _curve_uses_quantity(curve: CurveDefinition, kind: str, name: str) -> bool:
        """Vrai si la courbe trace ce paramètre ou cette sortie (en série ou comme axe)."""
        axes = [axis for axis in (curve.x_axis, curve.y_axis) if axis is not None]
        return any(s.quantity_kind == kind and s.quantity_name == name for s in curve.series) or any(
            axis.source_kind == kind and axis.source_name == name for axis in axes)

    def _ensure_not_used_by_curves(self, symbol_name: str, is_used_by) -> None:
        """Refuse la suppression d'un ensemble, paramètre ou sortie encore tracé par une courbe."""
        curve_labels = [curve.label for curve in self._structure_repository.list_curves() if is_used_by(curve)]
        if curve_labels:
            raise ConflictError(f"« {symbol_name} » est utilisé par les courbes : {', '.join(curve_labels)}. Modifiez-les ou supprimez-les d'abord.")

    # ------------------------------------------------------------------ utilitaires internes

    def _sets_by_name(self) -> dict[str, SetDefinition]:
        """Dictionnaire des ensembles existants indexé par nom."""
        return {s.name: s for s in self._structure_repository.list_sets()}

    def _get_set_or_raise(self, set_name: str) -> SetDefinition:
        """Renvoie l'ensemble demandé ou lève `EntityNotFoundError`."""
        found_set = self._structure_repository.get_set(set_name)
        if found_set is None:
            raise EntityNotFoundError(f"Ensemble « {set_name} » introuvable.")
        return found_set

    def _get_component_or_raise(self, component_name: str) -> ComponentDefinition:
        """Renvoie le composant demandé ou lève `EntityNotFoundError`."""
        found_component = self._structure_repository.get_component(component_name)
        if found_component is None:
            raise EntityNotFoundError(f"Composant « {component_name} » introuvable.")
        return found_component

    def _ensure_parent_component_is_valid(self, component: ComponentDefinition) -> None:
        """Le parent d'un sous-composant doit exister, et la hiérarchie ne doit pas former de boucle."""
        parent_name = component.parent_component_name
        if parent_name is None:
            return
        if parent_name == component.name:
            raise ValidationFailure("Un composant ne peut pas être son propre parent.")
        components_by_name = {c.name: c for c in self._structure_repository.list_components()}
        if parent_name not in components_by_name:
            raise ValidationFailure(f"Composant parent « {parent_name} » introuvable.")
        ancestor_name: str | None = parent_name
        while ancestor_name is not None:
            if ancestor_name == component.name:
                raise ValidationFailure(
                    f"« {parent_name} » est un sous-composant de « {component.name} » : cela ferait une boucle."
                )
            ancestor_name = components_by_name[ancestor_name].parent_component_name

    def _ensure_component_exists_if_given(self, component_name: str | None) -> None:
        """Vérifie qu'un rattachement éventuel à un composant pointe vers un composant existant."""
        if component_name is not None:
            self._get_component_or_raise(component_name)

    def _ensure_symbol_name_is_free(self, symbol_name: str) -> None:
        """Les ensembles, paramètres et sorties partagent le même espace de noms dans GAMS : pas de doublon."""
        validate_identifier(symbol_name, "symbole")
        used_names = (
            {s.name for s in self._structure_repository.list_sets()}
            | {p.name for p in self._structure_repository.list_parameters()}
            | {o.name for o in self._structure_repository.list_outputs()}
        )
        if symbol_name in used_names:
            raise ConflictError(f"Le nom « {symbol_name} » est déjà utilisé par un ensemble, un paramètre ou une sortie.")

    def _ensure_child_sets_remain_included(self, updated_set: SetDefinition) -> None:
        """Après retrait d'éléments, vérifie que les sous-ensembles restent inclus dans leur parent."""
        for child_set in self._structure_repository.list_sets():
            if child_set.parent_set_name == updated_set.name:
                elements_now_missing = [e for e in child_set.elements if e not in set(updated_set.elements)]
                if elements_now_missing:
                    raise ConflictError(
                        f"Le sous-ensemble « {child_set.name} » contient encore {elements_now_missing[:5]} : "
                        "retirez-les d'abord du sous-ensemble."
                    )

    def _prune_multidimensional_sets_using_removed_elements(self, set_name: str, removed_elements: set[str]) -> None:
        """Retire des ensembles multidimensionnels les n-uplets qui citent un élément supprimé de `set_name`."""
        for relation in self._structure_repository.list_sets():
            positions = [i for i, name in enumerate(relation.dimension_set_names) if name == set_name]
            if not positions:
                continue
            kept_tuples = tuple(m for m in relation.tuples if not any(m[position] in removed_elements for position in positions))
            if len(kept_tuples) != len(relation.tuples):
                self._structure_repository.save_set(replace(relation, tuples=kept_tuples))

    def _prune_parameter_values_using_removed_elements(
        self, set_name: str, removed_elements: set[str], all_sets_by_name: dict[str, SetDefinition]
    ) -> None:
        """Supprime des valeurs de paramètres toutes les entrées qui référencent un élément retiré de `set_name`."""
        for parameter in self._structure_repository.list_parameters():
            positions_using_set = [i for i, name in enumerate(parameter.dimension_set_names) if name == set_name]
            if not positions_using_set:
                continue
            current_values = self._value_repository.get_parameter_values(parameter.name)
            kept_values = {
                index_tuple: value
                for index_tuple, value in current_values.items()
                if not any(index_tuple[position] in removed_elements for position in positions_using_set)
            }
            if len(kept_values) != len(current_values):
                self._value_repository.replace_parameter_values(parameter.name, kept_values)

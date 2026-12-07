"""Import d'un « fragment d'étude » (ensembles, composants, paramètres, sorties, valeurs) dans l'étude courante.

Ce module est partagé par l'import de composant XML et l'import de fichier GDX : la source diffère,
mais la comparaison avec l'existant, les politiques de conflit et la validation avant écriture sont les mêmes.

Principe : on PLANIFIE d'abord (aucune écriture : comparaison, validation sur l'état final simulé),
puis on APPLIQUE. Un fragment invalide ne laisse donc pas d'import à moitié fait.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum

from guimodgms.application.use_cases.parameter_value_use_cases import ParameterValueUseCases
from guimodgms.application.use_cases.structure_use_cases import StructureUseCases
from guimodgms.application.ports.repositories import ParameterValueRepository, StructureRepository
from guimodgms.domain.entities import (
    ComponentDefinition,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    SetDefinition,
)
from guimodgms.domain.errors import DomainError, ValidationFailure
from guimodgms.domain.validation import (
    sort_sets_parents_first,
    validate_color,
    validate_identifier,
    validate_indexed_values,
    validate_output_definition,
    validate_parameter_definition,
    validate_set_definition,
)


class ImportPolicy(str, Enum):
    """Que faire quand un élément du fichier existe déjà dans l'étude avec un contenu différent."""

    KEEP_EXISTING = "keep_existing"  # on garde la version de l'étude, celle du fichier est ignorée
    OVERWRITE = "overwrite"  # la version du fichier remplace celle de l'étude


class ItemStatus(str, Enum):
    """Situation d'un élément du fichier par rapport à l'étude."""

    NEW = "new"
    IDENTICAL = "identical"
    DIFFERENT = "different"
    CONFLICT = "conflict"  # le nom est déjà pris par un autre type de symbole : jamais importable


@dataclass(frozen=True)
class ImportPreviewItem:
    """Une ligne de l'aperçu : un ensemble, composant, paramètre ou sortie du fichier."""

    kind: str  # "set" | "component" | "parameter" | "output"
    name: str
    label: str
    status: ItemStatus
    detail: str = ""


@dataclass(frozen=True)
class ImportPreview:
    """Résultat de l'analyse d'un fichier, avant toute écriture."""

    items: list[ImportPreviewItem]
    blocking_errors: list[str] = field(default_factory=list)  # empêchent tout import
    overwrite_blockers: list[str] = field(default_factory=list)  # empêchent seulement la politique « remplacer »

    @property
    def has_differences(self) -> bool:
        """Vrai si au moins un élément existe déjà avec un contenu différent (il faut alors choisir une politique)."""
        return any(item.status == ItemStatus.DIFFERENT for item in self.items)


@dataclass(frozen=True)
class ItemReference:
    """Référence à un élément traité par l'import."""

    kind: str
    name: str


@dataclass(frozen=True)
class ImportResult:
    """Bilan d'un import appliqué."""

    created: list[ItemReference]
    updated: list[ItemReference]
    unchanged: list[ItemReference]


@dataclass
class StudyFragment:
    """Ce que l'on veut ajouter à l'étude. Les valeurs ne sont présentes que pour les symboles où elles sont fournies."""

    sets: list[SetDefinition] = field(default_factory=list)
    components: list[ComponentDefinition] = field(default_factory=list)
    parameters: list[ParameterDefinition] = field(default_factory=list)
    outputs: list[OutputDefinition] = field(default_factory=list)
    parameter_values: dict[str, IndexedValues] = field(default_factory=dict)
    output_values: dict[str, IndexedValues] = field(default_factory=dict)


@dataclass
class ImportPlan:
    """Plan interne : ce qu'il faut écrire, et ce qui empêche de le faire."""

    items: list[ImportPreviewItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    set_actions: list[tuple[str, SetDefinition]] = field(default_factory=list)  # ("create" | "update", définition)
    component_actions: list[tuple[str, ComponentDefinition]] = field(default_factory=list)  # parents d'abord
    parameter_actions: list[tuple[str, ParameterDefinition]] = field(default_factory=list)
    output_actions: list[tuple[str, OutputDefinition]] = field(default_factory=list)
    values_to_write: dict[str, IndexedValues] = field(default_factory=dict)
    output_values_to_write: dict[str, IndexedValues] = field(default_factory=dict)
    unchanged: list[ItemReference] = field(default_factory=list)

    def result(self) -> ImportResult:
        """Bilan correspondant à ce plan une fois appliqué."""
        def references(action_name: str) -> list[ItemReference]:
            """Éléments traités avec l'action donnée, dans l'ordre du plan."""
            return (
                [ItemReference("set", s.name) for a, s in self.set_actions if a == action_name]
                + [ItemReference("component", c.name) for a, c in self.component_actions if a == action_name]
                + [ItemReference("parameter", p.name) for a, p in self.parameter_actions if a == action_name]
                + [ItemReference("output", o.name) for a, o in self.output_actions if a == action_name]
            )

        return ImportResult(references("create"), references("update"), self.unchanged)


class StudyFragmentImporter:
    """Planifie puis applique l'import d'un `StudyFragment`."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        structure_use_cases: StructureUseCases,
        parameter_value_use_cases: ParameterValueUseCases,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._structure_use_cases = structure_use_cases
        self._parameter_value_use_cases = parameter_value_use_cases

    # ------------------------------------------------------------------ aperçu et application

    def preview(self, fragment: StudyFragment) -> ImportPreview:
        """Analyse le fragment sans rien écrire. Les obstacles propres à « remplacer » sont séparés des autres."""
        keep_plan = self.build_plan(fragment, ImportPolicy.KEEP_EXISTING)
        overwrite_plan = self.build_plan(fragment, ImportPolicy.OVERWRITE)
        overwrite_only_errors = [e for e in overwrite_plan.errors if e not in keep_plan.errors]
        return ImportPreview(keep_plan.items, keep_plan.errors, overwrite_only_errors)

    def apply(self, plan: ImportPlan) -> ImportResult:
        """Écrit le plan (refusé en bloc s'il contient des erreurs) : ensembles, composants, paramètres, sorties, valeurs."""
        if plan.errors:
            raise ValidationFailure("Import impossible : " + " ".join(plan.errors))
        self._apply_set_actions(plan.set_actions)
        for action, component in plan.component_actions:
            if action == "create":
                self._structure_use_cases.create_component(component)
            else:
                self._structure_use_cases.update_component(component)
        for action, parameter in plan.parameter_actions:
            if action == "create":
                self._structure_use_cases.create_parameter(parameter)
            else:
                self._structure_use_cases.update_parameter(parameter)
        for action, output in plan.output_actions:
            if action == "create":
                self._structure_use_cases.create_output(output)
            else:
                self._structure_use_cases.update_output(output)
        for parameter_name, values in plan.values_to_write.items():
            self._parameter_value_use_cases.replace_parameter_values(parameter_name, values)
        return plan.result()

    def _apply_set_actions(self, set_actions: list[tuple[str, SetDefinition]]) -> None:
        """Écrit les ensembles. L'ordre parents-d'abord peut être contredit par un rétrécissement de parent
        (il faut alors réduire l'enfant avant) : on réessaie donc les actions refusées tant qu'on progresse."""
        pending = list(set_actions)
        while pending:
            still_pending: list[tuple[str, SetDefinition]] = []
            last_error: DomainError | None = None
            for action, set_definition in pending:
                try:
                    if action == "create":
                        self._structure_use_cases.create_set(set_definition)
                    else:
                        self._structure_use_cases.update_set(set_definition)
                except DomainError as error:
                    still_pending.append((action, set_definition))
                    last_error = error
            if len(still_pending) == len(pending) and last_error is not None:
                raise last_error
            pending = still_pending

    # ------------------------------------------------------------------ planification

    def build_plan(self, fragment: StudyFragment, policy: ImportPolicy) -> ImportPlan:
        """Compare le fragment à l'étude et valide le résultat final sur une copie « effective » de la structure."""
        plan = ImportPlan()
        overwrite = policy == ImportPolicy.OVERWRITE
        existing_sets = {s.name: s for s in self._structure_repository.list_sets()}
        existing_parameters = {p.name: p for p in self._structure_repository.list_parameters()}
        existing_outputs = {o.name: o for o in self._structure_repository.list_outputs()}
        existing_components = {c.name: c for c in self._structure_repository.list_components()}
        kind_of_name = {**{n: "set" for n in existing_sets}, **{n: "parameter" for n in existing_parameters},
                        **{n: "output" for n in existing_outputs}}
        kind_labels = {"set": "un ensemble", "parameter": "un paramètre", "output": "une sortie"}

        # Doublons dans le fragment : on ne sait pas lequel retenir.
        symbol_names = [s.name for s in fragment.sets] + [p.name for p in fragment.parameters] + [o.name for o in fragment.outputs]
        for duplicate in sorted({n for n in symbol_names if symbol_names.count(n) > 1}):
            plan.errors.append(f"Le nom « {duplicate} » apparaît plusieurs fois dans le fichier.")

        effective_components = self._plan_components(fragment, existing_components, overwrite, plan)
        effective_sets = self._plan_sets(fragment, existing_sets, kind_of_name, kind_labels, overwrite, plan)

        for parameter in fragment.parameters:
            self._plan_parameter(parameter, fragment, existing_parameters, kind_of_name, kind_labels,
                                 effective_sets, effective_components, overwrite, plan)
        for output in fragment.outputs:
            self._plan_output(output, fragment, existing_outputs, kind_of_name, kind_labels,
                              effective_sets, effective_components, overwrite, plan)
        return plan

    def _plan_components(
        self, fragment: StudyFragment, existing_components: dict[str, ComponentDefinition], overwrite: bool, plan: ImportPlan
    ) -> dict[str, ComponentDefinition]:
        """Planifie les composants (parents d'abord) et renvoie les composants tels qu'ils seront après l'import."""
        effective_components = dict(existing_components)
        for component in self._sort_components_parents_first(fragment.components, plan):
            try:
                validate_identifier(component.name, "composant")
                validate_color(component.color)
            except ValidationFailure as error:
                plan.errors.append(str(error))
            existing = existing_components.get(component.name)
            if existing is None:
                plan.component_actions.append(("create", component))
                effective_components[component.name] = component
                plan.items.append(ImportPreviewItem("component", component.name, component.label, ItemStatus.NEW))
            elif existing == component:
                plan.items.append(ImportPreviewItem("component", component.name, component.label, ItemStatus.IDENTICAL))
                plan.unchanged.append(ItemReference("component", component.name))
            else:
                plan.items.append(ImportPreviewItem("component", component.name, component.label, ItemStatus.DIFFERENT,
                                                    "libellé, description, couleur ou parent différents"))
                if overwrite:
                    plan.component_actions.append(("update", component))
                    effective_components[component.name] = component
                else:
                    plan.unchanged.append(ItemReference("component", component.name))
        # Hiérarchie finale : chaque parent existe et il n'y a pas de boucle.
        for component in effective_components.values():
            ancestor_name, seen = component.parent_component_name, {component.name}
            while ancestor_name is not None:
                if ancestor_name not in effective_components:
                    plan.errors.append(f"Composant parent « {ancestor_name} » introuvable pour « {component.name} ».")
                    break
                if ancestor_name in seen:
                    plan.errors.append(f"Boucle dans la hiérarchie des composants autour de « {component.name} ».")
                    break
                seen.add(ancestor_name)
                ancestor_name = effective_components[ancestor_name].parent_component_name
        return effective_components

    @staticmethod
    def _sort_components_parents_first(components: list[ComponentDefinition], plan: ImportPlan) -> list[ComponentDefinition]:
        """Les parents présents dans le fragment sont écrits avant leurs enfants (un parent hors fragment doit exister déjà)."""
        names_in_fragment = {c.name for c in components}
        remaining, ordered, placed = list(components), [], set()
        while remaining:
            ready = [c for c in remaining if c.parent_component_name not in names_in_fragment or c.parent_component_name in placed]
            if not ready:  # boucle : signalée par la vérification de hiérarchie finale
                return ordered + remaining
            for component in ready:
                ordered.append(component)
                placed.add(component.name)
                remaining.remove(component)
        return ordered

    def _plan_sets(
        self, fragment: StudyFragment, existing_sets: dict[str, SetDefinition], kind_of_name: dict[str, str],
        kind_labels: dict[str, str], overwrite: bool, plan: ImportPlan,
    ) -> dict[str, SetDefinition]:
        """Planifie les ensembles (parents d'abord) et valide chacun sur l'état final."""
        effective_sets = dict(existing_sets)
        for set_definition in self._sort_sets_parents_first_safe(fragment.sets, plan):
            name = set_definition.name
            other_kind = kind_of_name.get(name)
            if other_kind is not None and other_kind != "set":
                self._add_conflict(plan, "set", set_definition.label, name, other_kind, kind_labels)
            elif name not in existing_sets:
                plan.set_actions.append(("create", set_definition))
                effective_sets[name] = set_definition
                member_text = (f"{len(set_definition.tuples)} n-uplet(s) sur {' × '.join(set_definition.dimension_set_names)}"
                               if set_definition.is_multidimensional else f"{len(set_definition.elements)} élément(s)")
                plan.items.append(ImportPreviewItem("set", name, set_definition.label, ItemStatus.NEW, member_text))
            elif existing_sets[name] == set_definition:
                plan.items.append(ImportPreviewItem("set", name, set_definition.label, ItemStatus.IDENTICAL))
                plan.unchanged.append(ItemReference("set", name))
            else:
                plan.items.append(ImportPreviewItem("set", name, set_definition.label, ItemStatus.DIFFERENT,
                                                    self._describe_set_difference(existing_sets[name], set_definition)))
                if not overwrite:
                    plan.unchanged.append(ItemReference("set", name))
                elif existing_sets[name].is_multidimensional != set_definition.is_multidimensional:
                    plan.errors.append(
                        f"L'ensemble « {name} » existe avec une autre nature (simple / multidimensionnel) : "
                        "supprimez-le dans l'étude pour pouvoir le remplacer."
                    )
                else:
                    plan.set_actions.append(("update", set_definition))
                    effective_sets[name] = set_definition
        # Retirer des éléments d'un ensemble supprime, à l'application, les n-uplets des ensembles multidimensionnels
        # de l'étude qui les citent : on simule ce nettoyage avant de valider l'état final.
        fragment_set_names = {s.name for s in fragment.sets}
        for name, definition in list(effective_sets.items()):
            if definition.is_multidimensional and name not in fragment_set_names:
                kept_tuples = tuple(
                    member for member in definition.tuples
                    if all(element in effective_sets[dimension].elements for element, dimension in zip(member, definition.dimension_set_names) if dimension in effective_sets)
                )
                if kept_tuples != definition.tuples:
                    effective_sets[name] = replace(definition, tuples=kept_tuples)
        for set_definition in effective_sets.values():
            try:
                validate_set_definition(set_definition, effective_sets)
            except ValidationFailure as error:
                plan.errors.append(f"Ensemble « {set_definition.name} » : {error}")
        return effective_sets

    def _plan_parameter(
        self, parameter: ParameterDefinition, fragment: StudyFragment, existing_parameters: dict[str, ParameterDefinition],
        kind_of_name: dict[str, str], kind_labels: dict[str, str], effective_sets: dict[str, SetDefinition],
        effective_components: dict[str, ComponentDefinition], overwrite: bool, plan: ImportPlan,
    ) -> None:
        """Planifie un paramètre : création, mise à jour, inchangé ou conflit, avec validation de ses valeurs."""
        name = parameter.name
        file_values = fragment.parameter_values.get(name)
        other_kind = kind_of_name.get(name)
        if other_kind is not None and other_kind != "parameter":
            self._add_conflict(plan, "parameter", parameter.label, name, other_kind, kind_labels)
            return
        existing = existing_parameters.get(name)
        if existing is None:
            self._check(plan, lambda: validate_parameter_definition(parameter, effective_sets))
            self._check_component_target(parameter.component_name, name, effective_components, plan)
            plan.parameter_actions.append(("create", parameter))
            self._plan_values(plan, parameter, file_values, effective_sets, plan.values_to_write)
            detail = f"{len(file_values)} valeur(s)" if file_values is not None else ""
            plan.items.append(ImportPreviewItem("parameter", name, parameter.label, ItemStatus.NEW, detail))
            return
        existing_values = self._value_repository.get_parameter_values(name)
        values_differ = file_values is not None and file_values != existing_values
        if existing == parameter and not values_differ:
            plan.items.append(ImportPreviewItem("parameter", name, parameter.label, ItemStatus.IDENTICAL))
            plan.unchanged.append(ItemReference("parameter", name))
            return
        detail = self._describe_definition_difference(existing, parameter, values_differ)
        plan.items.append(ImportPreviewItem("parameter", name, parameter.label, ItemStatus.DIFFERENT, detail))
        if not overwrite:
            plan.unchanged.append(ItemReference("parameter", name))
        elif existing.dimension_set_names != parameter.dimension_set_names:
            plan.errors.append(
                f"Le paramètre « {name} » existe avec d'autres dimensions : supprimez-le dans l'étude pour pouvoir le remplacer."
            )
        else:
            self._check(plan, lambda: validate_parameter_definition(parameter, effective_sets))
            self._check_component_target(parameter.component_name, name, effective_components, plan)
            plan.parameter_actions.append(("update", parameter))
            self._plan_values(plan, parameter, file_values, effective_sets, plan.values_to_write)

    def _plan_output(
        self, output: OutputDefinition, fragment: StudyFragment, existing_outputs: dict[str, OutputDefinition],
        kind_of_name: dict[str, str], kind_labels: dict[str, str], effective_sets: dict[str, SetDefinition],
        effective_components: dict[str, ComponentDefinition], overwrite: bool, plan: ImportPlan,
    ) -> None:
        """Planifie une sortie ; ses valeurs (issues d'un fichier GDX) iront dans un calcul « importé »."""
        name = output.name
        file_values = fragment.output_values.get(name)
        other_kind = kind_of_name.get(name)
        if other_kind is not None and other_kind != "output":
            self._add_conflict(plan, "output", output.label, name, other_kind, kind_labels)
            return
        existing = existing_outputs.get(name)
        if existing is None:
            self._check(plan, lambda: validate_output_definition(output, effective_sets))
            self._check_component_target(output.component_name, name, effective_components, plan)
            plan.output_actions.append(("create", output))
            self._plan_values(plan, output, file_values, effective_sets, plan.output_values_to_write)
            detail = f"{len(file_values)} valeur(s)" if file_values is not None else ""
            plan.items.append(ImportPreviewItem("output", name, output.label, ItemStatus.NEW, detail))
        elif existing == output:
            plan.items.append(ImportPreviewItem("output", name, output.label, ItemStatus.IDENTICAL))
            plan.unchanged.append(ItemReference("output", name))
            self._plan_values(plan, output, file_values, effective_sets, plan.output_values_to_write)
        else:
            plan.items.append(ImportPreviewItem("output", name, output.label, ItemStatus.DIFFERENT,
                                                self._describe_definition_difference(existing, output, False)))
            if not overwrite:
                plan.unchanged.append(ItemReference("output", name))
            elif existing.dimension_set_names != output.dimension_set_names:
                plan.errors.append(
                    f"La sortie « {name} » existe avec d'autres dimensions : supprimez-la dans l'étude pour pouvoir la remplacer."
                )
            else:
                self._check(plan, lambda: validate_output_definition(output, effective_sets))
                self._check_component_target(output.component_name, name, effective_components, plan)
                plan.output_actions.append(("update", output))
                self._plan_values(plan, output, file_values, effective_sets, plan.output_values_to_write)

    # ------------------------------------------------------------------ utilitaires

    @staticmethod
    def _check_component_target(
        component_name: str | None, symbol_name: str, effective_components: dict[str, ComponentDefinition], plan: ImportPlan
    ) -> None:
        """Le composant visé par un paramètre ou une sortie doit exister (ou être créé par ce même import)."""
        if component_name is not None and component_name not in effective_components:
            plan.errors.append(f"Composant « {component_name} » introuvable (visé par « {symbol_name} »).")

    @staticmethod
    def _check(plan: ImportPlan, validation: Callable[[], None]) -> None:
        """Exécute une validation du domaine et note son message d'erreur dans le plan au lieu de lever."""
        try:
            validation()
        except ValidationFailure as error:
            plan.errors.append(str(error))

    @staticmethod
    def _add_conflict(plan: ImportPlan, kind: str, label: str, name: str, other_kind: str, kind_labels: dict[str, str]) -> None:
        """Note un nom déjà pris par un symbole d'un autre type."""
        plan.items.append(ImportPreviewItem(kind, name, label, ItemStatus.CONFLICT, f"nom déjà utilisé par {kind_labels[other_kind]}"))
        plan.errors.append(f"Le nom « {name} » est déjà utilisé dans l'étude par {kind_labels[other_kind]}.")

    @staticmethod
    def _plan_values(
        plan: ImportPlan, definition: ParameterDefinition | OutputDefinition, file_values: IndexedValues | None,
        effective_sets: dict[str, SetDefinition], destination: dict[str, IndexedValues],
    ) -> None:
        """Prévoit l'écriture des valeurs fournies pour un symbole, après les avoir validées sur l'état final."""
        if file_values is None:
            return
        try:
            validate_indexed_values(definition.dimension_set_names, file_values, effective_sets)
        except (ValidationFailure, KeyError) as error:
            plan.errors.append(f"Valeurs de « {definition.name} » : {error}")
            return
        destination[definition.name] = file_values

    @staticmethod
    def _sort_sets_parents_first_safe(sets: list[SetDefinition], plan: ImportPlan) -> list[SetDefinition]:
        """Tri « dépendances d'abord » (parent d'un sous-ensemble, dimensions d'un ensemble multidimensionnel).
        Une dépendance absente du fragment est supposée exister dans l'étude (vérifié plus loin).
        Un cycle est signalé dans le plan plutôt que levé."""
        names_in_fragment = {s.name for s in sets}

        def dependencies(set_definition: SetDefinition) -> list[str]:
            """Ensembles du fragment qui doivent être écrits avant celui-ci."""
            wanted = list(set_definition.dimension_set_names)
            if set_definition.parent_set_name is not None:
                wanted.append(set_definition.parent_set_name)
            return [name for name in wanted if name in names_in_fragment]

        remaining, ordered, placed = list(sets), [], set()
        while remaining:
            ready = [s for s in remaining if all(name in placed for name in dependencies(s))]
            if not ready:
                plan.errors.append("Cycle détecté dans la hiérarchie des ensembles.")
                return ordered + remaining
            for set_definition in ready:
                ordered.append(set_definition)
                placed.add(set_definition.name)
                remaining.remove(set_definition)
        return ordered

    @staticmethod
    def _describe_set_difference(existing: SetDefinition, incoming: SetDefinition) -> str:
        """Résumé lisible de ce qui change entre deux versions d'un ensemble."""
        parts = []
        if existing.dimension_set_names != incoming.dimension_set_names:
            parts.append("dimensions")
        if existing.tuples != incoming.tuples:
            added = len(set(incoming.tuples) - set(existing.tuples))
            removed = len(set(existing.tuples) - set(incoming.tuples))
            parts.append(f"n-uplets : +{added} / −{removed}" if (added or removed) else "ordre des n-uplets")
        if existing.elements != incoming.elements:
            added = len(set(incoming.elements) - set(existing.elements))
            removed = len(set(existing.elements) - set(incoming.elements))
            parts.append(f"éléments : +{added} / −{removed}" if (added or removed) else "ordre des éléments")
        if existing.parent_set_name != incoming.parent_set_name:
            parts.append("parent")
        if existing.is_time_axis != incoming.is_time_axis:
            parts.append("axe de temps")
        if existing.label != incoming.label or existing.description != incoming.description:
            parts.append("libellé/description")
        return ", ".join(parts)

    @staticmethod
    def _describe_definition_difference(existing, incoming, values_differ: bool) -> str:
        """Résumé lisible de ce qui change entre deux définitions de paramètre ou de sortie."""
        parts = []
        if existing.dimension_set_names != incoming.dimension_set_names:
            parts.append("dimensions")
        if existing.component_name != incoming.component_name:
            parts.append("composant")
        neutral = dict(dimension_set_names=(), component_name=None)
        if replace(existing, **neutral) != replace(incoming, **neutral):
            parts.append("libellé, unité, description ou valeur par défaut")
        if values_differ:
            parts.append("valeurs")
        return ", ".join(parts)

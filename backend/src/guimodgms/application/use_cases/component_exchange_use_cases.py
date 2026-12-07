"""Cas d'usage : enregistrer un composant dans un fichier d'échange (XML) et charger un tel fichier.

Principes :
- l'export emporte le composant, ses paramètres, ses sorties et les ensembles dont ils dépendent (parents compris) ;
  les valeurs saisies sont facultatives ;
- l'import se fait en deux temps : un *aperçu* (rien n'est écrit) puis l'application avec une politique de conflit ;
- tout est planifié et validé AVANT la première écriture : un fichier refusé ne laisse pas d'import à moitié fait.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum

from guimodgms.application.ports.component_package_serializer import ComponentPackageSerializer
from guimodgms.application.ports.repositories import ParameterValueRepository, StructureRepository
from guimodgms.application.use_cases.parameter_value_use_cases import ParameterValueUseCases
from guimodgms.application.use_cases.structure_use_cases import StructureUseCases
from guimodgms.domain.entities import (
    ComponentDefinition,
    ComponentPackage,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    SetDefinition,
)
from guimodgms.domain.errors import DomainError, EntityNotFoundError, ValidationFailure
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

    component_name: str
    component_label: str
    includes_values: bool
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

    component_name: str
    created: list[ItemReference]
    updated: list[ItemReference]
    unchanged: list[ItemReference]


@dataclass
class _ImportPlan:
    """Plan interne : ce qu'il faut écrire, et ce qui empêche de le faire."""

    items: list[ImportPreviewItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    set_actions: list[tuple[str, SetDefinition]] = field(default_factory=list)  # ("create" | "update", définition)
    component_action: tuple[str, ComponentDefinition] | None = None
    parameter_actions: list[tuple[str, ParameterDefinition]] = field(default_factory=list)
    output_actions: list[tuple[str, OutputDefinition]] = field(default_factory=list)
    values_to_write: dict[str, IndexedValues] = field(default_factory=dict)
    unchanged: list[ItemReference] = field(default_factory=list)


class ComponentExchangeUseCases:
    """Export et import de composants."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        structure_use_cases: StructureUseCases,
        parameter_value_use_cases: ParameterValueUseCases,
        serializer: ComponentPackageSerializer,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._structure_use_cases = structure_use_cases
        self._parameter_value_use_cases = parameter_value_use_cases
        self._serializer = serializer

    # ------------------------------------------------------------------ export

    def export_component(self, component_name: str, include_values: bool) -> str:
        """Produit le texte du fichier d'échange d'un composant (avec ou sans les valeurs saisies)."""
        component = self._structure_repository.get_component(component_name)
        if component is None:
            raise EntityNotFoundError(f"Composant « {component_name} » introuvable.")
        parameters = [p for p in self._structure_repository.list_parameters() if p.component_name == component_name]
        outputs = [o for o in self._structure_repository.list_outputs() if o.component_name == component_name]

        sets_by_name = {s.name: s for s in self._structure_repository.list_sets()}
        needed_set_names: set[str] = set()
        pending_set_names = [name for item in (*parameters, *outputs) for name in item.dimension_set_names]
        while pending_set_names:  # remonte aussi les ensembles parents
            set_name = pending_set_names.pop()
            if set_name in needed_set_names or set_name not in sets_by_name:
                continue
            needed_set_names.add(set_name)
            parent_name = sets_by_name[set_name].parent_set_name
            if parent_name is not None:
                pending_set_names.append(parent_name)
        sets = sort_sets_parents_first(sets_by_name[name] for name in sorted(needed_set_names))

        parameter_values = (
            {p.name: self._value_repository.get_parameter_values(p.name) for p in parameters} if include_values else {}
        )
        package = ComponentPackage(
            component=component, sets=sets, parameters=parameters, outputs=outputs,
            parameter_values=parameter_values, includes_values=include_values,
        )
        return self._serializer.to_text(package)

    # ------------------------------------------------------------------ import

    def preview_import(self, text: str) -> ImportPreview:
        """Analyse un fichier sans rien écrire : statut de chaque élément et obstacles éventuels."""
        package = self._serializer.from_text(text)
        keep_plan = self._build_plan(package, ImportPolicy.KEEP_EXISTING)
        overwrite_plan = self._build_plan(package, ImportPolicy.OVERWRITE)
        overwrite_only_errors = [e for e in overwrite_plan.errors if e not in keep_plan.errors]
        return ImportPreview(
            component_name=package.component.name, component_label=package.component.label,
            includes_values=package.includes_values, items=keep_plan.items,
            blocking_errors=keep_plan.errors, overwrite_blockers=overwrite_only_errors,
        )

    def import_component(self, text: str, policy: ImportPolicy) -> ImportResult:
        """Applique le fichier selon la politique ; refuse tout (sans rien écrire) si le plan est invalide."""
        package = self._serializer.from_text(text)
        plan = self._build_plan(package, policy)
        if plan.errors:
            raise ValidationFailure("Import impossible : " + " ".join(plan.errors))

        self._apply_set_actions(plan.set_actions)
        if plan.component_action is not None:
            action, component = plan.component_action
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

        def references(action_name: str) -> list[ItemReference]:
            """Éléments traités avec l'action donnée, dans l'ordre du plan."""
            found = [ItemReference("set", s.name) for a, s in plan.set_actions if a == action_name]
            if plan.component_action and plan.component_action[0] == action_name:
                found.append(ItemReference("component", plan.component_action[1].name))
            found += [ItemReference("parameter", p.name) for a, p in plan.parameter_actions if a == action_name]
            found += [ItemReference("output", o.name) for a, o in plan.output_actions if a == action_name]
            return found

        return ImportResult(package.component.name, references("create"), references("update"), plan.unchanged)

    # ------------------------------------------------------------------ planification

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

    def _build_plan(self, package: ComponentPackage, policy: ImportPolicy) -> _ImportPlan:
        """Compare le fichier à l'étude et valide le résultat final sur une copie « effective » des ensembles."""
        plan = _ImportPlan()
        overwrite = policy == ImportPolicy.OVERWRITE
        existing_sets = {s.name: s for s in self._structure_repository.list_sets()}
        existing_parameters = {p.name: p for p in self._structure_repository.list_parameters()}
        existing_outputs = {o.name: o for o in self._structure_repository.list_outputs()}
        kind_of_name = {**{n: "set" for n in existing_sets}, **{n: "parameter" for n in existing_parameters},
                        **{n: "output" for n in existing_outputs}}
        kind_labels = {"set": "un ensemble", "parameter": "un paramètre", "output": "une sortie"}

        # Doublons dans le fichier : on ne sait pas lequel retenir.
        symbol_names = [s.name for s in package.sets] + [p.name for p in package.parameters] + [o.name for o in package.outputs]
        for duplicate in sorted({n for n in symbol_names if symbol_names.count(n) > 1}):
            plan.errors.append(f"Le nom « {duplicate} » apparaît plusieurs fois dans le fichier.")

        # Composant.
        component = package.component
        try:
            validate_identifier(component.name, "composant")
            validate_color(component.color)
        except ValidationFailure as error:
            plan.errors.append(str(error))
        existing_component = self._structure_repository.get_component(component.name)
        if existing_component is None:
            plan.component_action = ("create", component)
            plan.items.append(ImportPreviewItem("component", component.name, component.label, ItemStatus.NEW))
        elif existing_component == component:
            plan.items.append(ImportPreviewItem("component", component.name, component.label, ItemStatus.IDENTICAL))
            plan.unchanged.append(ItemReference("component", component.name))
        else:
            plan.items.append(ImportPreviewItem("component", component.name, component.label, ItemStatus.DIFFERENT,
                                                "libellé, description ou couleur différents"))
            if overwrite:
                plan.component_action = ("update", component)
            else:
                plan.unchanged.append(ItemReference("component", component.name))

        # Ensembles (parents d'abord) ; `effective_sets` = ensembles tels qu'ils seront après l'import.
        effective_sets = dict(existing_sets)
        for set_definition in sort_sets_parents_first_safe(package.sets, plan):
            name = set_definition.name
            other_kind = kind_of_name.get(name)
            if other_kind is not None and other_kind != "set":
                self._add_conflict(plan, "set", set_definition.label, name, other_kind, kind_labels)
            elif name not in existing_sets:
                plan.set_actions.append(("create", set_definition))
                effective_sets[name] = set_definition
                plan.items.append(ImportPreviewItem("set", name, set_definition.label, ItemStatus.NEW,
                                                    f"{len(set_definition.elements)} élément(s)"))
            elif existing_sets[name] == set_definition:
                plan.items.append(ImportPreviewItem("set", name, set_definition.label, ItemStatus.IDENTICAL))
                plan.unchanged.append(ItemReference("set", name))
            else:
                plan.items.append(ImportPreviewItem("set", name, set_definition.label, ItemStatus.DIFFERENT,
                                                    self._describe_set_difference(existing_sets[name], set_definition)))
                if overwrite:
                    plan.set_actions.append(("update", set_definition))
                    effective_sets[name] = set_definition
                else:
                    plan.unchanged.append(ItemReference("set", name))
        self._validate_effective_sets(effective_sets, plan)

        # Paramètres.
        for parameter in package.parameters:
            name = parameter.name
            other_kind = kind_of_name.get(name)
            file_values = package.parameter_values.get(name) if package.includes_values else None
            if other_kind is not None and other_kind != "parameter":
                self._add_conflict(plan, "parameter", parameter.label, name, other_kind, kind_labels)
                continue
            existing = existing_parameters.get(name)
            if existing is None:
                self._check(plan, lambda: validate_parameter_definition(parameter, effective_sets))
                plan.parameter_actions.append(("create", parameter))
                self._plan_values(plan, parameter, file_values, effective_sets)
                detail = f"{len(file_values)} valeur(s)" if file_values is not None else ""
                plan.items.append(ImportPreviewItem("parameter", name, parameter.label, ItemStatus.NEW, detail))
                continue
            existing_values = self._value_repository.get_parameter_values(name)
            definition_differs = existing != parameter
            values_differ = file_values is not None and file_values != existing_values
            if not definition_differs and not values_differ:
                plan.items.append(ImportPreviewItem("parameter", name, parameter.label, ItemStatus.IDENTICAL))
                plan.unchanged.append(ItemReference("parameter", name))
                continue
            detail = self._describe_definition_difference(existing, parameter, values_differ)
            plan.items.append(ImportPreviewItem("parameter", name, parameter.label, ItemStatus.DIFFERENT, detail))
            if not overwrite:
                plan.unchanged.append(ItemReference("parameter", name))
                continue
            if existing.dimension_set_names != parameter.dimension_set_names:
                plan.errors.append(
                    f"Le paramètre « {name} » existe avec d'autres dimensions : supprimez-le dans l'étude pour pouvoir le remplacer."
                )
                continue
            self._check(plan, lambda: validate_parameter_definition(parameter, effective_sets))
            plan.parameter_actions.append(("update", parameter))
            self._plan_values(plan, parameter, file_values, effective_sets)

        # Sorties.
        for output in package.outputs:
            name = output.name
            other_kind = kind_of_name.get(name)
            if other_kind is not None and other_kind != "output":
                self._add_conflict(plan, "output", output.label, name, other_kind, kind_labels)
                continue
            existing = existing_outputs.get(name)
            if existing is None:
                self._check(plan, lambda: validate_output_definition(output, effective_sets))
                plan.output_actions.append(("create", output))
                plan.items.append(ImportPreviewItem("output", name, output.label, ItemStatus.NEW))
            elif existing == output:
                plan.items.append(ImportPreviewItem("output", name, output.label, ItemStatus.IDENTICAL))
                plan.unchanged.append(ItemReference("output", name))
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
                    plan.output_actions.append(("update", output))
        return plan

    @staticmethod
    def _check(plan: _ImportPlan, validation) -> None:
        """Exécute une validation du domaine et note son message d'erreur dans le plan au lieu de lever."""
        try:
            validation()
        except ValidationFailure as error:
            plan.errors.append(str(error))

    @staticmethod
    def _add_conflict(plan: _ImportPlan, kind: str, label: str, name: str, other_kind: str, kind_labels: dict[str, str]) -> None:
        """Note un nom déjà pris par un symbole d'un autre type."""
        plan.items.append(ImportPreviewItem(kind, name, label, ItemStatus.CONFLICT, f"nom déjà utilisé par {kind_labels[other_kind]}"))
        plan.errors.append(f"Le nom « {name} » est déjà utilisé dans l'étude par {kind_labels[other_kind]}.")

    def _plan_values(
        self, plan: _ImportPlan, parameter: ParameterDefinition, file_values: IndexedValues | None,
        effective_sets: dict[str, SetDefinition],
    ) -> None:
        """Prévoit l'écriture des valeurs du fichier pour un paramètre, après les avoir validées."""
        if file_values is None:
            return
        try:
            validate_indexed_values(parameter.dimension_set_names, file_values, effective_sets)
        except (ValidationFailure, KeyError) as error:
            plan.errors.append(f"Valeurs du paramètre « {parameter.name} » : {error}")
            return
        plan.values_to_write[parameter.name] = file_values

    @staticmethod
    def _validate_effective_sets(effective_sets: dict[str, SetDefinition], plan: _ImportPlan) -> None:
        """Vérifie, après import, chaque ensemble (éléments valides, sous-ensemble inclus dans son parent)."""
        for set_definition in effective_sets.values():
            try:
                validate_set_definition(set_definition, effective_sets)
            except ValidationFailure as error:
                plan.errors.append(f"Ensemble « {set_definition.name} » : {error}")

    @staticmethod
    def _describe_set_difference(existing: SetDefinition, incoming: SetDefinition) -> str:
        """Résumé lisible de ce qui change entre deux versions d'un ensemble."""
        parts = []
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
        if replace(existing, dimension_set_names=(), component_name=None) != replace(incoming, dimension_set_names=(), component_name=None):
            parts.append("libellé, unité, description ou valeur par défaut")
        if values_differ:
            parts.append("valeurs")
        return ", ".join(parts)


def sort_sets_parents_first_safe(sets: list[SetDefinition], plan: _ImportPlan) -> list[SetDefinition]:
    """Tri parents-d'abord. Les parents absents du fichier sont supposés exister dans l'étude (vérifié plus loin).
    Un cycle est signalé dans le plan plutôt que levé."""
    file_names = {s.name for s in sets}
    # Pour le tri, un parent hors fichier est traité comme déjà déclaré.
    detached = [replace(s, parent_set_name=s.parent_set_name if s.parent_set_name in file_names else None) for s in sets]
    try:
        order = [s.name for s in sort_sets_parents_first(detached)]
    except ValidationFailure as error:
        plan.errors.append(str(error))
        return list(sets)
    by_name = {s.name: s for s in sets}
    return [by_name[name] for name in order]

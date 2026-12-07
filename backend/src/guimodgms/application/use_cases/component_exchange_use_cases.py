"""Cas d'usage : enregistrer un composant dans un fichier d'échange (XML) et charger un tel fichier.

Principes :
- l'export emporte le composant, ses sous-composants, leurs paramètres et sorties, et les ensembles dont ils
  dépendent (parents compris) ; les valeurs saisies sont facultatives ;
- l'import se fait en deux temps : un *aperçu* (rien n'est écrit) puis l'application avec une politique de conflit ;
- tout est planifié et validé AVANT la première écriture (voir `StudyFragmentImporter`).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from guimodgms.application.ports.component_package_serializer import ComponentPackageSerializer
from guimodgms.application.ports.repositories import ParameterValueRepository, StructureRepository
from guimodgms.application.use_cases.study_fragment_importer import (
    ImportPolicy,
    ImportPreview,
    ImportPreviewItem,
    ImportResult,
    ItemReference,
    StudyFragment,
    StudyFragmentImporter,
)
from guimodgms.domain.entities import ComponentPackage
from guimodgms.domain.errors import EntityNotFoundError
from guimodgms.domain.validation import sort_sets_parents_first


@dataclass(frozen=True)
class ComponentImportPreview:
    """Aperçu d'un fichier de composant : identité du composant + aperçu générique de l'import."""

    component_name: str
    component_label: str
    includes_values: bool
    preview: ImportPreview

    @property
    def items(self) -> list[ImportPreviewItem]:
        return self.preview.items

    @property
    def blocking_errors(self) -> list[str]:
        return self.preview.blocking_errors

    @property
    def overwrite_blockers(self) -> list[str]:
        return self.preview.overwrite_blockers

    @property
    def has_differences(self) -> bool:
        return self.preview.has_differences


@dataclass(frozen=True)
class ComponentImportResult:
    """Bilan d'un import de composant."""

    component_name: str
    created: list[ItemReference]
    updated: list[ItemReference]
    unchanged: list[ItemReference]


class ComponentExchangeUseCases:
    """Export et import de composants."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        importer: StudyFragmentImporter,
        serializer: ComponentPackageSerializer,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._importer = importer
        self._serializer = serializer

    # ------------------------------------------------------------------ export

    def export_component(self, component_name: str, include_values: bool) -> str:
        """Produit le texte du fichier d'échange d'un composant (avec ou sans les valeurs saisies)."""
        component = self._structure_repository.get_component(component_name)
        if component is None:
            raise EntityNotFoundError(f"Composant « {component_name} » introuvable.")

        # Le composant et tous ses descendants, parents avant enfants.
        all_components = self._structure_repository.list_components()
        sub_components, frontier = [], [component_name]
        while frontier:
            children = [c for c in all_components if c.parent_component_name in frontier]
            sub_components.extend(children)
            frontier = [c.name for c in children]
        exported_names = {component_name} | {c.name for c in sub_components}

        parameters = [p for p in self._structure_repository.list_parameters() if p.component_name in exported_names]
        outputs = [o for o in self._structure_repository.list_outputs() if o.component_name in exported_names]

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
            component=replace(component, parent_component_name=None),  # le parent éventuel n'appartient pas au fichier
            sets=sets, sub_components=sub_components, parameters=parameters, outputs=outputs,
            parameter_values=parameter_values, includes_values=include_values,
        )
        return self._serializer.to_text(package)

    # ------------------------------------------------------------------ import

    def preview_import(self, text: str) -> ComponentImportPreview:
        """Analyse un fichier sans rien écrire : statut de chaque élément et obstacles éventuels."""
        package = self._serializer.from_text(text)
        preview = self._importer.preview(self._to_fragment(package))
        return ComponentImportPreview(package.component.name, package.component.label, package.includes_values, preview)

    def import_component(self, text: str, policy: ImportPolicy) -> ComponentImportResult:
        """Applique le fichier selon la politique ; refuse tout (sans rien écrire) si le plan est invalide."""
        package = self._serializer.from_text(text)
        plan = self._importer.build_plan(self._to_fragment(package), policy)
        result: ImportResult = self._importer.apply(plan)
        return ComponentImportResult(package.component.name, result.created, result.updated, result.unchanged)

    def _to_fragment(self, package: ComponentPackage) -> StudyFragment:
        """Convertit le fichier en fragment d'étude. Le composant principal garde son parent actuel s'il existe déjà :
        le parent n'est pas une donnée du fichier."""
        existing = self._structure_repository.get_component(package.component.name)
        primary = replace(package.component, parent_component_name=existing.parent_component_name if existing else None)
        return StudyFragment(
            sets=package.sets, components=[primary, *package.sub_components], parameters=package.parameters,
            outputs=package.outputs, parameter_values=package.parameter_values if package.includes_values else {},
        )

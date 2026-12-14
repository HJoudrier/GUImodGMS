"""Cas d'usage : produire un fichier GDX avec les données de l'étude, ou lire un GDX de deux façons distinctes.

Export : tous les ensembles, tous les paramètres (valeurs saisies) et, si on le demande, les sorties d'un calcul (en variables).

Deux imports, qui ne se mélangent jamais :
- **import de MODÈLE** : on choisit les ensembles, paramètres et variables (séries temporelles comprises) à DÉCLARER dans
  l'interface, leur rôle (paramètre d'entrée ou sortie) et leur composant. Seule la structure est écrite : aucune valeur,
  et les ensembles sont créés sans éléments (sauf demande explicite), car les éléments sont des données ;
- **import de DONNÉES** : on REMPLIT ce qui est déjà déclaré (éléments des ensembles, valeurs des paramètres et séries
  temporelles, valeurs des sorties). Aucune définition n'est créée ni modifiée : un symbole absent du modèle est refusé.

Dans les deux cas on regarde d'abord le contenu du fichier (`inspect_file`), puis un aperçu valide la sélection avant toute écriture.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from guimodgms.application.ports.gdx_file_gateway import GdxFileGateway
from guimodgms.application.ports.repositories import ParameterValueRepository, RunRepository, StructureRepository
from guimodgms.application.use_cases.study_fragment_importer import (
    ImportPolicy,
    ImportPreview,
    ItemStatus,
    ImportPreviewItem,
    ImportResult,
    StudyFragment,
    StudyFragmentImporter,
)
from guimodgms.domain.entities import (
    ComponentDefinition,
    GdxContent,
    GdxDataSymbol,
    GdxRelationSymbol,
    GdxSetSymbol,
    GdxUnsupportedSymbol,
    OutputDefinition,
    ParameterDefinition,
    RunRecord,
    RunStatus,
    SetDefinition,
)
from guimodgms.domain.errors import EntityNotFoundError, ValidationFailure
from guimodgms.domain.validation import sort_sets_parents_first

ROLE_PARAMETER = "parameter"
ROLE_OUTPUT = "output"
GDX_IMPORT_RUNNER_KIND = "gdx_import"
UNIVERSE = "*"
NEW_COMPONENT_COLORS = ["#F59E0B", "#22C55E", "#38BDF8", "#A78BFA", "#F472B6", "#2DD4BF", "#FB923C", "#94A3B8"]


# ---------------------------------------------------------------------- inspection du fichier


@dataclass(frozen=True)
class GdxSetInfo:
    """Un ensemble du fichier, tel que présenté à l'utilisateur pour qu'il choisisse."""

    name: str
    description: str
    parent_name: str  # « * » (univers) ou ensemble parent ; vide pour un ensemble multidimensionnel
    element_count: int  # éléments (ensemble simple) ou n-uplets (ensemble multidimensionnel)
    exists_in_study: bool
    dimension: int = 1  # 1 = ensemble simple ; ≥ 2 = ensemble multidimensionnel (relation)
    domain_names: tuple[str, ...] = ()  # un nom d'ensemble par dimension (ensemble multidimensionnel)
    # Explique pourquoi le parent déclaré ne peut pas être gardé (lui-même, cycle, introuvable…) : l'ensemble sera alors
    # défini sur l'ensemble universel. `None` si le parent déclaré est utilisable.
    parent_problem: str | None = None


@dataclass(frozen=True)
class GdxSymbolInfo:
    """Un paramètre ou une variable du fichier."""

    name: str
    kind: str  # "parameter" | "variable"
    description: str
    domain_names: tuple[str, ...]
    record_count: int
    suggested_role: str
    exists_in_study_as: str | None  # "set" | "parameter" | "output" | None


@dataclass(frozen=True)
class GdxInspection:
    """Ce que contient un fichier GDX (rien n'est importé)."""

    sets: list[GdxSetInfo]
    symbols: list[GdxSymbolInfo]
    unsupported: list[GdxUnsupportedSymbol]


# ---------------------------------------------------------------------- sélection de l'utilisateur


@dataclass(frozen=True)
class NewComponentRequest:
    """Composant (ou sous-composant) à créer pour accueillir des symboles importés."""

    name: str
    label: str
    parent_component_name: str | None = None


@dataclass(frozen=True)
class SetImportChoice:
    """Ensemble du fichier à importer.

    `use_universe` : définir l'ensemble sur l'ensemble universel (sans parent), quel que soit son domaine dans le fichier.
    `dimension_set_names` : pour un ensemble multidimensionnel, l'ensemble à utiliser pour chaque dimension (utile
    seulement pour les dimensions de domaine « * » ; sinon l'ensemble est déduit des éléments rencontrés).
    """

    name: str
    is_time_axis: bool = False
    use_universe: bool = False
    dimension_set_names: tuple[str, ...] | None = None


@dataclass(frozen=True)
class SymbolImportChoice:
    """Paramètre ou variable du fichier à importer, avec son rôle et son composant d'accueil.

    `dimension_set_names` (facultatif) donne, pour chaque dimension, le nom de l'ensemble à utiliser ; c'est nécessaire
    seulement pour les dimensions de domaine « * » (non typées) : sinon l'ensemble est déduit des éléments rencontrés.
    """

    name: str
    role: str = ROLE_PARAMETER
    component_name: str | None = None
    dimension_set_names: tuple[str, ...] | None = None


@dataclass(frozen=True)
class GdxImportSelection:
    """Tout ce que l'utilisateur a choisi dans le fichier."""

    sets: list[SetImportChoice] = field(default_factory=list)
    symbols: list[SymbolImportChoice] = field(default_factory=list)
    new_components: list[NewComponentRequest] = field(default_factory=list)
    conflict_policy: ImportPolicy = ImportPolicy.KEEP_EXISTING
    # Import de modèle : False (défaut) = ensembles créés vides, les éléments étant des données (import de données).
    include_set_elements: bool = False


ELEMENTS_MERGE = "merge"  # ajoute les éléments du fichier à ceux de l'étude
ELEMENTS_REPLACE = "replace"  # remplace les éléments de l'étude par ceux du fichier
VALUES_REPLACE = "replace"  # remplace toutes les valeurs du symbole par celles du fichier
VALUES_MERGE = "merge"  # les valeurs du fichier écrasent les mêmes index ; les autres valeurs sont conservées


@dataclass(frozen=True)
class GdxDataSelection:
    """Ce qu'on charge depuis un GDX dans le modèle déjà déclaré (import de DONNÉES).

    `set_names` : ensembles (ou ensembles multidimensionnels) dont on charge les éléments ;
    `symbol_names` : paramètres / variables dont on charge les valeurs (le rôle est celui du modèle : paramètre ou sortie).
    """

    set_names: list[str] = field(default_factory=list)
    symbol_names: list[str] = field(default_factory=list)
    elements_policy: str = ELEMENTS_MERGE
    values_policy: str = VALUES_REPLACE


@dataclass(frozen=True)
class GdxImportResult:
    """Bilan d'un import GDX ; `run_id` désigne le calcul « importé » qui porte les valeurs de sortie, s'il y en a."""

    result: ImportResult
    run_id: str | None


class GdxExchangeUseCases:
    """Export et import de fichiers GDX."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        run_repository: RunRepository,
        importer: StudyFragmentImporter,
        gdx_gateway: GdxFileGateway,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._run_repository = run_repository
        self._importer = importer
        self._gdx_gateway = gdx_gateway

    # ------------------------------------------------------------------ export

    def export_study(self, run_id: str | None = None) -> bytes:
        """Produit un GDX avec tous les ensembles et paramètres ; avec `run_id`, les sorties de ce calcul en variables."""
        content = GdxContent()
        sets = self._structure_repository.list_sets()
        for set_definition in sort_sets_parents_first(sets):
            if set_definition.is_multidimensional:
                content.relations.append(GdxRelationSymbol(
                    name=set_definition.name, description=set_definition.label,
                    domain_names=set_definition.dimension_set_names, tuples=set_definition.tuples,
                ))
                continue
            content.sets.append(GdxSetSymbol(
                name=set_definition.name, description=set_definition.label,
                parent_name=set_definition.parent_set_name or UNIVERSE, elements=set_definition.elements,
            ))
        for parameter in self._structure_repository.list_parameters():
            content.data_symbols.append(GdxDataSymbol(
                name=parameter.name, kind="parameter", description=self._describe(parameter.label, parameter.unit),
                domain_names=parameter.dimension_set_names,
                records=dict(self._value_repository.get_parameter_values(parameter.name)),
            ))
        if run_id is not None:
            if self._run_repository.get_run(run_id) is None:
                raise EntityNotFoundError(f"Calcul « {run_id} » introuvable.")
            for output in self._structure_repository.list_outputs():
                values = self._run_repository.get_run_output_values(run_id, output.name)
                if values is None:
                    continue
                content.data_symbols.append(GdxDataSymbol(
                    name=output.name, kind="variable", description=self._describe(output.label, output.unit),
                    domain_names=output.dimension_set_names, records=dict(values),
                ))
        return self._gdx_gateway.write(content)

    @staticmethod
    def _describe(label: str, unit: str) -> str:
        """Texte explicatif écrit dans le GDX : libellé suivi de l'unité entre crochets."""
        return f"{label} [{unit}]" if unit else label

    # ------------------------------------------------------------------ inspection

    def inspect_file(self, gdx_bytes: bytes) -> GdxInspection:
        """Liste le contenu d'un GDX et indique ce qui existe déjà dans l'étude (aucune écriture)."""
        content = self._gdx_gateway.read(gdx_bytes)
        study_set_names = {s.name for s in self._structure_repository.list_sets()}
        study_kinds = self._kind_of_study_names()
        gdx_sets = {s.name: s for s in content.sets}
        relation_names = {r.name for r in content.relations}
        set_infos = []
        for gdx_set in content.sets:
            parent_name = self._canonical_name(gdx_set.parent_name, content.aliases)
            _parent, problem = self._resolve_parent(gdx_set.name, gdx_sets, relation_names, content.aliases, self._study_sets_by_name())
            set_infos.append(GdxSetInfo(
                gdx_set.name, gdx_set.description, parent_name, len(gdx_set.elements), gdx_set.name in study_set_names,
                parent_problem=problem,
            ))
        for relation in content.relations:
            set_infos.append(GdxSetInfo(
                relation.name, relation.description, "", len(relation.tuples), relation.name in study_set_names,
                dimension=len(relation.domain_names),
                domain_names=tuple(self._canonical_name(name, content.aliases) for name in relation.domain_names),
            ))
        return GdxInspection(
            sets=set_infos,
            symbols=[
                GdxSymbolInfo(
                    name=symbol.name, kind=symbol.kind, description=symbol.description,
                    domain_names=tuple(self._canonical_name(name, content.aliases) for name in symbol.domain_names),
                    record_count=len(symbol.records), suggested_role=ROLE_OUTPUT if symbol.kind == "variable" else ROLE_PARAMETER,
                    exists_in_study_as=study_kinds.get(symbol.name),
                )
                for symbol in content.data_symbols
            ],
            unsupported=content.unsupported,
        )

    def _study_sets_by_name(self) -> dict[str, SetDefinition]:
        """Ensembles de l'étude, indexés par nom."""
        return {s.name: s for s in self._structure_repository.list_sets()}

    @staticmethod
    def _canonical_name(domain_name: str, aliases: dict[str, str]) -> str:
        """Remplace un alias GAMS par l'ensemble qu'il désigne (« * » pour l'univers) ; les alias en chaîne sont suivis."""
        seen: set[str] = set()
        while domain_name in aliases and domain_name not in seen:
            seen.add(domain_name)
            domain_name = aliases[domain_name]
        return domain_name

    def _resolve_parent(
        self,
        set_name: str,
        gdx_sets: dict[str, GdxSetSymbol],
        relation_names: set[str],
        aliases: dict[str, str],
        study_sets: dict[str, SetDefinition],
    ) -> tuple[str | None, str | None]:
        """Parent réellement utilisable pour l'ensemble `set_name` du fichier, et la raison d'un éventuel repli.

        Renvoie `(parent, problème)` : `parent` vaut `None` quand l'ensemble est défini sur l'ensemble universel, soit parce
        que le fichier le déclare ainsi (`problème` vaut alors `None`), soit par repli (`problème` explique pourquoi) :
        domaine égal à l'ensemble lui-même, cycle de domaines, domaine multidimensionnel ou introuvable.
        """
        declared = self._canonical_name(gdx_sets[set_name].parent_name, aliases)
        if declared == UNIVERSE:
            return None, None
        if declared == set_name:
            return None, "se déclare lui-même comme domaine"
        # Cycle : on remonte la chaîne de domaines ; si elle revient sur l'ensemble, il en fait partie.
        chain, current = [set_name], declared
        while current in gdx_sets and current not in chain:
            chain.append(current)
            current = self._canonical_name(gdx_sets[current].parent_name, aliases)
        if current == set_name:
            return None, "fait partie d'un cycle de domaines (" + " → ".join(chain + [set_name]) + ")"
        if declared in relation_names or (declared in study_sets and declared not in gdx_sets and study_sets[declared].is_multidimensional):
            return None, f"son domaine « {declared} » est un ensemble multidimensionnel"
        if declared not in gdx_sets and declared not in study_sets:
            return None, f"son domaine « {declared} » est introuvable"
        return declared, None

    def _kind_of_study_names(self) -> dict[str, str]:
        """Type (ensemble, paramètre, sortie) de chaque nom déjà utilisé dans l'étude."""
        kinds = {s.name: "set" for s in self._structure_repository.list_sets()}
        kinds.update({p.name: "parameter" for p in self._structure_repository.list_parameters()})
        kinds.update({o.name: "output" for o in self._structure_repository.list_outputs()})
        return kinds

    # ------------------------------------------------------------------ import

    def preview_model_import(self, gdx_bytes: bytes, selection: GdxImportSelection) -> ImportPreview:
        """Import de modèle : valide la sélection sans rien écrire (structure seulement, aucune valeur)."""
        fragment, notes, selection_errors = self._build_model_fragment(self._gdx_gateway.read(gdx_bytes), selection)
        preview = self._importer.preview(fragment)
        items = [self._with_note(item, notes) for item in preview.items]
        return ImportPreview(items, selection_errors + preview.blocking_errors, preview.overwrite_blockers)

    def import_model(self, gdx_bytes: bytes, selection: GdxImportSelection) -> ImportResult:
        """Import de modèle : déclare les ensembles, paramètres, sorties et composants choisis. Aucune valeur n'est écrite."""
        fragment, _notes, selection_errors = self._build_model_fragment(self._gdx_gateway.read(gdx_bytes), selection)
        if selection_errors:
            raise ValidationFailure("Import impossible : " + " ".join(selection_errors))
        return self._importer.apply(self._importer.build_plan(fragment, selection.conflict_policy))

    def preview_data_import(self, gdx_bytes: bytes, selection: GdxDataSelection) -> ImportPreview:
        """Import de données : valide le chargement sans rien écrire."""
        fragment, errors = self._build_data_fragment(self._gdx_gateway.read(gdx_bytes), selection)
        plan = self._importer.build_plan(fragment, ImportPolicy.OVERWRITE)
        return ImportPreview(self._describe_data_items(plan.items, fragment), errors + plan.errors, [])

    @staticmethod
    def _describe_data_items(items: list[ImportPreviewItem], fragment: StudyFragment) -> list[ImportPreviewItem]:
        """Phrases adaptées au chargement de données : nombre de valeurs lues (les sorties vont dans un calcul « importé »)."""
        described = []
        for item in items:
            if item.kind == "parameter" and item.name in fragment.parameter_values:
                count = len(fragment.parameter_values[item.name])
                changed = item.status == ItemStatus.DIFFERENT
                item = ImportPreviewItem(item.kind, item.name, item.label, item.status, f"{count} valeur(s)" + ("" if changed else " : déjà à jour"))
            elif item.kind == "output" and item.name in fragment.output_values:
                count = len(fragment.output_values[item.name])
                item = ImportPreviewItem(item.kind, item.name, item.label, ItemStatus.DIFFERENT, f"{count} valeur(s), rangées dans un calcul « Import GDX »")
            described.append(item)
        return described

    def import_data(self, gdx_bytes: bytes, selection: GdxDataSelection, file_label: str) -> GdxImportResult:
        """Import de données : remplit éléments et valeurs du modèle déjà déclaré ; les sorties vont dans un calcul « Import GDX »."""
        fragment, errors = self._build_data_fragment(self._gdx_gateway.read(gdx_bytes), selection)
        if errors:
            raise ValidationFailure("Import impossible : " + " ".join(errors))
        plan = self._importer.build_plan(fragment, ImportPolicy.OVERWRITE)
        result = self._importer.apply(plan)
        run_id = self._store_output_values_as_run(plan.output_values_to_write, file_label) if plan.output_values_to_write else None
        return GdxImportResult(result, run_id)

    def _store_output_values_as_run(self, output_values: dict, file_label: str) -> str:
        """Crée un calcul « importé » (réussi) qui contient les valeurs de sortie lues dans le fichier."""
        now = datetime.now(timezone.utc)
        run = RunRecord(
            run_id=uuid.uuid4().hex[:12], label=f"Import GDX : {file_label}"[:120], status=RunStatus.SUCCEEDED,
            runner_kind=GDX_IMPORT_RUNNER_KIND, created_at=now, finished_at=now,
            log_text=f"Valeurs de {len(output_values)} sortie(s) importées depuis « {file_label} ».",
        )
        self._run_repository.save_run(run)
        for output_name, values in output_values.items():
            self._run_repository.save_run_output_values(run.run_id, output_name, values)
        return run.run_id

    @staticmethod
    def _with_note(item: ImportPreviewItem, notes: dict[tuple[str, str], str]) -> ImportPreviewItem:
        """Ajoute à une ligne d'aperçu la remarque éventuelle (ensemble ajouté d'office ou déduit)."""
        note = notes.get((item.kind, item.name))
        if note is None:
            return item
        return ImportPreviewItem(item.kind, item.name, item.label, item.status, f"{item.detail} · {note}" if item.detail else note)

    # ------------------------------------------------------------------ modèle : structure seulement

    def _build_model_fragment(
        self, content: GdxContent, selection: GdxImportSelection
    ) -> tuple[StudyFragment, dict[tuple[str, str], str], list[str]]:
        """Fragment de STRUCTURE : définitions sans aucune valeur ; ensembles vides (ou conservés tels quels s'ils existent déjà)
        sauf si `include_set_elements`."""
        fragment, notes, errors = self._build_fragment(content, selection)
        study_sets = self._study_sets_by_name()
        structural_sets = []
        for set_definition in fragment.sets:
            if selection.include_set_elements:
                structural_sets.append(set_definition)
                continue
            existing = study_sets.get(set_definition.name)
            keep_existing_members = existing is not None and existing.is_multidimensional == set_definition.is_multidimensional
            structural_sets.append(replace(
                set_definition,
                elements=existing.elements if keep_existing_members else (),
                tuples=existing.tuples if keep_existing_members else (),
            ))
            if not keep_existing_members and (set_definition.elements or set_definition.tuples):
                notes.setdefault(("set", set_definition.name), "créé sans éléments (à remplir avec l'import de données)")
        fragment.sets = structural_sets
        fragment.parameter_values = {}
        fragment.output_values = {}
        return fragment, notes, errors

    # ------------------------------------------------------------------ données : valeurs seulement

    def _build_data_fragment(self, content: GdxContent, selection: GdxDataSelection) -> tuple[StudyFragment, list[str]]:
        """Fragment de DONNÉES : les définitions de l'étude, inchangées, avec les éléments et valeurs lus dans le fichier.

        Chaque symbole choisi doit déjà exister dans le modèle (même nom, même nombre de dimensions) : rien n'est créé.
        """
        errors: list[str] = []
        fragment = StudyFragment()
        if selection.elements_policy not in (ELEMENTS_MERGE, ELEMENTS_REPLACE):
            errors.append(f"Politique d'éléments inconnue « {selection.elements_policy} ».")
        if selection.values_policy not in (VALUES_REPLACE, VALUES_MERGE):
            errors.append(f"Politique de valeurs inconnue « {selection.values_policy} ».")
        if not (selection.set_names or selection.symbol_names):
            errors.append("Aucun ensemble ni symbole sélectionné.")
        study_sets = self._study_sets_by_name()
        study_parameters = {p.name: p for p in self._structure_repository.list_parameters()}
        study_outputs = {o.name: o for o in self._structure_repository.list_outputs()}
        gdx_sets = {s.name: s for s in content.sets}
        gdx_relations = {r.name: r for r in content.relations}
        gdx_symbols = {s.name: s for s in content.data_symbols}
        unsupported = {s.name: s for s in content.unsupported}
        not_in_model = "n'existe pas dans le modèle : importez d'abord le modèle"

        def merged(existing: tuple, incoming: tuple) -> tuple:
            """Éléments (ou n-uplets) actuels suivis de ceux du fichier qui manquent, ou ceux du fichier seuls."""
            if selection.elements_policy == ELEMENTS_REPLACE:
                return incoming
            known = set(existing)
            return existing + tuple(item for item in incoming if item not in known)

        for set_name in dict.fromkeys(selection.set_names):
            existing = study_sets.get(set_name)
            if set_name not in gdx_sets and set_name not in gdx_relations:
                errors.append(f"L'ensemble « {set_name} » est absent du fichier.")
            elif existing is None:
                errors.append(f"L'ensemble « {set_name} » {not_in_model}.")
            elif set_name in gdx_relations:
                if not existing.is_multidimensional:
                    errors.append(f"« {set_name} » est un ensemble simple dans le modèle mais multidimensionnel dans le fichier.")
                else:
                    fragment.sets.append(replace(existing, tuples=merged(existing.tuples, gdx_relations[set_name].tuples)))
            elif existing.is_multidimensional:
                errors.append(f"« {set_name} » est multidimensionnel dans le modèle mais simple dans le fichier.")
            else:
                fragment.sets.append(replace(existing, elements=merged(existing.elements, gdx_sets[set_name].elements)))

        for symbol_name in dict.fromkeys(selection.symbol_names):
            symbol = gdx_symbols.get(symbol_name)
            if symbol is None:
                reason = unsupported[symbol_name].reason if symbol_name in unsupported else "absent du fichier"
                errors.append(f"« {symbol_name} » ne peut pas être chargé : {reason}.")
                continue
            definition = study_parameters.get(symbol_name) or study_outputs.get(symbol_name)
            if definition is None:
                errors.append(f"« {symbol_name} » {not_in_model}.")
                continue
            if len(definition.dimension_set_names) != len(symbol.domain_names):
                errors.append(
                    f"« {symbol_name} » a {len(symbol.domain_names)} dimension(s) dans le fichier mais "
                    f"{len(definition.dimension_set_names)} dans le modèle ({', '.join(definition.dimension_set_names) or 'scalaire'})."
                )
                continue
            if symbol_name in study_parameters:
                values = dict(symbol.records)
                if selection.values_policy == VALUES_MERGE:
                    values = {**self._value_repository.get_parameter_values(symbol_name), **values}
                fragment.parameters.append(study_parameters[symbol_name])
                fragment.parameter_values[symbol_name] = values
            else:
                fragment.outputs.append(study_outputs[symbol_name])
                fragment.output_values[symbol_name] = dict(symbol.records)
        return fragment, errors

    # ------------------------------------------------------------------ construction du fragment

    def _build_fragment(
        self, content: GdxContent, selection: GdxImportSelection
    ) -> tuple[StudyFragment, dict[tuple[str, str], str], list[str]]:
        """Transforme la sélection en `StudyFragment`. Renvoie aussi des remarques d'affichage et les erreurs de sélection."""
        errors: list[str] = []
        notes: dict[tuple[str, str], str] = {}
        aliases = content.aliases
        canonical = lambda name: self._canonical_name(name, aliases)  # noqa: E731 - raccourci local
        gdx_sets = {s.name: s for s in content.sets}
        gdx_relations = {r.name: r for r in content.relations}
        gdx_symbols = {s.name: s for s in content.data_symbols}
        unsupported = {s.name: s for s in content.unsupported}
        study_sets = self._study_sets_by_name()
        set_choices = {choice.name: choice for choice in selection.sets}
        explicitly_selected_sets = set(set_choices)

        fragment = StudyFragment()
        for new_component in selection.new_components:
            fragment.components.append(ComponentDefinition(
                name=new_component.name, label=new_component.label.strip() or new_component.name,
                color=NEW_COMPONENT_COLORS[len(fragment.components) % len(NEW_COMPONENT_COLORS)],
                parent_component_name=new_component.parent_component_name,
            ))

        def dimensions_of(owner_name: str, domain_names: tuple[str, ...], requested: tuple[str, ...] | None) -> tuple[str, ...] | None:
            """Ensemble utilisé pour chaque dimension d'un symbole ou d'une relation : celui demandé, sinon le domaine
            (alias résolu), sinon un ensemble déduit des éléments (domaine « * »). `None` si la demande est invalide."""
            if requested is not None and len(requested) != len(domain_names):
                errors.append(f"« {owner_name} » : {len(domain_names)} dimension(s) attendue(s).")
                return None
            names = []
            for position, domain_name in enumerate(domain_names):
                requested_name = (requested[position].strip() if requested else "") or ""
                domain_name = canonical(domain_name)
                names.append(requested_name or (domain_name if domain_name != UNIVERSE else f"{owner_name}_dim{position + 1}"))
            return tuple(names)

        # 1. Symboles de données choisis et ensemble utilisé pour chacune de leurs dimensions.
        chosen: list[tuple[SymbolImportChoice, GdxDataSymbol, tuple[str, ...]]] = []
        inferred_elements: dict[str, dict[str, None]] = {}  # nom d'ensemble déduit -> éléments (ordre d'apparition)
        for choice in selection.symbols:
            symbol = gdx_symbols.get(choice.name)
            if symbol is None:
                reason = unsupported[choice.name].reason if choice.name in unsupported else "absent du fichier"
                errors.append(f"« {choice.name} » ne peut pas être importé : {reason}.")
                continue
            if choice.role not in (ROLE_PARAMETER, ROLE_OUTPUT):
                errors.append(f"Rôle inconnu « {choice.role} » pour « {choice.name} ».")
                continue
            dimension_sets = dimensions_of(symbol.name, symbol.domain_names, choice.dimension_set_names)
            if dimension_sets is not None:
                chosen.append((choice, symbol, dimension_sets))

        # 1 bis. Ensembles multidimensionnels choisis et ensemble utilisé pour chacune de leurs dimensions.
        chosen_relations: list[tuple[GdxRelationSymbol, tuple[str, ...]]] = []
        for set_choice in selection.sets:
            relation = gdx_relations.get(set_choice.name)
            if relation is None:
                continue
            dimension_sets = dimensions_of(relation.name, relation.domain_names, set_choice.dimension_set_names)
            if dimension_sets is not None:
                chosen_relations.append((relation, dimension_sets))

        # 2. Ensembles nécessaires : ceux choisis, ceux requis par un symbole choisi, et les parents des deux.
        resolved: dict[str, SetDefinition] = {}
        in_progress: set[str] = set()

        def resolve(set_name: str, required_by: str | None) -> None:
            """Décide de la provenance de l'ensemble `set_name` : fichier, étude déjà existante, ou déduit des éléments."""
            if set_name in resolved or set_name in in_progress:
                return
            if set_name in gdx_relations:
                if required_by is not None:
                    errors.append(f"« {set_name} » est un ensemble multidimensionnel : il ne peut pas servir de dimension à « {required_by} ».")
                return
            in_progress.add(set_name)
            if set_name in gdx_sets and (set_name in explicitly_selected_sets or set_name not in study_sets):
                gdx_set = gdx_sets[set_name]
                parent_name, problem = self._resolve_parent(set_name, gdx_sets, set(gdx_relations), aliases, study_sets)
                forced_universe = set_choices.get(set_name, SetImportChoice(set_name)).use_universe
                if forced_universe:
                    parent_name = None
                    notes[("set", set_name)] = "défini sur l'ensemble universel (choix de l'utilisateur)"
                elif problem is not None:
                    notes[("set", set_name)] = f"défini sur l'ensemble universel : {problem}"
                if parent_name is not None:
                    resolve(parent_name, set_name)
                resolved[set_name] = SetDefinition(
                    name=set_name, label=gdx_set.description.strip() or set_name, elements=gdx_set.elements,
                    parent_set_name=parent_name, is_time_axis=bool(set_choices.get(set_name) and set_choices[set_name].is_time_axis),
                )
                if set_name not in explicitly_selected_sets:
                    required_note = f"ajouté car requis par « {required_by} »"
                    notes[("set", set_name)] = f"{notes[('set', set_name)]} · {required_note}" if ("set", set_name) in notes else required_note
            elif set_name in study_sets:
                pass  # on s'appuie sur l'ensemble existant de l'étude
            elif set_name in inferred_elements or required_by is not None and set_name not in gdx_sets:
                inferred_elements.setdefault(set_name, {})
            else:
                errors.append(f"Ensemble « {set_name} » introuvable.")
            in_progress.discard(set_name)

        for set_choice in selection.sets:
            if set_choice.name not in gdx_sets and set_choice.name not in gdx_relations:
                errors.append(f"L'ensemble « {set_choice.name} » est absent du fichier.")
        for choice, symbol, dimension_sets in chosen:
            for set_name in dimension_sets:
                resolve(set_name, choice.name)
        for relation, dimension_sets in chosen_relations:
            for set_name in dimension_sets:
                resolve(set_name, relation.name)
        for set_choice in selection.sets:
            if set_choice.name in gdx_sets:
                resolve(set_choice.name, None)

        # 3. Ensembles déduits : réunion des éléments rencontrés dans les colonnes concernées.
        for _choice, symbol, dimension_sets in chosen:
            for position, set_name in enumerate(dimension_sets):
                if set_name in inferred_elements:
                    for index_tuple in symbol.records:
                        inferred_elements[set_name][index_tuple[position]] = None
        for relation, dimension_sets in chosen_relations:
            for position, set_name in enumerate(dimension_sets):
                if set_name in inferred_elements:
                    for member in relation.tuples:
                        inferred_elements[set_name][member[position]] = None
        for set_name, elements in inferred_elements.items():
            resolved[set_name] = SetDefinition(name=set_name, label=set_name, elements=tuple(elements))
            notes[("set", set_name)] = "déduit des éléments rencontrés dans le fichier"

        # 3 bis. Ensembles multidimensionnels : leurs dimensions sont maintenant connues.
        for relation, dimension_sets in chosen_relations:
            if relation.name in study_sets and not study_sets[relation.name].is_multidimensional:
                errors.append(f"« {relation.name} » existe dans l'étude comme ensemble simple : renommez-le ou supprimez l'ensemble existant.")
            resolved[relation.name] = SetDefinition(
                name=relation.name, label=relation.description.strip() or relation.name,
                elements=(), dimension_set_names=dimension_sets, tuples=relation.tuples,
            )
        fragment.sets = list(resolved.values())

        # 4. Paramètres et sorties.
        for choice, symbol, dimension_sets in chosen:
            label = symbol.description.strip() or symbol.name
            if choice.role == ROLE_PARAMETER:
                fragment.parameters.append(ParameterDefinition(
                    name=symbol.name, label=label, dimension_set_names=dimension_sets, component_name=choice.component_name,
                ))
                fragment.parameter_values[symbol.name] = symbol.records
            else:
                fragment.outputs.append(OutputDefinition(
                    name=symbol.name, label=label, dimension_set_names=dimension_sets, component_name=choice.component_name,
                ))
                fragment.output_values[symbol.name] = symbol.records
        if not (selection.sets or selection.symbols):
            errors.append("Aucun symbole sélectionné.")
        return fragment, notes, errors

"""Cas d'usage : produire un fichier GDX avec les données de l'étude, ou lire un GDX en choisissant ce qu'on importe.

Export : tous les ensembles, tous les paramètres (valeurs saisies) et, si on le demande, les sorties d'un calcul (en variables).
Import : on regarde d'abord le contenu du fichier (`inspect_file`), puis l'utilisateur choisit les symboles à importer,
leur rôle (paramètre d'entrée ou sortie) et le composant qui les reçoit ; un aperçu valide la sélection avant toute écriture.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from guimodgms.application.ports.gdx_file_gateway import GdxFileGateway
from guimodgms.application.ports.repositories import ParameterValueRepository, RunRepository, StructureRepository
from guimodgms.application.use_cases.study_fragment_importer import (
    ImportPolicy,
    ImportPreview,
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

    def preview_import(self, gdx_bytes: bytes, selection: GdxImportSelection) -> ImportPreview:
        """Valide la sélection sans rien écrire : statut de chaque élément et obstacles éventuels."""
        fragment, notes, selection_errors = self._build_fragment(self._gdx_gateway.read(gdx_bytes), selection)
        preview = self._importer.preview(fragment)
        items = [self._with_note(item, notes) for item in preview.items]
        return ImportPreview(items, selection_errors + preview.blocking_errors, preview.overwrite_blockers)

    def import_file(self, gdx_bytes: bytes, selection: GdxImportSelection, file_label: str) -> GdxImportResult:
        """Importe la sélection ; les valeurs des symboles importés comme « sorties » vont dans un calcul « Import GDX »."""
        fragment, _notes, selection_errors = self._build_fragment(self._gdx_gateway.read(gdx_bytes), selection)
        if selection_errors:
            raise ValidationFailure("Import impossible : " + " ".join(selection_errors))
        plan = self._importer.build_plan(fragment, selection.conflict_policy)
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

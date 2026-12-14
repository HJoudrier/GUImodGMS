"""Schémas JSON de l'API HTTP (validation des requêtes et forme des réponses), avec conversion depuis/vers le domaine."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from guimodgms.application.use_cases.component_exchange_use_cases import ComponentImportPreview, ComponentImportResult
from guimodgms.application.use_cases.gdx_exchange_use_cases import (
    GdxDataSelection,
    GdxImportResult,
    GdxImportSelection,
    GdxInspection,
    NewComponentRequest,
    SetImportChoice,
    SymbolImportChoice,
)
from guimodgms.application.use_cases.project_exchange_use_cases import ProjectCounts, ProjectImportPreview
from guimodgms.application.use_cases.scenario_use_cases import ParameterDifference, ScenarioApplyResult
from guimodgms.application.use_cases.study_fragment_importer import ImportPolicy
from guimodgms.application.use_cases.structure_use_cases import StudyOverview
from guimodgms.domain.entities import (
    ComponentDefinition,
    CurveAxisDefinition,
    CurveDefinition,
    CurveSeriesDefinition,
    DimensionChoice,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    RunRecord,
    ScenarioDefinition,
    RunSettings,
    SetDefinition,
)


class StrictModel(BaseModel):
    """Base des schémas de requête : refuse les champs inconnus pour signaler les fautes de frappe."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------- ensembles


class SetSchema(StrictModel):
    name: str
    label: str
    elements: list[str] = Field(default_factory=list)
    parent_set_name: str | None = None
    is_time_axis: bool = False
    description: str = ""
    # Ensemble multidimensionnel : ensembles de définition (≥ 2) et n-uplets ; `elements` reste alors vide.
    dimension_set_names: list[str] = Field(default_factory=list)
    tuples: list[list[str]] = Field(default_factory=list)

    def to_domain(self) -> SetDefinition:
        """Convertit la requête en entité du domaine."""
        return SetDefinition(
            name=self.name, label=self.label, elements=tuple(self.elements),
            parent_set_name=self.parent_set_name, is_time_axis=self.is_time_axis, description=self.description,
            dimension_set_names=tuple(self.dimension_set_names), tuples=tuple(tuple(member) for member in self.tuples),
        )

    @classmethod
    def from_domain(cls, set_definition: SetDefinition) -> "SetSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(
            name=set_definition.name, label=set_definition.label, elements=list(set_definition.elements),
            parent_set_name=set_definition.parent_set_name, is_time_axis=set_definition.is_time_axis,
            description=set_definition.description, dimension_set_names=list(set_definition.dimension_set_names),
            tuples=[list(member) for member in set_definition.tuples],
        )


# ---------------------------------------------------------------------- composants


class ComponentSchema(StrictModel):
    name: str
    label: str
    description: str = ""
    color: str = "#38BDF8"
    parent_component_name: str | None = None

    def to_domain(self) -> ComponentDefinition:
        """Convertit la requête en entité du domaine."""
        return ComponentDefinition(
            name=self.name, label=self.label, description=self.description, color=self.color,
            parent_component_name=self.parent_component_name,
        )

    @classmethod
    def from_domain(cls, component: ComponentDefinition) -> "ComponentSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(
            name=component.name, label=component.label, description=component.description, color=component.color,
            parent_component_name=component.parent_component_name,
        )


# ---------------------------------------------------------------------- paramètres et sorties


class ParameterSchema(StrictModel):
    name: str
    label: str
    unit: str = ""
    description: str = ""
    dimension_set_names: list[str] = Field(default_factory=list)
    component_name: str | None = None
    default_value: float | None = None

    def to_domain(self) -> ParameterDefinition:
        """Convertit la requête en entité du domaine."""
        return ParameterDefinition(
            name=self.name, label=self.label, unit=self.unit, description=self.description,
            dimension_set_names=tuple(self.dimension_set_names), component_name=self.component_name,
            default_value=self.default_value,
        )

    @classmethod
    def from_domain(cls, parameter: ParameterDefinition) -> "ParameterSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(
            name=parameter.name, label=parameter.label, unit=parameter.unit, description=parameter.description,
            dimension_set_names=list(parameter.dimension_set_names), component_name=parameter.component_name,
            default_value=parameter.default_value,
        )


class OutputSchema(StrictModel):
    name: str
    label: str
    unit: str = ""
    description: str = ""
    dimension_set_names: list[str] = Field(default_factory=list)
    component_name: str | None = None

    def to_domain(self) -> OutputDefinition:
        """Convertit la requête en entité du domaine."""
        return OutputDefinition(
            name=self.name, label=self.label, unit=self.unit, description=self.description,
            dimension_set_names=tuple(self.dimension_set_names), component_name=self.component_name,
        )

    @classmethod
    def from_domain(cls, output: OutputDefinition) -> "OutputSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(
            name=output.name, label=output.label, unit=output.unit, description=output.description,
            dimension_set_names=list(output.dimension_set_names), component_name=output.component_name,
        )


# ---------------------------------------------------------------------- courbes personnalisées


class DimensionChoiceSchema(StrictModel):
    mode: str
    element: str | None = None

    def to_domain(self) -> DimensionChoice:
        return DimensionChoice(mode=self.mode, element=self.element)


class CurveAxisSchema(StrictModel):
    source_kind: str  # "set" | "parameter" | "output"
    source_name: str
    dimension_choices: list[DimensionChoiceSchema] = Field(default_factory=list)
    label: str = ""

    def to_domain(self) -> CurveAxisDefinition:
        return CurveAxisDefinition(
            source_kind=self.source_kind, source_name=self.source_name, label=self.label,
            dimension_choices=tuple(choice.to_domain() for choice in self.dimension_choices),
        )

    @classmethod
    def from_domain(cls, axis: CurveAxisDefinition) -> "CurveAxisSchema":
        return cls(
            source_kind=axis.source_kind, source_name=axis.source_name, label=axis.label,
            dimension_choices=[DimensionChoiceSchema(mode=c.mode, element=c.element) for c in axis.dimension_choices],
        )


class CurveSeriesSchema(StrictModel):
    quantity_kind: str  # "parameter" | "output"
    quantity_name: str
    dimension_choices: list[DimensionChoiceSchema] = Field(default_factory=list)
    label: str = ""
    chart_type: str | None = None
    value_axis: str = "left"

    def to_domain(self) -> CurveSeriesDefinition:
        return CurveSeriesDefinition(
            quantity_kind=self.quantity_kind, quantity_name=self.quantity_name, label=self.label,
            chart_type=self.chart_type, value_axis=self.value_axis,
            dimension_choices=tuple(choice.to_domain() for choice in self.dimension_choices),
        )

    @classmethod
    def from_domain(cls, series: CurveSeriesDefinition) -> "CurveSeriesSchema":
        return cls(
            quantity_kind=series.quantity_kind, quantity_name=series.quantity_name, label=series.label,
            chart_type=series.chart_type, value_axis=series.value_axis,
            dimension_choices=[DimensionChoiceSchema(mode=c.mode, element=c.element) for c in series.dimension_choices],
        )


class CurveSchema(StrictModel):
    """Courbe personnalisée : `curve_id` vide à la création (l'identifiant est généré)."""

    curve_id: str = ""
    label: str
    mode: str  # "xy" | "surface"
    chart_type: str
    x_axis: CurveAxisSchema
    y_axis: CurveAxisSchema | None = None
    series: list[CurveSeriesSchema]
    component_name: str | None = None
    description: str = ""

    def to_domain(self) -> CurveDefinition:
        return CurveDefinition(
            curve_id=self.curve_id, label=self.label, mode=self.mode, chart_type=self.chart_type,
            x_axis=self.x_axis.to_domain(), y_axis=self.y_axis.to_domain() if self.y_axis else None,
            series=tuple(series.to_domain() for series in self.series),
            component_name=self.component_name, description=self.description,
        )

    @classmethod
    def from_domain(cls, curve: CurveDefinition) -> "CurveSchema":
        return cls(
            curve_id=curve.curve_id, label=curve.label, mode=curve.mode, chart_type=curve.chart_type,
            x_axis=CurveAxisSchema.from_domain(curve.x_axis),
            y_axis=CurveAxisSchema.from_domain(curve.y_axis) if curve.y_axis else None,
            series=[CurveSeriesSchema.from_domain(series) for series in curve.series],
            component_name=curve.component_name, description=curve.description,
        )


class StudyOverviewSchema(BaseModel):
    sets: list[SetSchema]
    components: list[ComponentSchema]
    parameters: list[ParameterSchema]
    outputs: list[OutputSchema]
    curves: list[CurveSchema]

    @classmethod
    def from_domain(cls, overview: StudyOverview) -> "StudyOverviewSchema":
        """Convertit la vue d'ensemble du domaine en réponse."""
        return cls(
            sets=[SetSchema.from_domain(s) for s in overview.sets],
            components=[ComponentSchema.from_domain(c) for c in overview.components],
            parameters=[ParameterSchema.from_domain(p) for p in overview.parameters],
            outputs=[OutputSchema.from_domain(o) for o in overview.outputs],
            curves=[CurveSchema.from_domain(c) for c in overview.curves],
        )


# ---------------------------------------------------------------------- valeurs


class ValueEntrySchema(StrictModel):
    index: list[str]
    value: float


class ValuesPayloadSchema(StrictModel):
    entries: list[ValueEntrySchema]

    def to_domain(self) -> IndexedValues:
        """Convertit la liste d'entrées en dictionnaire indexé ; refuse les index en double."""
        from guimodgms.domain.errors import ValidationFailure

        values: IndexedValues = {}
        for entry in self.entries:
            index_tuple = tuple(entry.index)
            if index_tuple in values:
                raise ValidationFailure(f"Index en double : {entry.index}.")
            values[index_tuple] = entry.value
        return values


class ValuesResponseSchema(BaseModel):
    name: str
    dimension_set_names: list[str]
    entries: list[ValueEntrySchema]

    @classmethod
    def from_domain(cls, name: str, dimension_set_names: tuple[str, ...], values: IndexedValues) -> "ValuesResponseSchema":
        """Construit la réponse depuis des valeurs indexées."""
        return cls(
            name=name, dimension_set_names=list(dimension_set_names),
            entries=[ValueEntrySchema(index=list(index_tuple), value=value) for index_tuple, value in values.items()],
        )


class CsvImportSchema(StrictModel):
    csv_text: str


# ---------------------------------------------------------------------- calculs


class RunSettingsSchema(StrictModel):
    runner_kind: str = "demo"
    gams_executable_path: str = "gams"
    gdxdump_executable_path: str = "gdxdump"
    model_file_path: str = ""
    extra_gams_arguments: str = ""

    def to_domain(self) -> RunSettings:
        """Convertit la requête en entité du domaine."""
        return RunSettings(**self.model_dump())

    @classmethod
    def from_domain(cls, settings: RunSettings) -> "RunSettingsSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(**settings.__dict__)


class StartRunSchema(StrictModel):
    label: str = ""
    scenario_id: str | None = None  # calcul avec les valeurs de ce scénario (sinon : valeurs actuelles)


class RunSchema(BaseModel):
    run_id: str
    label: str
    status: str
    runner_kind: str
    created_at: datetime
    finished_at: datetime | None
    log_text: str
    error_message: str
    scenario_id: str | None = None
    scenario_label: str = ""

    @classmethod
    def from_domain(cls, run_record: RunRecord) -> "RunSchema":
        """Convertit un enregistrement de calcul en réponse."""
        return cls(
            run_id=run_record.run_id, label=run_record.label, status=run_record.status.value,
            runner_kind=run_record.runner_kind, created_at=run_record.created_at,
            finished_at=run_record.finished_at, log_text=run_record.log_text, error_message=run_record.error_message,
            scenario_id=run_record.scenario_id, scenario_label=run_record.scenario_label,
        )


class ModelInputPreviewSchema(BaseModel):
    text: str


# ---------------------------------------------------------------------- échange de composants (XML)


class ComponentFileSchema(StrictModel):
    """Contenu texte d'un fichier XML de composant, tel que lu par le navigateur."""

    xml_text: str = Field(max_length=50_000_000)


class ComponentImportSchema(StrictModel):
    """Demande d'import : le fichier et la politique à appliquer aux éléments déjà présents mais différents."""

    xml_text: str = Field(max_length=50_000_000)
    conflict_policy: ImportPolicy = ImportPolicy.KEEP_EXISTING


class ImportPreviewItemSchema(BaseModel):
    """Une ligne de l'aperçu d'import."""

    kind: str
    name: str
    label: str
    status: str
    detail: str


class ImportPreviewSchema(BaseModel):
    """Aperçu d'un import : rien n'est écrit tant que l'utilisateur n'a pas confirmé."""

    component_name: str
    component_label: str
    includes_values: bool
    items: list[ImportPreviewItemSchema]
    has_differences: bool
    blocking_errors: list[str]
    overwrite_blockers: list[str]

    @classmethod
    def from_domain(cls, preview: ComponentImportPreview) -> "ImportPreviewSchema":
        """Construit la réponse depuis l'aperçu du cas d'usage."""
        return cls(
            component_name=preview.component_name, component_label=preview.component_label,
            includes_values=preview.includes_values,
            items=[ImportPreviewItemSchema(kind=i.kind, name=i.name, label=i.label, status=i.status.value, detail=i.detail)
                   for i in preview.items],
            has_differences=preview.has_differences, blocking_errors=preview.blocking_errors,
            overwrite_blockers=preview.overwrite_blockers,
        )


class ItemReferenceSchema(BaseModel):
    """Référence à un élément traité par l'import."""

    kind: str
    name: str


class ImportResultSchema(BaseModel):
    """Bilan d'un import appliqué."""

    component_name: str
    created: list[ItemReferenceSchema]
    updated: list[ItemReferenceSchema]
    unchanged: list[ItemReferenceSchema]

    @classmethod
    def from_domain(cls, result: ComponentImportResult) -> "ImportResultSchema":
        """Construit la réponse depuis le bilan du cas d'usage."""
        def convert(references):
            """Convertit une liste de références du domaine."""
            return [ItemReferenceSchema(kind=r.kind, name=r.name) for r in references]
        return cls(component_name=result.component_name, created=convert(result.created),
                   updated=convert(result.updated), unchanged=convert(result.unchanged))


# ---------------------------------------------------------------------- fichiers GDX


class GdxFileSchema(StrictModel):
    """Contenu d'un fichier GDX (binaire) encodé en base64 par le navigateur."""

    gdx_base64: str = Field(max_length=400_000_000)


class NewComponentSchema(StrictModel):
    """Composant à créer pour accueillir des symboles importés."""

    name: str
    label: str
    parent_component_name: str | None = None


class SetChoiceSchema(StrictModel):
    """Ensemble du GDX à importer."""

    name: str
    is_time_axis: bool = False
    use_universe: bool = False
    dimension_set_names: list[str] | None = None


class SymbolChoiceSchema(StrictModel):
    """Paramètre ou variable du GDX à importer."""

    name: str
    role: str = "parameter"
    component_name: str | None = None
    dimension_set_names: list[str] | None = None


class GdxSelectionSchema(StrictModel):
    """Sélection faite par l'utilisateur dans le fichier GDX."""

    sets: list[SetChoiceSchema] = []
    symbols: list[SymbolChoiceSchema] = []
    new_components: list[NewComponentSchema] = []
    conflict_policy: ImportPolicy = ImportPolicy.KEEP_EXISTING
    include_set_elements: bool = False  # import de modèle : reprendre aussi les éléments des ensembles

    def to_domain(self) -> GdxImportSelection:
        """Convertit la requête en sélection du cas d'usage."""
        return GdxImportSelection(
            sets=[
                SetImportChoice(s.name, s.is_time_axis, s.use_universe,
                                tuple(s.dimension_set_names) if s.dimension_set_names is not None else None)
                for s in self.sets
            ],
            symbols=[
                SymbolImportChoice(s.name, s.role, s.component_name,
                                   tuple(s.dimension_set_names) if s.dimension_set_names is not None else None)
                for s in self.symbols
            ],
            new_components=[NewComponentRequest(c.name, c.label, c.parent_component_name) for c in self.new_components],
            conflict_policy=self.conflict_policy, include_set_elements=self.include_set_elements,
        )


class GdxPreviewRequestSchema(GdxFileSchema):
    """Demande d'aperçu : fichier + sélection."""

    selection: GdxSelectionSchema


class GdxModelImportRequestSchema(GdxPreviewRequestSchema):
    """Demande d'import de modèle (structure seulement)."""


class GdxDataSelectionSchema(StrictModel):
    """Ce qu'on charge dans le modèle déjà déclaré : ensembles (éléments) et symboles (valeurs)."""

    set_names: list[str] = []
    symbol_names: list[str] = []
    elements_policy: str = "merge"
    values_policy: str = "replace"

    def to_domain(self) -> GdxDataSelection:
        """Convertit la requête en sélection du cas d'usage."""
        return GdxDataSelection(
            set_names=list(self.set_names), symbol_names=list(self.symbol_names),
            elements_policy=self.elements_policy, values_policy=self.values_policy,
        )


class GdxDataPreviewRequestSchema(GdxFileSchema):
    """Demande d'aperçu d'un import de données."""

    selection: GdxDataSelectionSchema


class GdxDataImportRequestSchema(GdxDataPreviewRequestSchema):
    """Demande d'import de données : + nom du fichier (pour nommer le calcul qui porte les valeurs de sortie)."""

    file_name: str = "fichier.gdx"


class GdxSetInfoSchema(BaseModel):
    """Un ensemble du fichier."""

    name: str
    description: str
    parent_name: str
    element_count: int
    exists_in_study: bool
    dimension: int = 1
    domain_names: list[str] = []
    parent_problem: str | None = None


class GdxSymbolInfoSchema(BaseModel):
    """Un paramètre ou une variable du fichier."""

    name: str
    kind: str
    description: str
    domain_names: list[str]
    record_count: int
    suggested_role: str
    exists_in_study_as: str | None


class GdxUnsupportedSchema(BaseModel):
    """Un symbole que l'application ne sait pas importer."""

    name: str
    kind: str
    reason: str


class GdxInspectionSchema(BaseModel):
    """Contenu d'un fichier GDX."""

    sets: list[GdxSetInfoSchema]
    symbols: list[GdxSymbolInfoSchema]
    unsupported: list[GdxUnsupportedSchema]

    @classmethod
    def from_domain(cls, inspection: GdxInspection) -> "GdxInspectionSchema":
        """Construit la réponse depuis l'inspection du cas d'usage."""
        return cls(
            sets=[GdxSetInfoSchema(**{**vars(s), "domain_names": list(s.domain_names)}) for s in inspection.sets],
            symbols=[GdxSymbolInfoSchema(**{**vars(s), "domain_names": list(s.domain_names)}) for s in inspection.symbols],
            unsupported=[GdxUnsupportedSchema(**vars(u)) for u in inspection.unsupported],
        )


class GdxPreviewSchema(BaseModel):
    """Aperçu d'un import GDX."""

    items: list[ImportPreviewItemSchema]
    has_differences: bool
    blocking_errors: list[str]
    overwrite_blockers: list[str]

    @classmethod
    def from_domain(cls, preview) -> "GdxPreviewSchema":
        """Construit la réponse depuis l'aperçu du cas d'usage."""
        return cls(
            items=[ImportPreviewItemSchema(kind=i.kind, name=i.name, label=i.label, status=i.status.value, detail=i.detail)
                   for i in preview.items],
            has_differences=preview.has_differences, blocking_errors=preview.blocking_errors,
            overwrite_blockers=preview.overwrite_blockers,
        )


class GdxImportResultSchema(BaseModel):
    """Bilan d'un import GDX."""

    created: list[ItemReferenceSchema]
    updated: list[ItemReferenceSchema]
    unchanged: list[ItemReferenceSchema]
    run_id: str | None

    @classmethod
    def from_domain(cls, result: GdxImportResult) -> "GdxImportResultSchema":
        """Construit la réponse depuis le bilan du cas d'usage."""
        def convert(references):
            """Convertit une liste de références du domaine."""
            return [ItemReferenceSchema(kind=r.kind, name=r.name) for r in references]
        return cls(created=convert(result.result.created), updated=convert(result.result.updated),
                   unchanged=convert(result.result.unchanged), run_id=result.run_id)


class ProjectFileSchema(StrictModel):
    """Contenu texte (JSON) d'un fichier de projet, tel que lu par le navigateur."""

    project_text: str = Field(max_length=200_000_000)


class ProjectCountsSchema(BaseModel):
    """Nombre d'éléments de chaque sorte dans un projet."""

    sets: int
    components: int
    parameters: int
    outputs: int
    curves: int
    parameters_with_values: int
    runs: int
    scenarios: int

    @classmethod
    def from_domain(cls, counts: ProjectCounts) -> "ProjectCountsSchema":
        """Construit la réponse depuis le dénombrement du cas d'usage."""
        return cls(**counts.__dict__)


class ProjectPreviewSchema(BaseModel):
    """Aperçu d'un fichier de projet : son contenu, ce qui sera remplacé et les erreurs bloquantes."""

    file_counts: ProjectCountsSchema | None
    current_counts: ProjectCountsSchema
    exported_at: datetime | None
    blocking_errors: list[str]

    @classmethod
    def from_domain(cls, preview: ProjectImportPreview) -> "ProjectPreviewSchema":
        """Construit la réponse depuis l'aperçu du cas d'usage."""
        return cls(
            file_counts=ProjectCountsSchema.from_domain(preview.file_counts) if preview.file_counts else None,
            current_counts=ProjectCountsSchema.from_domain(preview.current_counts),
            exported_at=preview.exported_at, blocking_errors=preview.blocking_errors,
        )


# ---------------------------------------------------------------------- scénarios


class ScenarioCreateSchema(StrictModel):
    """Création d'un scénario à partir des valeurs actuelles."""

    label: str
    description: str = ""


class ScenarioUpdateSchema(StrictModel):
    """Renommage d'un scénario ; `capture_current` remplace ses valeurs par les valeurs actuelles."""

    label: str
    description: str = ""
    capture_current: bool = False


class ScenarioDuplicateSchema(StrictModel):
    """Copie d'un scénario sous un autre nom."""

    label: str


class ScenarioSchema(BaseModel):
    """Résumé d'un scénario (les valeurs elles-mêmes ne sont pas renvoyées)."""

    scenario_id: str
    label: str
    description: str
    created_at: datetime
    parameter_count: int
    value_count: int

    @classmethod
    def from_domain(cls, scenario: ScenarioDefinition) -> "ScenarioSchema":
        """Construit le résumé d'un scénario."""
        return cls(
            scenario_id=scenario.scenario_id, label=scenario.label, description=scenario.description,
            created_at=scenario.created_at, parameter_count=len(scenario.parameter_values),
            value_count=sum(len(values) for values in scenario.parameter_values.values()),
        )


class ScenarioApplyResultSchema(BaseModel):
    """Bilan de l'application d'un scénario."""

    applied_parameters: list[str]
    ignored_parameters: list[str]

    @classmethod
    def from_domain(cls, result: ScenarioApplyResult) -> "ScenarioApplyResultSchema":
        """Construit la réponse depuis le bilan du cas d'usage."""
        return cls(applied_parameters=result.applied_parameters, ignored_parameters=result.ignored_parameters)


class DifferenceExampleSchema(BaseModel):
    index: list[str]
    left_value: float | None
    right_value: float | None


class ParameterDifferenceSchema(BaseModel):
    """Différence de valeurs d'un paramètre entre deux scénarios."""

    parameter_name: str
    parameter_label: str
    changed_count: int
    added_count: int
    removed_count: int
    examples: list[DifferenceExampleSchema]

    @classmethod
    def from_domain(cls, difference: ParameterDifference) -> "ParameterDifferenceSchema":
        """Construit la réponse depuis la différence calculée."""
        return cls(
            parameter_name=difference.parameter_name, parameter_label=difference.parameter_label,
            changed_count=difference.changed_count, added_count=difference.added_count, removed_count=difference.removed_count,
            examples=[DifferenceExampleSchema(index=list(e.index), left_value=e.left_value, right_value=e.right_value) for e in difference.examples],
        )

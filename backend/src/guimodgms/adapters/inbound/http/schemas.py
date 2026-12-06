"""Schémas JSON de l'API HTTP (validation des requêtes et forme des réponses), avec conversion depuis/vers le domaine."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from guimodgms.application.use_cases.structure_use_cases import StudyOverview
from guimodgms.domain.entities import (
    ComponentDefinition,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    RunRecord,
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

    def to_domain(self) -> SetDefinition:
        """Convertit la requête en entité du domaine."""
        return SetDefinition(
            name=self.name, label=self.label, elements=tuple(self.elements),
            parent_set_name=self.parent_set_name, is_time_axis=self.is_time_axis, description=self.description,
        )

    @classmethod
    def from_domain(cls, set_definition: SetDefinition) -> "SetSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(
            name=set_definition.name, label=set_definition.label, elements=list(set_definition.elements),
            parent_set_name=set_definition.parent_set_name, is_time_axis=set_definition.is_time_axis,
            description=set_definition.description,
        )


# ---------------------------------------------------------------------- composants


class ComponentSchema(StrictModel):
    name: str
    label: str
    description: str = ""
    color: str = "#38BDF8"

    def to_domain(self) -> ComponentDefinition:
        """Convertit la requête en entité du domaine."""
        return ComponentDefinition(name=self.name, label=self.label, description=self.description, color=self.color)

    @classmethod
    def from_domain(cls, component: ComponentDefinition) -> "ComponentSchema":
        """Convertit une entité du domaine en réponse."""
        return cls(name=component.name, label=component.label, description=component.description, color=component.color)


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


class StudyOverviewSchema(BaseModel):
    sets: list[SetSchema]
    components: list[ComponentSchema]
    parameters: list[ParameterSchema]
    outputs: list[OutputSchema]

    @classmethod
    def from_domain(cls, overview: StudyOverview) -> "StudyOverviewSchema":
        """Convertit la vue d'ensemble du domaine en réponse."""
        return cls(
            sets=[SetSchema.from_domain(s) for s in overview.sets],
            components=[ComponentSchema.from_domain(c) for c in overview.components],
            parameters=[ParameterSchema.from_domain(p) for p in overview.parameters],
            outputs=[OutputSchema.from_domain(o) for o in overview.outputs],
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


class RunSchema(BaseModel):
    run_id: str
    label: str
    status: str
    runner_kind: str
    created_at: datetime
    finished_at: datetime | None
    log_text: str
    error_message: str

    @classmethod
    def from_domain(cls, run_record: RunRecord) -> "RunSchema":
        """Convertit un enregistrement de calcul en réponse."""
        return cls(
            run_id=run_record.run_id, label=run_record.label, status=run_record.status.value,
            runner_kind=run_record.runner_kind, created_at=run_record.created_at,
            finished_at=run_record.finished_at, log_text=run_record.log_text, error_message=run_record.error_message,
        )


class ModelInputPreviewSchema(BaseModel):
    text: str

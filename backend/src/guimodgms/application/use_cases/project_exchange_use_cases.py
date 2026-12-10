"""Cas d'usage : enregistrer tout le projet dans un fichier et le recharger.

Principes :
- l'export emporte la structure (ensembles, composants, paramètres, sorties, courbes), les valeurs saisies
  (facultatives) et, en option, l'historique des calculs terminés ; les réglages de calcul restent propres à la machine ;
- le chargement REMPLACE tout le projet courant : il se fait en deux temps (aperçu sans écriture, puis application) ;
- le fichier est entièrement validé AVANT la première écriture, puis écrit dans une seule transaction : un fichier
  invalide ne modifie jamais le projet en cours ;
- le chargement est refusé tant qu'un calcul est en cours.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from guimodgms.application.ports.project_serializer import ProjectSerializer
from guimodgms.application.ports.repositories import (
    ParameterValueRepository,
    ProjectRepository,
    RunRepository,
    ScenarioRepository,
    StructureRepository,
)
from guimodgms.domain.entities import ProjectContent, ProjectRun, RunStatus
from guimodgms.domain.errors import ConflictError, ValidationFailure
from guimodgms.domain.project_validation import validate_project_content


@dataclass(frozen=True)
class ProjectCounts:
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
    def of(cls, content: ProjectContent) -> "ProjectCounts":
        """Dénombre le contenu d'un projet."""
        return cls(
            sets=len(content.sets), components=len(content.components), parameters=len(content.parameters),
            outputs=len(content.outputs), curves=len(content.curves),
            parameters_with_values=sum(1 for values in content.parameter_values.values() if values),
            runs=len(content.runs), scenarios=len(content.scenarios),
        )


@dataclass(frozen=True)
class ProjectImportPreview:
    """Aperçu d'un fichier de projet : ce qu'il contient, ce qui sera remplacé, et ce qui empêche le chargement."""

    file_counts: ProjectCounts | None
    current_counts: ProjectCounts
    exported_at: datetime | None
    blocking_errors: list[str]


class ProjectExchangeUseCases:
    """Exporte le projet courant et charge un fichier de projet."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        run_repository: RunRepository,
        project_repository: ProjectRepository,
        scenario_repository: ScenarioRepository,
        serializer: ProjectSerializer,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._run_repository = run_repository
        self._project_repository = project_repository
        self._scenario_repository = scenario_repository
        self._serializer = serializer

    # ------------------------------------------------------------------ lecture du projet courant

    def collect_current_project(self, include_values: bool = True, include_runs: bool = False) -> ProjectContent:
        """Rassemble le projet courant. Les calculs en cours sont toujours exclus (leurs résultats n'existent pas encore)."""
        parameters = self._structure_repository.list_parameters()
        parameter_values = {}
        if include_values:
            for parameter in parameters:
                values = self._value_repository.get_parameter_values(parameter.name)
                if values:
                    parameter_values[parameter.name] = values
        project_runs: list[ProjectRun] = []
        if include_runs:
            for record in self._run_repository.list_runs():
                if record.status == RunStatus.RUNNING:
                    continue
                output_values = {}
                for output_name in self._run_repository.list_run_output_names(record.run_id):
                    values = self._run_repository.get_run_output_values(record.run_id, output_name)
                    if values is not None:
                        output_values[output_name] = values
                project_runs.append(ProjectRun(record=record, output_values=output_values))
        return ProjectContent(
            sets=self._structure_repository.list_sets(), components=self._structure_repository.list_components(),
            parameters=parameters, outputs=self._structure_repository.list_outputs(),
            curves=self._structure_repository.list_curves(), parameter_values=parameter_values, runs=project_runs,
            scenarios=self._scenario_repository.list_scenarios() if include_values else [],
            exported_at=datetime.now(),
        )

    # ------------------------------------------------------------------ export

    def export_project(self, include_values: bool = True, include_runs: bool = False) -> str:
        """Produit le texte du fichier de projet."""
        return self._serializer.to_text(self.collect_current_project(include_values, include_runs))

    # ------------------------------------------------------------------ import

    def preview_import(self, project_text: str) -> ProjectImportPreview:
        """Analyse un fichier de projet sans rien écrire. Un fichier invalide donne des erreurs bloquantes, pas une exception."""
        current_counts = ProjectCounts.of(self.collect_current_project(include_values=True, include_runs=True))
        blocking_errors: list[str] = []
        content: ProjectContent | None = None
        try:
            content = self._parse_and_validate(project_text)
        except ValidationFailure as failure:
            blocking_errors.append(str(failure))
        if self._has_running_run():
            blocking_errors.append("Un calcul est en cours : attendez sa fin avant de charger un projet.")
        return ProjectImportPreview(
            file_counts=ProjectCounts.of(content) if content else None, current_counts=current_counts,
            exported_at=content.exported_at if content else None, blocking_errors=blocking_errors,
        )

    def import_project(self, project_text: str) -> ProjectCounts:
        """Charge un fichier de projet en remplaçant tout le projet courant (tout ou rien)."""
        content = self._parse_and_validate(project_text)
        if self._has_running_run():
            raise ConflictError("Un calcul est en cours : attendez sa fin avant de charger un projet.")
        self._project_repository.replace_project(content)
        return ProjectCounts.of(content)

    # ------------------------------------------------------------------ outils internes

    def _parse_and_validate(self, project_text: str) -> ProjectContent:
        """Lit le texte puis vérifie la cohérence complète du projet ; lève `ValidationFailure` sinon."""
        content = self._serializer.from_text(project_text)
        validate_project_content(content)
        return content

    def _has_running_run(self) -> bool:
        """Vrai si au moins un calcul est en cours d'exécution."""
        return any(record.status == RunStatus.RUNNING for record in self._run_repository.list_runs())

"""Cas d'usage : lancer un calcul, suivre son avancement, consulter ses résultats et les réglages."""

from __future__ import annotations

import traceback
import uuid
from collections.abc import Mapping
from concurrent.futures import Executor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from guimodgms.application.ports.optimization_runner import ModelInputRenderer, OptimizationRunner
from guimodgms.application.ports.repositories import (
    ParameterValueRepository,
    RunRepository,
    SettingsRepository,
    StructureRepository,
)
from guimodgms.application.snapshot import build_study_snapshot
from guimodgms.application.use_cases.scenario_use_cases import ScenarioUseCases
from guimodgms.domain.entities import (
    IndexedValues,
    OutputDefinition,
    RunRecord,
    RunSettings,
    RunStatus,
)
from guimodgms.domain.errors import EntityNotFoundError, OptimizationFailedError, ValidationFailure


class RunUseCases:
    """Orchestration des calculs : l'exécution a lieu en arrière-plan pour ne pas bloquer l'interface."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        run_repository: RunRepository,
        settings_repository: SettingsRepository,
        runners_by_kind: Mapping[str, OptimizationRunner],
        model_input_renderer: ModelInputRenderer,
        background_executor: Executor,
        runs_directory: Path,
        scenario_use_cases: ScenarioUseCases,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._run_repository = run_repository
        self._settings_repository = settings_repository
        self._runners_by_kind = runners_by_kind
        self._model_input_renderer = model_input_renderer
        self._background_executor = background_executor
        self._runs_directory = runs_directory
        self._scenario_use_cases = scenario_use_cases

    # ------------------------------------------------------------------ réglages

    def get_run_settings(self) -> RunSettings:
        """Renvoie les réglages d'exécution courants."""
        return self._settings_repository.load_run_settings()

    def update_run_settings(self, settings: RunSettings) -> RunSettings:
        """Enregistre de nouveaux réglages après avoir vérifié que le type d'exécution existe."""
        if settings.runner_kind not in self._runners_by_kind:
            raise ValidationFailure(
                f"Type d'exécution inconnu « {settings.runner_kind} » (choix : {', '.join(self._runners_by_kind)})."
            )
        self._settings_repository.save_run_settings(settings)
        return settings

    # ------------------------------------------------------------------ calculs

    def preview_model_input(self) -> str:
        """Renvoie le texte du fichier d'entrée GAMS qui serait généré maintenant (aucun calcul n'est lancé)."""
        snapshot = build_study_snapshot(self._structure_repository, self._value_repository)
        return self._model_input_renderer.render(snapshot)

    def start_run(self, label: str, scenario_id: str | None = None) -> RunRecord:
        """Crée l'enregistrement d'un calcul « en cours » et le soumet à l'exécution en arrière-plan.

        Avec `scenario_id`, le calcul utilise les valeurs de ce scénario (les valeurs actuelles ne sont pas modifiées).
        """
        settings = self._settings_repository.load_run_settings()
        if settings.runner_kind not in self._runners_by_kind:
            raise ValidationFailure(f"Type d'exécution inconnu « {settings.runner_kind} ».")
        scenario, scenario_values = (None, None)
        if scenario_id:
            scenario, scenario_values = self._scenario_use_cases.load_validated_values(scenario_id)
        default_label = scenario.label if scenario else f"Calcul du {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        run_record = RunRecord(
            run_id=uuid.uuid4().hex[:12],
            label=label.strip() or default_label,
            scenario_id=scenario.scenario_id if scenario else None,
            scenario_label=scenario.label if scenario else "",
            status=RunStatus.RUNNING,
            runner_kind=settings.runner_kind,
            created_at=datetime.now(timezone.utc),
        )
        self._run_repository.save_run(run_record)
        # On fige l'étude MAINTENANT : modifier un paramètre pendant le calcul ne doit pas le perturber.
        snapshot = build_study_snapshot(self._structure_repository, self._value_repository, scenario_values)
        self._background_executor.submit(self._execute_run, run_record, settings, snapshot)
        return run_record

    def list_runs(self) -> list[RunRecord]:
        """Renvoie l'historique des calculs, du plus récent au plus ancien."""
        return sorted(self._run_repository.list_runs(), key=lambda run: run.created_at, reverse=True)

    def get_run(self, run_id: str) -> RunRecord:
        """Renvoie un calcul ou lève `EntityNotFoundError`."""
        run_record = self._run_repository.get_run(run_id)
        if run_record is None:
            raise EntityNotFoundError(f"Calcul « {run_id} » introuvable.")
        return run_record

    def delete_run(self, run_id: str) -> None:
        """Supprime un calcul et ses résultats."""
        self.get_run(run_id)
        self._run_repository.delete_run(run_id)

    def get_run_output_values(self, run_id: str, output_name: str) -> tuple[OutputDefinition | None, IndexedValues]:
        """Renvoie la définition (si elle existe encore) et les valeurs d'une sortie pour un calcul donné."""
        self.get_run(run_id)
        values = self._run_repository.get_run_output_values(run_id, output_name)
        if values is None:
            raise EntityNotFoundError(f"Sortie « {output_name} » absente du calcul « {run_id} ».")
        return self._structure_repository.get_output(output_name), values

    def list_run_output_names(self, run_id: str) -> list[str]:
        """Renvoie les noms des sorties disponibles pour un calcul."""
        self.get_run(run_id)
        return self._run_repository.list_run_output_names(run_id)

    # ------------------------------------------------------------------ exécution en arrière-plan

    def _execute_run(self, run_record: RunRecord, settings: RunSettings, snapshot) -> None:
        """Exécute le calcul, enregistre les sorties et met à jour le statut (réussite ou échec)."""
        working_directory = self._runs_directory / run_record.run_id
        try:
            working_directory.mkdir(parents=True, exist_ok=True)
            runner_result = self._runners_by_kind[settings.runner_kind].run(snapshot, settings, working_directory)
            for output_name, values in runner_result.output_values_by_name.items():
                self._run_repository.save_run_output_values(run_record.run_id, output_name, values)
            finished_record = replace(
                run_record,
                status=RunStatus.SUCCEEDED,
                finished_at=datetime.now(timezone.utc),
                log_text=runner_result.log_text,
            )
        except OptimizationFailedError as error:
            finished_record = replace(
                run_record,
                status=RunStatus.FAILED,
                finished_at=datetime.now(timezone.utc),
                log_text=error.log_text,
                error_message=str(error),
            )
        except Exception as error:  # noqa: BLE001 - toute erreur inattendue doit finir en échec visible
            finished_record = replace(
                run_record,
                status=RunStatus.FAILED,
                finished_at=datetime.now(timezone.utc),
                log_text=traceback.format_exc(),
                error_message=f"Erreur inattendue : {error}",
            )
        self._run_repository.save_run(finished_record)

"""Exécute le modèle GAMS existant en ligne de commande et relit ses résultats.

Contrat avec le modèle .gms (à ajouter une fois dans le modèle existant) :

    $if not set interface_data     $abort "interface_data non défini"
    $include "%interface_data%"          * ensembles et paramètres générés par l'interface
    ... modèle existant ...
    execute_unload "%interface_results%", sortie1, sortie2;   * sorties déclarées dans l'interface

Les sorties sont relues avec l'outil `gdxdump` fourni avec GAMS (format CSV).
Pour une variable, la colonne « Level » est lue ; pour un paramètre, la colonne « Val ».
"""

from __future__ import annotations

import csv
import io
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path

from guimodgms.application.ports.optimization_runner import ModelInputRenderer, RunnerResult
from guimodgms.domain.entities import IndexedValues, OutputDefinition, RunSettings, StudySnapshot
from guimodgms.domain.errors import OptimizationFailedError

INPUT_FILE_NAME = "interface_data.inc"
RESULTS_FILE_NAME = "interface_results.gdx"
LISTING_FILE_NAME = "model.lst"
LOG_TAIL_CHARACTER_LIMIT = 20_000


def parse_gdxdump_csv(csv_text: str, number_of_dimensions: int) -> IndexedValues:
    """Lit la sortie CSV de `gdxdump` : les N premières colonnes sont les index, puis la valeur.

    La colonne de valeur est « Val » (paramètre) ou « Level » (variable) ; à défaut, la colonne suivant les index.
    """
    rows = list(csv.reader(io.StringIO(csv_text)))
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return {}
    header = [cell.strip().lower() for cell in rows[0]]
    if "val" in header:
        value_column_index = header.index("val")
    elif "level" in header:
        value_column_index = header.index("level")
    else:
        value_column_index = number_of_dimensions
    parsed_values: IndexedValues = {}
    for row in rows[1:]:
        index_tuple = tuple(cell.strip() for cell in row[:number_of_dimensions])
        parsed_values[index_tuple] = float(row[value_column_index])
    return parsed_values


class GamsCommandLineRunner:
    """Implémente le port `OptimizationRunner` en lançant le vrai GAMS."""

    def __init__(
        self,
        input_renderer: ModelInputRenderer,
        process_launcher: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    ) -> None:
        # `process_launcher` est injectable pour pouvoir tester sans GAMS installé.
        self._input_renderer = input_renderer
        self._process_launcher = process_launcher

    def run(self, snapshot: StudySnapshot, settings: RunSettings, working_directory: Path) -> RunnerResult:
        """Écrit le fichier d'entrée, lance GAMS, puis relit chaque sortie déclarée."""
        model_file = Path(settings.model_file_path).expanduser()
        if not settings.model_file_path or not model_file.is_file():
            raise OptimizationFailedError(f"Fichier modèle .gms introuvable : « {settings.model_file_path} ».")

        input_file = working_directory / INPUT_FILE_NAME
        results_file = working_directory / RESULTS_FILE_NAME
        input_file.write_text(self._input_renderer.render(snapshot), encoding="utf-8")

        gams_command = [
            settings.gams_executable_path,
            str(model_file.resolve()),
            f"curdir={working_directory.resolve()}",
            f"o={working_directory.resolve() / LISTING_FILE_NAME}",
            "lo=3",
            f"--interface_data={input_file.resolve()}",
            f"--interface_results={results_file.resolve()}",
            *shlex.split(settings.extra_gams_arguments),
        ]
        gams_process = self._launch(gams_command, working_directory, "GAMS")
        log_text = (gams_process.stdout or "") + (gams_process.stderr or "")
        if gams_process.returncode != 0:
            raise OptimizationFailedError(
                f"GAMS a échoué (code {gams_process.returncode}). Consultez le journal.", log_text[-LOG_TAIL_CHARACTER_LIMIT:]
            )
        if not results_file.is_file():
            raise OptimizationFailedError(
                "GAMS s'est terminé sans produire le fichier de résultats. Le modèle doit contenir "
                '`execute_unload "%interface_results%", ...;`.',
                log_text[-LOG_TAIL_CHARACTER_LIMIT:],
            )

        output_values_by_name: dict[str, IndexedValues] = {}
        for output in snapshot.outputs:
            output_values_by_name[output.name] = self._read_output(output, settings, results_file, working_directory)
        return RunnerResult(output_values_by_name=output_values_by_name, log_text=log_text[-LOG_TAIL_CHARACTER_LIMIT:])

    def _read_output(
        self, output: OutputDefinition, settings: RunSettings, results_file: Path, working_directory: Path
    ) -> IndexedValues:
        """Relit une sortie du fichier GDX via `gdxdump ... format=csv`."""
        dump_command = [settings.gdxdump_executable_path, str(results_file), f"symb={output.name}", "format=csv"]
        dump_process = self._launch(dump_command, working_directory, "gdxdump")
        if dump_process.returncode != 0:
            raise OptimizationFailedError(
                f"Lecture de la sortie « {output.name} » impossible : {dump_process.stderr or dump_process.stdout}"
            )
        return parse_gdxdump_csv(dump_process.stdout, len(output.dimension_set_names))

    def _launch(self, command: list[str], working_directory: Path, tool_name: str) -> subprocess.CompletedProcess:
        """Lance un programme externe et traduit l'absence de l'exécutable en erreur lisible."""
        try:
            return self._process_launcher(
                command, cwd=working_directory, capture_output=True, text=True, check=False
            )
        except FileNotFoundError as error:
            raise OptimizationFailedError(
                f"Exécutable {tool_name} introuvable : « {command[0]} ». Vérifiez les réglages d'exécution."
            ) from error

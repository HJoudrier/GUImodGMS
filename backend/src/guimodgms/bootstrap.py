"""Racine de composition : c'est le SEUL endroit qui connaît à la fois les cas d'usage et les adaptateurs concrets."""

from __future__ import annotations

from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from guimodgms.adapters.outbound.demo.demo_dispatch_runner import DemoDispatchRunner
from guimodgms.adapters.outbound.gams.gams_command_line_runner import GamsCommandLineRunner
from guimodgms.adapters.outbound.gams.gams_input_renderer import GamsIncludeFileRenderer
from guimodgms.adapters.outbound.gdx.gams_transfer_gdx_gateway import GamsTransferGdxGateway
from guimodgms.adapters.outbound.persistence.sqlite_repository import SqliteRepository
from guimodgms.adapters.outbound.project_file.json_project_serializer import JsonProjectSerializer
from guimodgms.adapters.outbound.xml.xml_component_package_serializer import XmlComponentPackageSerializer
from guimodgms.application.ports.gdx_file_gateway import GdxFileGateway
from guimodgms.application.use_cases.component_exchange_use_cases import ComponentExchangeUseCases
from guimodgms.application.use_cases.gdx_exchange_use_cases import GdxExchangeUseCases
from guimodgms.application.use_cases.project_exchange_use_cases import ProjectExchangeUseCases
from guimodgms.application.use_cases.scenario_use_cases import ScenarioUseCases
from guimodgms.application.use_cases.study_fragment_importer import StudyFragmentImporter
from guimodgms.application.use_cases.parameter_value_use_cases import ParameterValueUseCases
from guimodgms.application.use_cases.run_use_cases import RunUseCases
from guimodgms.application.use_cases.structure_use_cases import StructureUseCases


@dataclass(frozen=True)
class ApplicationContainer:
    """Regroupe les cas d'usage prêts à l'emploi, que les adaptateurs entrants (HTTP) consomment."""

    structure_use_cases: StructureUseCases
    parameter_value_use_cases: ParameterValueUseCases
    run_use_cases: RunUseCases
    component_exchange_use_cases: ComponentExchangeUseCases
    gdx_exchange_use_cases: GdxExchangeUseCases
    project_exchange_use_cases: ProjectExchangeUseCases
    scenario_use_cases: ScenarioUseCases


def build_application_container(
    data_directory: Path, background_executor: Executor | None = None, gdx_gateway: GdxFileGateway | None = None
) -> ApplicationContainer:
    """Assemble dépôts, exécuteurs de calcul et cas d'usage.

    `data_directory` contient la base SQLite (`study.sqlite3`) et un dossier par calcul (`runs/<id>`).
    `background_executor` et `gdx_gateway` sont remplaçables (les tests utilisent un exécuteur synchrone et un GDX simulé).
    """
    repository = SqliteRepository(data_directory / "study.sqlite3")
    input_renderer = GamsIncludeFileRenderer()
    structure_use_cases = StructureUseCases(repository, repository)
    parameter_value_use_cases = ParameterValueUseCases(repository, repository)
    scenario_use_cases = ScenarioUseCases(repository, repository, repository)
    fragment_importer = StudyFragmentImporter(repository, repository, structure_use_cases, parameter_value_use_cases)
    return ApplicationContainer(
        structure_use_cases=structure_use_cases,
        parameter_value_use_cases=parameter_value_use_cases,
        gdx_exchange_use_cases=GdxExchangeUseCases(
            structure_repository=repository,
            value_repository=repository,
            run_repository=repository,
            importer=fragment_importer,
            gdx_gateway=gdx_gateway or GamsTransferGdxGateway(lambda: repository.load_run_settings().gams_executable_path),
        ),
        component_exchange_use_cases=ComponentExchangeUseCases(
            structure_repository=repository,
            value_repository=repository,
            importer=fragment_importer,
            serializer=XmlComponentPackageSerializer(),
        ),
        project_exchange_use_cases=ProjectExchangeUseCases(
            structure_repository=repository,
            value_repository=repository,
            run_repository=repository,
            project_repository=repository,
            scenario_repository=repository,
            serializer=JsonProjectSerializer(),
        ),
        scenario_use_cases=scenario_use_cases,
        run_use_cases=RunUseCases(
            structure_repository=repository,
            value_repository=repository,
            run_repository=repository,
            settings_repository=repository,
            runners_by_kind={
                "demo": DemoDispatchRunner(),
                "gams_cli": GamsCommandLineRunner(input_renderer),
            },
            model_input_renderer=input_renderer,
            background_executor=background_executor or ThreadPoolExecutor(max_workers=1),
            runs_directory=data_directory / "runs",
            scenario_use_cases=scenario_use_cases,
        ),
    )

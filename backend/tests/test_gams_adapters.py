"""Tests des adaptateurs GAMS (sans GAMS installé : le lancement de processus est simulé)."""

import subprocess

import pytest

from guimodgms.adapters.outbound.gams.gams_command_line_runner import GamsCommandLineRunner, parse_gdxdump_csv
from guimodgms.adapters.outbound.gams.gams_input_renderer import GamsIncludeFileRenderer
from guimodgms.domain.entities import (
    OutputDefinition,
    ParameterDefinition,
    RunSettings,
    SetDefinition,
    StudySnapshot,
)
from guimodgms.domain.errors import OptimizationFailedError


def build_snapshot() -> StudySnapshot:
    """Petite étude : un ensemble parent, un sous-ensemble, un scalaire et un paramètre indexé."""
    return StudySnapshot(
        sets=[
            SetDefinition("batteries", "Batteries", ("b1",), parent_set_name="units"),
            SetDefinition("units", "Unités", ("b1", "b2")),
        ],
        parameters=[
            ParameterDefinition("eta", "Rendement"),
            ParameterDefinition("pmax", "Puissance", dimension_set_names=("batteries",)),
        ],
        outputs=[OutputDefinition("soc", "SoC", dimension_set_names=("batteries",))],
        parameter_values={"eta": {(): 0.95}, "pmax": {("b1",): 50.0}},
    )


def test_renderer_declares_parent_before_subset_and_writes_values():
    text = GamsIncludeFileRenderer().render(build_snapshot())
    assert text.index("Set units") < text.index("Set batteries(units)")
    assert "Scalar eta 'Rendement' / 0.95 /;" in text
    assert "Parameter pmax(batteries) 'Puissance' /" in text
    assert "'b1' 50" in text
    assert text.startswith("*") and "$onEmpty" in text


def test_scalar_without_value_is_flagged_in_the_generated_file():
    snapshot = build_snapshot()
    snapshot.parameter_values["eta"] = {}
    assert "ATTENTION" in GamsIncludeFileRenderer().render(snapshot)


def test_parse_gdxdump_csv_for_parameters_variables_and_scalars():
    assert parse_gdxdump_csv('"b","t","Val"\n"b1","t1",3.5\n', 2) == {("b1", "t1"): 3.5}
    assert parse_gdxdump_csv('"t","Level","Marginal"\n"t1",2,0\n', 1) == {("t1",): 2.0}
    assert parse_gdxdump_csv('"Val"\n7\n', 0) == {(): 7.0}


def make_fake_launcher(created_results_file: bool, gams_return_code: int = 0):
    """Simule `gams` (crée ou non le GDX) et `gdxdump` (renvoie un CSV fixe)."""

    def fake_launcher(command, cwd, capture_output, text, check):
        if "gdxdump" in command[0]:
            return subprocess.CompletedProcess(command, 0, stdout='"b","Val"\n"b1",42\n', stderr="")
        for argument in command:
            if argument.startswith("--interface_results=") and created_results_file:
                open(argument.split("=", 1)[1], "w").close()
        return subprocess.CompletedProcess(command, gams_return_code, stdout="GAMS log", stderr="")

    return fake_launcher


def test_runner_reads_outputs_through_gdxdump(tmp_path):
    model_file = tmp_path / "model.gms"
    model_file.write_text("* modèle")
    working_directory = tmp_path / "run"
    working_directory.mkdir()
    settings = RunSettings(runner_kind="gams_cli", model_file_path=str(model_file), gdxdump_executable_path="gdxdump")
    runner = GamsCommandLineRunner(GamsIncludeFileRenderer(), make_fake_launcher(True))
    result = runner.run(build_snapshot(), settings, working_directory)
    assert result.output_values_by_name["soc"] == {("b1",): 42.0}
    assert (working_directory / "interface_data.inc").read_text().startswith("*")


def test_runner_reports_missing_model_missing_results_and_gams_failure(tmp_path):
    model_file = tmp_path / "model.gms"
    model_file.write_text("*")
    settings = RunSettings(runner_kind="gams_cli", model_file_path=str(model_file))
    with pytest.raises(OptimizationFailedError, match="introuvable"):
        GamsCommandLineRunner(GamsIncludeFileRenderer(), make_fake_launcher(True)).run(
            build_snapshot(), RunSettings(model_file_path=str(tmp_path / "absent.gms")), tmp_path
        )
    with pytest.raises(OptimizationFailedError, match="fichier de résultats"):
        GamsCommandLineRunner(GamsIncludeFileRenderer(), make_fake_launcher(False)).run(build_snapshot(), settings, tmp_path)
    with pytest.raises(OptimizationFailedError, match="code 2"):
        GamsCommandLineRunner(GamsIncludeFileRenderer(), make_fake_launcher(True, 2)).run(build_snapshot(), settings, tmp_path)


def test_renderer_writes_multidimensional_sets_after_their_dimension_sets():
    snapshot = StudySnapshot(sets=[
        SetDefinition("link", "Lien", (), dimension_set_names=("units", "t"), tuples=(("b1", "t1"), ("b2", "t2"))),
        SetDefinition("t", "Temps", ("t1", "t2")),
        SetDefinition("units", "Unités", ("b1", "b2")),
    ])
    text = GamsIncludeFileRenderer().render(snapshot)
    assert text.index("Set units") < text.index("Set link(units,t)") and text.index("Set t ") < text.index("Set link(units,t)")
    assert "'b1'.'t1'" in text.replace(" ", "") or "b1.t1" in text.replace("'", "").replace(" ", "")

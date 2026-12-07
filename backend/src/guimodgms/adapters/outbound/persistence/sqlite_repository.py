"""Adaptateur de persistance SQLite : implémente tous les ports de stockage dans un seul fichier de base.

Une connexion est ouverte par opération : cela rend le dépôt utilisable depuis plusieurs threads
(l'interface web et le calcul en arrière-plan) sans partager de connexion.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from guimodgms.domain.entities import (
    ComponentDefinition,
    CurveAxisDefinition,
    CurveDefinition,
    CurveSeriesDefinition,
    DimensionChoice,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    ProjectContent,
    RunRecord,
    RunSettings,
    RunStatus,
    ScenarioDefinition,
    SetDefinition,
)

DATABASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS sets (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    parent_set_name TEXT, is_time_axis INTEGER NOT NULL DEFAULT 0, elements_json TEXT NOT NULL,
    dimension_set_names_json TEXT NOT NULL DEFAULT '[]', tuples_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS components (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', color TEXT NOT NULL,
    parent_component_name TEXT
);
CREATE TABLE IF NOT EXISTS parameters (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, unit TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
    dimension_set_names_json TEXT NOT NULL, component_name TEXT, default_value REAL
);
CREATE TABLE IF NOT EXISTS parameter_values (
    parameter_name TEXT PRIMARY KEY, entries_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outputs (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, unit TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
    dimension_set_names_json TEXT NOT NULL, component_name TEXT
);
CREATE TABLE IF NOT EXISTS curves (
    curve_id TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', component_name TEXT,
    definition_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL, runner_kind TEXT NOT NULL,
    created_at TEXT NOT NULL, finished_at TEXT, log_text TEXT NOT NULL DEFAULT '', error_message TEXT NOT NULL DEFAULT '',
    scenario_id TEXT, scenario_label TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, values_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run_output_values (
    run_id TEXT NOT NULL, output_name TEXT NOT NULL, entries_json TEXT NOT NULL,
    PRIMARY KEY (run_id, output_name)
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
"""


def encode_indexed_values(values: IndexedValues) -> str:
    """Sérialise des valeurs indexées en JSON compact : {"keys": [[...]], "values": [...]}."""
    return json.dumps({"keys": [list(key) for key in values], "values": list(values.values())}, separators=(",", ":"))


def decode_indexed_values(entries_json: str) -> IndexedValues:
    """Désérialise le JSON produit par `encode_indexed_values`."""
    decoded = json.loads(entries_json)
    return {tuple(key): float(value) for key, value in zip(decoded["keys"], decoded["values"])}


def encode_scenario_values(parameter_values: dict[str, IndexedValues]) -> str:
    """Valeurs d'un scénario (nom de paramètre -> valeurs indexées) en JSON compact."""
    return json.dumps(
        {name: {"keys": [list(key) for key in values], "values": list(values.values())} for name, values in parameter_values.items()},
        separators=(",", ":"),
    )


def decode_scenario_values(values_json: str) -> dict[str, IndexedValues]:
    """Désérialise le JSON produit par `encode_scenario_values`."""
    return {
        name: {tuple(key): float(value) for key, value in zip(block["keys"], block["values"])}
        for name, block in json.loads(values_json).items()
    }


def _choices_to_json(choices: tuple[DimensionChoice, ...]) -> list[dict]:
    """Traitements de dimensions -> liste JSON."""
    return [{"mode": choice.mode, "element": choice.element} for choice in choices]


def _choices_from_json(items: list[dict]) -> tuple[DimensionChoice, ...]:
    """Liste JSON -> traitements de dimensions."""
    return tuple(DimensionChoice(mode=item["mode"], element=item.get("element")) for item in items)


def _axis_to_json(axis: CurveAxisDefinition | None) -> dict | None:
    """Axe de courbe -> dictionnaire JSON (None si absent)."""
    if axis is None:
        return None
    return {"source_kind": axis.source_kind, "source_name": axis.source_name, "label": axis.label,
            "dimension_choices": _choices_to_json(axis.dimension_choices)}


def _axis_from_json(item: dict | None) -> CurveAxisDefinition | None:
    """Dictionnaire JSON -> axe de courbe."""
    if item is None:
        return None
    return CurveAxisDefinition(source_kind=item["source_kind"], source_name=item["source_name"], label=item.get("label", ""),
                               dimension_choices=_choices_from_json(item.get("dimension_choices", [])))


def encode_curve_definition(curve: CurveDefinition) -> str:
    """Partie « détaillée » d'une courbe (modes, axes, séries) sérialisée en JSON ; le reste a ses propres colonnes."""
    return json.dumps({
        "mode": curve.mode, "chart_type": curve.chart_type,
        "x_axis": _axis_to_json(curve.x_axis), "y_axis": _axis_to_json(curve.y_axis),
        "series": [{
            "quantity_kind": series.quantity_kind, "quantity_name": series.quantity_name, "label": series.label,
            "chart_type": series.chart_type, "value_axis": series.value_axis,
            "dimension_choices": _choices_to_json(series.dimension_choices),
        } for series in curve.series],
    })


class SqliteRepository:
    """Implémente StructureRepository, ParameterValueRepository, RunRepository et SettingsRepository."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(DATABASE_SCHEMA)
            # Migration : les bases créées avant les sous-composants n'ont pas la colonne du composant parent.
            component_columns = {row["name"] for row in connection.execute("PRAGMA table_info(components)")}
            set_columns = {row["name"] for row in connection.execute("PRAGMA table_info(sets)")}
            for column_name in ("dimension_set_names_json", "tuples_json"):  # ensembles multidimensionnels
                if column_name not in set_columns:
                    connection.execute(f"ALTER TABLE sets ADD COLUMN {column_name} TEXT NOT NULL DEFAULT '[]'")
            run_columns = {row["name"] for row in connection.execute("PRAGMA table_info(runs)")}
            if "scenario_id" not in run_columns:  # calculs créés avant les scénarios
                connection.execute("ALTER TABLE runs ADD COLUMN scenario_id TEXT")
            if "scenario_label" not in run_columns:
                connection.execute("ALTER TABLE runs ADD COLUMN scenario_label TEXT NOT NULL DEFAULT ''")
            if "parent_component_name" not in component_columns:
                connection.execute("ALTER TABLE components ADD COLUMN parent_component_name TEXT")

    def _connect(self) -> sqlite3.Connection:
        """Ouvre une connexion neuve (dictionnaire de lignes, clés étrangères non utilisées volontairement)."""
        connection = sqlite3.connect(self._database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _execute(self, sql: str, parameters: tuple = ()) -> None:
        """Exécute une écriture et la valide."""
        with closing(self._connect()) as connection, connection:
            connection.execute(sql, parameters)

    def _fetch_all(self, sql: str, parameters: tuple = ()) -> list[sqlite3.Row]:
        """Exécute une lecture et renvoie toutes les lignes."""
        with closing(self._connect()) as connection:
            return connection.execute(sql, parameters).fetchall()

    # ------------------------------------------------------------------ ensembles

    @staticmethod
    def _row_to_set(row: sqlite3.Row) -> SetDefinition:
        """Convertit une ligne SQL en `SetDefinition`."""
        return SetDefinition(
            name=row["name"], label=row["label"], description=row["description"],
            parent_set_name=row["parent_set_name"], is_time_axis=bool(row["is_time_axis"]),
            elements=tuple(json.loads(row["elements_json"])),
            dimension_set_names=tuple(json.loads(row["dimension_set_names_json"])),
            tuples=tuple(tuple(member) for member in json.loads(row["tuples_json"])),
        )

    def list_sets(self) -> list[SetDefinition]:
        return [self._row_to_set(row) for row in self._fetch_all("SELECT * FROM sets ORDER BY rowid")]

    def get_set(self, set_name: str) -> SetDefinition | None:
        rows = self._fetch_all("SELECT * FROM sets WHERE name = ?", (set_name,))
        return self._row_to_set(rows[0]) if rows else None

    def save_set(self, set_definition: SetDefinition) -> None:
        self._execute(
            """INSERT INTO sets (name, label, description, parent_set_name, is_time_axis, elements_json,
                                 dimension_set_names_json, tuples_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET label=excluded.label, description=excluded.description,
               parent_set_name=excluded.parent_set_name, is_time_axis=excluded.is_time_axis,
               elements_json=excluded.elements_json, dimension_set_names_json=excluded.dimension_set_names_json,
               tuples_json=excluded.tuples_json""",
            (set_definition.name, set_definition.label, set_definition.description,
             set_definition.parent_set_name, int(set_definition.is_time_axis),
             json.dumps(list(set_definition.elements)), json.dumps(list(set_definition.dimension_set_names)),
             json.dumps([list(member) for member in set_definition.tuples])),
        )

    def delete_set(self, set_name: str) -> None:
        self._execute("DELETE FROM sets WHERE name = ?", (set_name,))

    # ------------------------------------------------------------------ composants

    @staticmethod
    def _row_to_component(row: sqlite3.Row) -> ComponentDefinition:
        """Convertit une ligne SQL en `ComponentDefinition`."""
        return ComponentDefinition(
            name=row["name"], label=row["label"], description=row["description"], color=row["color"],
            parent_component_name=row["parent_component_name"],
        )

    def list_components(self) -> list[ComponentDefinition]:
        return [self._row_to_component(row) for row in self._fetch_all("SELECT * FROM components ORDER BY rowid")]

    def get_component(self, component_name: str) -> ComponentDefinition | None:
        rows = self._fetch_all("SELECT * FROM components WHERE name = ?", (component_name,))
        return self._row_to_component(rows[0]) if rows else None

    def save_component(self, component: ComponentDefinition) -> None:
        self._execute(
            """INSERT INTO components (name, label, description, color, parent_component_name) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET label=excluded.label, description=excluded.description,
               color=excluded.color, parent_component_name=excluded.parent_component_name""",
            (component.name, component.label, component.description, component.color, component.parent_component_name),
        )

    def delete_component(self, component_name: str) -> None:
        self._execute("DELETE FROM components WHERE name = ?", (component_name,))

    # ------------------------------------------------------------------ paramètres

    @staticmethod
    def _row_to_parameter(row: sqlite3.Row) -> ParameterDefinition:
        """Convertit une ligne SQL en `ParameterDefinition`."""
        return ParameterDefinition(
            name=row["name"], label=row["label"], unit=row["unit"], description=row["description"],
            dimension_set_names=tuple(json.loads(row["dimension_set_names_json"])),
            component_name=row["component_name"], default_value=row["default_value"],
        )

    def list_parameters(self) -> list[ParameterDefinition]:
        return [self._row_to_parameter(row) for row in self._fetch_all("SELECT * FROM parameters ORDER BY rowid")]

    def get_parameter(self, parameter_name: str) -> ParameterDefinition | None:
        rows = self._fetch_all("SELECT * FROM parameters WHERE name = ?", (parameter_name,))
        return self._row_to_parameter(rows[0]) if rows else None

    def save_parameter(self, parameter: ParameterDefinition) -> None:
        self._execute(
            """INSERT INTO parameters (name, label, unit, description, dimension_set_names_json, component_name, default_value)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET label=excluded.label, unit=excluded.unit,
               description=excluded.description, dimension_set_names_json=excluded.dimension_set_names_json,
               component_name=excluded.component_name, default_value=excluded.default_value""",
            (parameter.name, parameter.label, parameter.unit, parameter.description,
             json.dumps(list(parameter.dimension_set_names)), parameter.component_name, parameter.default_value),
        )

    def delete_parameter(self, parameter_name: str) -> None:
        self._execute("DELETE FROM parameters WHERE name = ?", (parameter_name,))

    # ------------------------------------------------------------------ sorties

    @staticmethod
    def _row_to_output(row: sqlite3.Row) -> OutputDefinition:
        """Convertit une ligne SQL en `OutputDefinition`."""
        return OutputDefinition(
            name=row["name"], label=row["label"], unit=row["unit"], description=row["description"],
            dimension_set_names=tuple(json.loads(row["dimension_set_names_json"])),
            component_name=row["component_name"],
        )

    # ------------------------------------------------------------------ courbes

    @staticmethod
    def _row_to_curve(row: sqlite3.Row) -> CurveDefinition:
        """Convertit une ligne SQL en `CurveDefinition`."""
        detail = json.loads(row["definition_json"])
        return CurveDefinition(
            curve_id=row["curve_id"], label=row["label"], description=row["description"], component_name=row["component_name"],
            mode=detail["mode"], chart_type=detail["chart_type"],
            x_axis=_axis_from_json(detail["x_axis"]), y_axis=_axis_from_json(detail.get("y_axis")),
            series=tuple(
                CurveSeriesDefinition(
                    quantity_kind=item["quantity_kind"], quantity_name=item["quantity_name"], label=item.get("label", ""),
                    chart_type=item.get("chart_type"), value_axis=item.get("value_axis", "left"),
                    dimension_choices=_choices_from_json(item.get("dimension_choices", [])),
                ) for item in detail["series"]
            ),
        )

    def list_curves(self) -> list[CurveDefinition]:
        return [self._row_to_curve(row) for row in self._fetch_all("SELECT * FROM curves ORDER BY rowid")]

    def get_curve(self, curve_id: str) -> CurveDefinition | None:
        rows = self._fetch_all("SELECT * FROM curves WHERE curve_id = ?", (curve_id,))
        return self._row_to_curve(rows[0]) if rows else None

    def save_curve(self, curve: CurveDefinition) -> None:
        self._execute(
            """INSERT INTO curves (curve_id, label, description, component_name, definition_json) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(curve_id) DO UPDATE SET label=excluded.label, description=excluded.description,
               component_name=excluded.component_name, definition_json=excluded.definition_json""",
            (curve.curve_id, curve.label, curve.description, curve.component_name, encode_curve_definition(curve)),
        )

    def delete_curve(self, curve_id: str) -> None:
        self._execute("DELETE FROM curves WHERE curve_id = ?", (curve_id,))

    def list_outputs(self) -> list[OutputDefinition]:
        return [self._row_to_output(row) for row in self._fetch_all("SELECT * FROM outputs ORDER BY rowid")]

    def get_output(self, output_name: str) -> OutputDefinition | None:
        rows = self._fetch_all("SELECT * FROM outputs WHERE name = ?", (output_name,))
        return self._row_to_output(rows[0]) if rows else None

    def save_output(self, output: OutputDefinition) -> None:
        self._execute(
            """INSERT INTO outputs (name, label, unit, description, dimension_set_names_json, component_name)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET label=excluded.label, unit=excluded.unit,
               description=excluded.description, dimension_set_names_json=excluded.dimension_set_names_json,
               component_name=excluded.component_name""",
            (output.name, output.label, output.unit, output.description,
             json.dumps(list(output.dimension_set_names)), output.component_name),
        )

    def delete_output(self, output_name: str) -> None:
        self._execute("DELETE FROM outputs WHERE name = ?", (output_name,))

    # ------------------------------------------------------------------ valeurs des paramètres

    def get_parameter_values(self, parameter_name: str) -> IndexedValues:
        rows = self._fetch_all("SELECT entries_json FROM parameter_values WHERE parameter_name = ?", (parameter_name,))
        return decode_indexed_values(rows[0]["entries_json"]) if rows else {}

    def replace_parameter_values(self, parameter_name: str, values: IndexedValues) -> None:
        self._execute(
            """INSERT INTO parameter_values (parameter_name, entries_json) VALUES (?, ?)
               ON CONFLICT(parameter_name) DO UPDATE SET entries_json=excluded.entries_json""",
            (parameter_name, encode_indexed_values(values)),
        )

    def delete_parameter_values(self, parameter_name: str) -> None:
        self._execute("DELETE FROM parameter_values WHERE parameter_name = ?", (parameter_name,))

    # ------------------------------------------------------------------ calculs

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> RunRecord:
        """Convertit une ligne SQL en `RunRecord`."""
        return RunRecord(
            run_id=row["run_id"], label=row["label"], status=RunStatus(row["status"]),
            runner_kind=row["runner_kind"], created_at=datetime.fromisoformat(row["created_at"]),
            finished_at=datetime.fromisoformat(row["finished_at"]) if row["finished_at"] else None,
            log_text=row["log_text"], error_message=row["error_message"],
            scenario_id=row["scenario_id"], scenario_label=row["scenario_label"],
        )

    def save_run(self, run_record: RunRecord) -> None:
        self._execute(
            """INSERT INTO runs (run_id, label, status, runner_kind, created_at, finished_at, log_text, error_message,
                                 scenario_id, scenario_label)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(run_id) DO UPDATE SET label=excluded.label, status=excluded.status,
               finished_at=excluded.finished_at, log_text=excluded.log_text, error_message=excluded.error_message""",
            (run_record.run_id, run_record.label, run_record.status.value, run_record.runner_kind,
             run_record.created_at.isoformat(),
             run_record.finished_at.isoformat() if run_record.finished_at else None,
             run_record.log_text, run_record.error_message, run_record.scenario_id, run_record.scenario_label),
        )

    def get_run(self, run_id: str) -> RunRecord | None:
        rows = self._fetch_all("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        return self._row_to_run(rows[0]) if rows else None

    def list_runs(self) -> list[RunRecord]:
        return [self._row_to_run(row) for row in self._fetch_all("SELECT * FROM runs ORDER BY rowid")]

    def delete_run(self, run_id: str) -> None:
        self._execute("DELETE FROM run_output_values WHERE run_id = ?", (run_id,))
        self._execute("DELETE FROM runs WHERE run_id = ?", (run_id,))

    def save_run_output_values(self, run_id: str, output_name: str, values: IndexedValues) -> None:
        self._execute(
            """INSERT INTO run_output_values (run_id, output_name, entries_json) VALUES (?, ?, ?)
               ON CONFLICT(run_id, output_name) DO UPDATE SET entries_json=excluded.entries_json""",
            (run_id, output_name, encode_indexed_values(values)),
        )

    def get_run_output_values(self, run_id: str, output_name: str) -> IndexedValues | None:
        rows = self._fetch_all(
            "SELECT entries_json FROM run_output_values WHERE run_id = ? AND output_name = ?", (run_id, output_name)
        )
        return decode_indexed_values(rows[0]["entries_json"]) if rows else None

    def list_run_output_names(self, run_id: str) -> list[str]:
        rows = self._fetch_all("SELECT output_name FROM run_output_values WHERE run_id = ? ORDER BY rowid", (run_id,))
        return [row["output_name"] for row in rows]

    # ------------------------------------------------------------------ scénarios

    @staticmethod
    def _row_to_scenario(row: sqlite3.Row) -> ScenarioDefinition:
        """Convertit une ligne SQL en `ScenarioDefinition`."""
        return ScenarioDefinition(
            scenario_id=row["scenario_id"], label=row["label"], description=row["description"],
            created_at=datetime.fromisoformat(row["created_at"]), parameter_values=decode_scenario_values(row["values_json"]),
        )

    def list_scenarios(self) -> list[ScenarioDefinition]:
        return [self._row_to_scenario(row) for row in self._fetch_all("SELECT * FROM scenarios ORDER BY rowid")]

    def get_scenario(self, scenario_id: str) -> ScenarioDefinition | None:
        rows = self._fetch_all("SELECT * FROM scenarios WHERE scenario_id = ?", (scenario_id,))
        return self._row_to_scenario(rows[0]) if rows else None

    def save_scenario(self, scenario: ScenarioDefinition) -> None:
        self._execute(
            """INSERT INTO scenarios (scenario_id, label, description, created_at, values_json) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(scenario_id) DO UPDATE SET label=excluded.label, description=excluded.description,
               values_json=excluded.values_json""",
            (scenario.scenario_id, scenario.label, scenario.description, scenario.created_at.isoformat(),
             encode_scenario_values(scenario.parameter_values)),
        )

    def delete_scenario(self, scenario_id: str) -> None:
        self._execute("DELETE FROM scenarios WHERE scenario_id = ?", (scenario_id,))

    # ------------------------------------------------------------------ projet complet

    def replace_project(self, content: ProjectContent) -> None:
        """Vide les tables de l'étude et les remplit avec `content`, dans UNE transaction (tout ou rien).

        Les réglages de calcul (table `settings`) ne sont pas touchés.
        """
        with closing(self._connect()) as connection, connection:  # `with connection` : commit, ou rollback si exception
            for table_name in ("sets", "components", "parameters", "parameter_values", "outputs", "curves",
                               "runs", "run_output_values", "scenarios"):
                connection.execute(f"DELETE FROM {table_name}")
            for set_definition in content.sets:
                connection.execute(
                    """INSERT INTO sets (name, label, description, parent_set_name, is_time_axis, elements_json,
                                         dimension_set_names_json, tuples_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (set_definition.name, set_definition.label, set_definition.description, set_definition.parent_set_name,
                     int(set_definition.is_time_axis), json.dumps(list(set_definition.elements)),
                     json.dumps(list(set_definition.dimension_set_names)),
                     json.dumps([list(member) for member in set_definition.tuples])),
                )
            for component in content.components:
                connection.execute(
                    "INSERT INTO components (name, label, description, color, parent_component_name) VALUES (?, ?, ?, ?, ?)",
                    (component.name, component.label, component.description, component.color, component.parent_component_name),
                )
            for parameter in content.parameters:
                connection.execute(
                    """INSERT INTO parameters (name, label, unit, description, dimension_set_names_json, component_name,
                                               default_value) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (parameter.name, parameter.label, parameter.unit, parameter.description,
                     json.dumps(list(parameter.dimension_set_names)), parameter.component_name, parameter.default_value),
                )
            for parameter_name, values in content.parameter_values.items():
                connection.execute(
                    "INSERT INTO parameter_values (parameter_name, entries_json) VALUES (?, ?)",
                    (parameter_name, encode_indexed_values(values)),
                )
            for output in content.outputs:
                connection.execute(
                    """INSERT INTO outputs (name, label, unit, description, dimension_set_names_json, component_name)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (output.name, output.label, output.unit, output.description,
                     json.dumps(list(output.dimension_set_names)), output.component_name),
                )
            for curve in content.curves:
                connection.execute(
                    "INSERT INTO curves (curve_id, label, description, component_name, definition_json) VALUES (?, ?, ?, ?, ?)",
                    (curve.curve_id, curve.label, curve.description, curve.component_name, encode_curve_definition(curve)),
                )
            for project_run in content.runs:
                record = project_run.record
                connection.execute(
                    """INSERT INTO runs (run_id, label, status, runner_kind, created_at, finished_at, log_text, error_message,
                                         scenario_id, scenario_label) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (record.run_id, record.label, record.status.value, record.runner_kind, record.created_at.isoformat(),
                     record.finished_at.isoformat() if record.finished_at else None, record.log_text, record.error_message,
                     record.scenario_id, record.scenario_label),
                )
                for output_name, values in project_run.output_values.items():
                    connection.execute(
                        "INSERT INTO run_output_values (run_id, output_name, entries_json) VALUES (?, ?, ?)",
                        (record.run_id, output_name, encode_indexed_values(values)),
                    )
            for scenario in content.scenarios:
                connection.execute(
                    "INSERT INTO scenarios (scenario_id, label, description, created_at, values_json) VALUES (?, ?, ?, ?, ?)",
                    (scenario.scenario_id, scenario.label, scenario.description, scenario.created_at.isoformat(),
                     encode_scenario_values(scenario.parameter_values)),
                )

    # ------------------------------------------------------------------ réglages

    def load_run_settings(self) -> RunSettings:
        rows = self._fetch_all("SELECT value_json FROM settings WHERE key = 'run_settings'")
        return RunSettings(**json.loads(rows[0]["value_json"])) if rows else RunSettings()

    def save_run_settings(self, settings: RunSettings) -> None:
        payload = json.dumps(settings.__dict__)
        self._execute(
            """INSERT INTO settings (key, value_json) VALUES ('run_settings', ?)
               ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json""",
            (payload,),
        )

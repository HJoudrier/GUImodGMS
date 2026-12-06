"""Simulation de démonstration (SANS GAMS) : dispatch simple PV + batteries + réseau, pas de temps horaire.

Ce n'est PAS un modèle d'optimisation : c'est une règle gloutonne (le surplus charge les batteries,
le déficit les décharge puis appelle le réseau). Elle sert à explorer l'interface sans licence GAMS.
Elle exige les paramètres du projet de démonstration (voir `demo_study_seed`).
"""

from __future__ import annotations

import math
from pathlib import Path

from guimodgms.application.ports.optimization_runner import RunnerResult
from guimodgms.domain.entities import IndexedValues, RunSettings, StudySnapshot
from guimodgms.domain.errors import OptimizationFailedError

REQUIRED_PARAMETER_NAMES = (
    "load_power", "pv_availability", "pv_installed_power",
    "bess_power_max", "bess_energy_capacity", "bess_efficiency", "bess_state_of_charge_initial",
)


class DemoDispatchRunner:
    """Implémente le port `OptimizationRunner` avec une règle de dispatch gloutonne."""

    def run(self, snapshot: StudySnapshot, settings: RunSettings, working_directory: Path) -> RunnerResult:
        """Simule la période complète et renvoie les sorties déclarées dont le nom est reconnu."""
        values = snapshot.parameter_values
        missing_names = [name for name in REQUIRED_PARAMETER_NAMES if name not in values]
        if missing_names:
            raise OptimizationFailedError(
                "Le mode démo nécessite les paramètres du projet de démonstration. "
                f"Manquants : {', '.join(missing_names)}. Utilisez le mode « GAMS » pour votre propre modèle."
            )

        time_steps = self._time_steps_of(snapshot)
        battery_names = self._battery_names_of(snapshot)
        # Rendement aller-retour réparti également entre la charge et la décharge.
        one_way_efficiency = math.sqrt(max(self._scalar(values, "bess_efficiency"), 1e-9))
        installed_pv_power = self._scalar(values, "pv_installed_power")

        state_of_charge = {
            battery: self._scalar(values, "bess_state_of_charge_initial")
            * values["bess_energy_capacity"].get((battery,), 0.0)
            for battery in battery_names
        }
        pv_production: IndexedValues = {}
        pv_curtailed: IndexedValues = {}
        grid_import: IndexedValues = {}
        battery_charge: IndexedValues = {}
        battery_discharge: IndexedValues = {}
        battery_state: IndexedValues = {}

        for time_step in time_steps:
            load_power = values["load_power"].get((time_step,), 0.0)
            pv_power = installed_pv_power * values["pv_availability"].get((time_step,), 0.0)
            pv_production[(time_step,)] = pv_power
            surplus_power = pv_power - load_power

            for battery in battery_names:
                power_max = values["bess_power_max"].get((battery,), 0.0)
                capacity = values["bess_energy_capacity"].get((battery,), 0.0)
                charge_power = discharge_power = 0.0
                if surplus_power > 0:
                    room_in_battery = max(capacity - state_of_charge[battery], 0.0) / one_way_efficiency
                    charge_power = min(surplus_power, power_max, room_in_battery)
                    surplus_power -= charge_power
                    state_of_charge[battery] += charge_power * one_way_efficiency
                elif surplus_power < 0:
                    energy_available = state_of_charge[battery] * one_way_efficiency
                    discharge_power = min(-surplus_power, power_max, energy_available)
                    surplus_power += discharge_power
                    state_of_charge[battery] -= discharge_power / one_way_efficiency
                battery_charge[(battery, time_step)] = charge_power
                battery_discharge[(battery, time_step)] = discharge_power
                battery_state[(battery, time_step)] = state_of_charge[battery]

            pv_curtailed[(time_step,)] = max(surplus_power, 0.0)
            grid_import[(time_step,)] = max(-surplus_power, 0.0)

        all_results: dict[str, IndexedValues] = {
            "pv_production_power": pv_production,
            "pv_curtailed_power": pv_curtailed,
            "grid_import_power": grid_import,
            "bess_charge_power": battery_charge,
            "bess_discharge_power": battery_discharge,
            "bess_state_of_charge": battery_state,
            "grid_import_energy_total": {(): sum(grid_import.values())},
            "self_sufficiency_ratio": {
                (): 1.0 - sum(grid_import.values()) / max(sum(values["load_power"].values()), 1e-9)
            },
        }
        declared_output_names = {output.name for output in snapshot.outputs}
        selected_results = {name: result for name, result in all_results.items() if name in declared_output_names}
        return RunnerResult(
            output_values_by_name=selected_results,
            log_text="Simulation de démonstration (règle gloutonne, aucun solveur GAMS utilisé).\n"
            f"{len(time_steps)} pas de temps, {len(battery_names)} batterie(s).",
        )

    @staticmethod
    def _scalar(values: dict[str, IndexedValues], parameter_name: str) -> float:
        """Valeur d'un paramètre scalaire (0 s'il n'est pas saisi)."""
        return values[parameter_name].get((), 0.0)

    @staticmethod
    def _time_steps_of(snapshot: StudySnapshot) -> tuple[str, ...]:
        """Éléments de l'ensemble marqué comme axe de temps."""
        for set_definition in snapshot.sets:
            if set_definition.is_time_axis:
                return set_definition.elements
        raise OptimizationFailedError("Aucun ensemble n'est marqué comme axe de temps.")

    @staticmethod
    def _battery_names_of(snapshot: StudySnapshot) -> tuple[str, ...]:
        """Éléments de l'ensemble sur lequel est défini `bess_power_max`."""
        battery_parameter = next(p for p in snapshot.parameters if p.name == "bess_power_max")
        set_name = battery_parameter.dimension_set_names[0]
        return next(s.elements for s in snapshot.sets if s.name == set_name)

"""Étude de démonstration (micro-réseau PV + batteries + réseau) créée au premier lancement.

Elle montre les différents types de paramètres : scalaire, par élément d'un ensemble, série temporelle commune.
"""

from __future__ import annotations

import math

from guimodgms.application.use_cases.parameter_value_use_cases import ParameterValueUseCases
from guimodgms.application.use_cases.structure_use_cases import StructureUseCases
from guimodgms.domain.entities import (
    ComponentDefinition,
    OutputDefinition,
    ParameterDefinition,
    SetDefinition,
)

NUMBER_OF_DAYS = 3
HOURS_PER_DAY = 24


def build_time_step_names() -> tuple[str, ...]:
    """Noms des pas de temps horaires : t01, t02, ..."""
    return tuple(f"t{index:02d}" for index in range(1, NUMBER_OF_DAYS * HOURS_PER_DAY + 1))


def build_load_profile_kw(time_steps: tuple[str, ...]) -> dict[tuple[str, ...], float]:
    """Consommation : base + pic du matin + pic du soir, légèrement plus basse le dernier jour."""
    profile: dict[tuple[str, ...], float] = {}
    for step_index, time_step in enumerate(time_steps):
        hour_of_day = step_index % HOURS_PER_DAY
        day_index = step_index // HOURS_PER_DAY
        morning_peak = 22 * math.exp(-((hour_of_day - 8) ** 2) / 6)
        evening_peak = 45 * math.exp(-((hour_of_day - 19) ** 2) / 8)
        weekend_factor = 0.85 if day_index == NUMBER_OF_DAYS - 1 else 1.0
        profile[(time_step,)] = round((38 + morning_peak + evening_peak) * weekend_factor, 2)
    return profile


def build_pv_availability(time_steps: tuple[str, ...]) -> dict[tuple[str, ...], float]:
    """Disponibilité solaire (0 à 1) : cloche centrée à 13 h, modulée par un facteur de nébulosité par jour."""
    cloudiness_factor_by_day = (1.0, 0.55, 0.9)
    availability: dict[tuple[str, ...], float] = {}
    for step_index, time_step in enumerate(time_steps):
        hour_of_day = step_index % HOURS_PER_DAY
        day_index = step_index // HOURS_PER_DAY
        sun_height = max(0.0, math.cos((hour_of_day - 13) / 6.5 * math.pi / 2)) if 6 <= hour_of_day <= 20 else 0.0
        availability[(time_step,)] = round(sun_height * cloudiness_factor_by_day[day_index % 3], 3)
    return availability


def build_grid_price_eur_per_kwh(time_steps: tuple[str, ...]) -> dict[tuple[str, ...], float]:
    """Prix d'achat du réseau : heures pleines le matin et le soir, creuses la nuit."""
    prices: dict[tuple[str, ...], float] = {}
    for step_index, time_step in enumerate(time_steps):
        hour_of_day = step_index % HOURS_PER_DAY
        is_peak_hour = 7 <= hour_of_day <= 10 or 18 <= hour_of_day <= 21
        prices[(time_step,)] = 0.24 if is_peak_hour else 0.14
    return prices


def seed_demo_study(structure: StructureUseCases, parameter_values: ParameterValueUseCases) -> None:
    """Crée ensembles, composants, paramètres, valeurs et sorties de la démonstration."""
    time_steps = build_time_step_names()
    structure.create_set(SetDefinition(
        name="t", label="Pas de temps horaires", elements=time_steps, is_time_axis=True,
        description="3 jours au pas horaire.",
    ))
    structure.create_set(SetDefinition(
        name="bess_units", label="Batteries", elements=("BESS_1", "BESS_2"),
        description="Une valeur différente de Pmax ou de capacité par batterie.",
    ))

    component_specs = [
        ("photovoltaic", "Photovoltaïque", "#F59E0B", "Production solaire."),
        ("battery", "Stockage batteries", "#22C55E", "Batteries stationnaires BESS."),
        ("load", "Consommation", "#38BDF8", "Charge électrique du site."),
        ("grid", "Réseau", "#A78BFA", "Soutirage sur le réseau public."),
    ]
    for name, label, color, description in component_specs:
        structure.create_component(ComponentDefinition(name=name, label=label, color=color, description=description))

    parameter_specs = [
        (ParameterDefinition("load_power", "Puissance appelée", "kW", "Courbe de charge.", ("t",), "load"),
         build_load_profile_kw(time_steps)),
        (ParameterDefinition("pv_installed_power", "Puissance PV installée", "kW", "Scalaire commun.", (), "photovoltaic"),
         {(): 120.0}),
        (ParameterDefinition("pv_availability", "Disponibilité PV", "-", "Fraction de la puissance installée.", ("t",), "photovoltaic"),
         build_pv_availability(time_steps)),
        (ParameterDefinition("bess_power_max", "Puissance max batterie", "kW", "Une valeur par batterie.", ("bess_units",), "battery"),
         {("BESS_1",): 40.0, ("BESS_2",): 60.0}),
        (ParameterDefinition("bess_energy_capacity", "Capacité batterie", "kWh", "Une valeur par batterie.", ("bess_units",), "battery"),
         {("BESS_1",): 120.0, ("BESS_2",): 200.0}),
        (ParameterDefinition("bess_efficiency", "Rendement aller-retour", "-", "Commun à toutes les batteries.", (), "battery"),
         {(): 0.92}),
        (ParameterDefinition("bess_state_of_charge_initial", "État de charge initial", "-", "Fraction de la capacité.", (), "battery"),
         {(): 0.5}),
        (ParameterDefinition("grid_import_price", "Prix d'achat réseau", "€/kWh", "Heures pleines / creuses.", ("t",), "grid"),
         build_grid_price_eur_per_kwh(time_steps)),
    ]
    for definition, values in parameter_specs:
        structure.create_parameter(definition)
        parameter_values.replace_parameter_values(definition.name, values)

    output_specs = [
        OutputDefinition("pv_production_power", "Production PV", "kW", "", ("t",), "photovoltaic"),
        OutputDefinition("pv_curtailed_power", "PV écrêtée", "kW", "Surplus ni stocké ni consommé.", ("t",), "photovoltaic"),
        OutputDefinition("bess_charge_power", "Puissance de charge", "kW", "", ("bess_units", "t"), "battery"),
        OutputDefinition("bess_discharge_power", "Puissance de décharge", "kW", "", ("bess_units", "t"), "battery"),
        OutputDefinition("bess_state_of_charge", "Énergie stockée", "kWh", "", ("bess_units", "t"), "battery"),
        OutputDefinition("grid_import_power", "Soutirage réseau", "kW", "", ("t",), "grid"),
        OutputDefinition("grid_import_energy_total", "Énergie soutirée totale", "kWh", "", (), "grid"),
        OutputDefinition("self_sufficiency_ratio", "Taux d'autosuffisance", "-", "1 = aucun soutirage.", (), "load"),
    ]
    for output in output_specs:
        structure.create_output(output)

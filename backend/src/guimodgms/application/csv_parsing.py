"""Lecture des valeurs d'un paramètre depuis un fichier CSV (copié-collé depuis un tableur compris)."""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Mapping

from guimodgms.domain.entities import IndexedValues, ParameterDefinition, SetDefinition
from guimodgms.domain.errors import ValidationFailure


def detect_delimiter(csv_text: str) -> str:
    """Devine le séparateur de colonnes (tabulation, point-virgule ou virgule) d'après la première ligne."""
    first_line = csv_text.lstrip("﻿").splitlines()[0] if csv_text.strip() else ""
    for candidate_delimiter in ("\t", ";", ","):
        if candidate_delimiter in first_line:
            return candidate_delimiter
    return ","


def parse_number(raw_text: str, delimiter: str) -> float:
    """Convertit un texte en nombre ; accepte la virgule décimale quand le séparateur n'est pas la virgule."""
    cleaned_text = raw_text.strip().replace(" ", "")
    if delimiter != ",":
        cleaned_text = cleaned_text.replace(",", ".")
    try:
        number = float(cleaned_text)
    except ValueError as error:
        raise ValidationFailure(f"Valeur non numérique dans le CSV : « {raw_text} ».") from error
    if not math.isfinite(number):
        raise ValidationFailure(f"Valeur non finie dans le CSV : « {raw_text} ».")
    return number


def is_number(raw_text: str, delimiter: str) -> bool:
    """Indique si un texte se lit comme un nombre (sert à distinguer une ligne d'en-tête d'une ligne de données)."""
    try:
        parse_number(raw_text, delimiter)
    except ValidationFailure:
        return False
    return True


def parse_parameter_csv(
    csv_text: str, parameter: ParameterDefinition, sets_by_name: Mapping[str, SetDefinition]
) -> IndexedValues:
    """Transforme un CSV en valeurs indexées pour `parameter`. Formats acceptés :

    1. Format long : colonnes = noms des ensembles du paramètre + « value » (une ligne par valeur).
    2. Format large (paramètre à 2 dimensions) : première colonne = ensemble des lignes,
       en-têtes suivants = éléments de l'autre ensemble.
    3. Colonne simple (paramètre à 1 dimension) : une valeur par élément, dans l'ordre de l'ensemble.
    4. Paires « élément ; valeur » sans en-tête (paramètre à 1 dimension).
    5. Une seule cellule pour un scalaire.
    """
    if not csv_text.strip():
        raise ValidationFailure("Le contenu CSV est vide.")
    delimiter = detect_delimiter(csv_text)
    rows = [
        [cell.strip() for cell in row]
        for row in csv.reader(io.StringIO(csv_text.lstrip("﻿")), delimiter=delimiter)
        if any(cell.strip() for cell in row)
    ]
    dimension_names = parameter.dimension_set_names

    if len(dimension_names) == 0:
        return {(): parse_number(rows[-1][-1], delimiter)}

    header = [cell.lower() for cell in rows[0]]
    value_column_names = {"value", "valeur", "val"}
    is_long_format = (
        any(name in value_column_names for name in header)
        and all(dimension_name.lower() in header for dimension_name in dimension_names)
    )
    if is_long_format:
        return _parse_long_format(rows, parameter, delimiter, header, value_column_names)

    if len(dimension_names) == 2 and rows[0][0] in dimension_names:
        return _parse_wide_format(rows, parameter, sets_by_name, delimiter)

    if len(dimension_names) == 1:
        return _parse_single_dimension(rows, parameter, sets_by_name, delimiter)

    raise ValidationFailure(
        "Format CSV non reconnu. Utilisez des colonnes "
        f"{', '.join(dimension_names)}, value (une ligne par valeur)."
    )


def _parse_long_format(
    rows: list[list[str]],
    parameter: ParameterDefinition,
    delimiter: str,
    lowercase_header: list[str],
    value_column_names: set[str],
) -> IndexedValues:
    """Lit le format long : une ligne = (éléments des dimensions..., valeur)."""
    value_column_index = next(i for i, name in enumerate(lowercase_header) if name in value_column_names)
    dimension_column_indexes = [lowercase_header.index(name.lower()) for name in parameter.dimension_set_names]
    parsed_values: IndexedValues = {}
    for row in rows[1:]:
        index_tuple = tuple(row[i] for i in dimension_column_indexes)
        parsed_values[index_tuple] = parse_number(row[value_column_index], delimiter)
    return parsed_values


def _parse_wide_format(
    rows: list[list[str]],
    parameter: ParameterDefinition,
    sets_by_name: Mapping[str, SetDefinition],
    delimiter: str,
) -> IndexedValues:
    """Lit le format large : première colonne = éléments d'une dimension, en-têtes = éléments de l'autre."""
    first_dimension, second_dimension = parameter.dimension_set_names
    row_dimension_name = rows[0][0]
    row_dimension_is_first = row_dimension_name == first_dimension
    column_elements = rows[0][1:]
    parsed_values: IndexedValues = {}
    for row in rows[1:]:
        row_element = row[0]
        for column_element, raw_value in zip(column_elements, row[1:]):
            if raw_value == "":
                continue
            index_tuple = (row_element, column_element) if row_dimension_is_first else (column_element, row_element)
            parsed_values[index_tuple] = parse_number(raw_value, delimiter)
    return parsed_values


def _parse_single_dimension(
    rows: list[list[str]],
    parameter: ParameterDefinition,
    sets_by_name: Mapping[str, SetDefinition],
    delimiter: str,
) -> IndexedValues:
    """Lit un paramètre à 1 dimension : paires « élément ; valeur » ou simple colonne de valeurs."""
    set_elements = sets_by_name[parameter.dimension_set_names[0]].elements
    known_elements = set(set_elements)

    looks_like_pairs = all(len(row) >= 2 and row[0] in known_elements for row in rows)
    if looks_like_pairs:
        return {(row[0],): parse_number(row[1], delimiter) for row in rows}

    data_rows = rows[1:] if not is_number(rows[0][0], delimiter) else rows
    raw_values = [row[0] for row in data_rows]
    if len(raw_values) != len(set_elements):
        raise ValidationFailure(
            f"Le CSV contient {len(raw_values)} valeur(s) mais l'ensemble « {parameter.dimension_set_names[0]} » "
            f"a {len(set_elements)} élément(s)."
        )
    return {(element,): parse_number(raw, delimiter) for element, raw in zip(set_elements, raw_values)}

"""Règles de validation métier, exprimées sous forme de fonctions pures et testables."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from itertools import product

from guimodgms.domain.entities import (
    CURVE_MODE_SURFACE,
    CURVE_MODE_XY,
    CURVE_SURFACE_TYPES,
    CURVE_XY_TYPES,
    DIMENSION_MODES,
    CurveAxisDefinition,
    CurveDefinition,
    CurveSeriesDefinition,
    DimensionChoice,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    SetDefinition,
)
from guimodgms.domain.errors import ValidationFailure

# Identifiant GAMS : lettre puis lettres/chiffres/underscore, 63 caractères maximum.
GAMS_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}$")
MAX_ELEMENT_LABEL_LENGTH = 63
FORBIDDEN_ELEMENT_CHARACTERS = set("'\"\n\r\t.,/")
HEX_COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Garde-fou : on refuse de matérialiser un produit cartésien démesuré (valeurs par défaut).
MAX_CARTESIAN_PRODUCT_SIZE = 5_000_000


def validate_identifier(identifier: str, kind: str) -> None:
    """Vérifie qu'un nom est un identifiant GAMS valide ; `kind` sert uniquement au message d'erreur."""
    if not GAMS_IDENTIFIER_PATTERN.match(identifier):
        raise ValidationFailure(
            f"Nom de {kind} invalide : « {identifier} ». "
            "Utilisez une lettre puis des lettres, chiffres ou « _ » (63 caractères maximum, sans espace)."
        )


def validate_color(color: str) -> None:
    """Vérifie qu'une couleur est au format hexadécimal #RRGGBB."""
    if not HEX_COLOR_PATTERN.match(color):
        raise ValidationFailure(f"Couleur invalide : « {color} » (format attendu : #RRGGBB).")


def validate_element_label(element: str) -> None:
    """Vérifie qu'un élément d'ensemble peut être écrit sans ambiguïté dans un fichier GAMS."""
    if element == "" or element != element.strip():
        raise ValidationFailure("Un élément d'ensemble ne peut pas être vide ni commencer/finir par un espace.")
    if len(element) > MAX_ELEMENT_LABEL_LENGTH:
        raise ValidationFailure(f"Élément trop long (> {MAX_ELEMENT_LABEL_LENGTH} caractères) : « {element[:20]}... ».")
    forbidden_found = FORBIDDEN_ELEMENT_CHARACTERS.intersection(element)
    if forbidden_found:
        raise ValidationFailure(
            f"Élément « {element} » invalide : caractères interdits {sorted(forbidden_found)}."
        )


def validate_set_definition(
    candidate: SetDefinition, all_sets_by_name: Mapping[str, SetDefinition]
) -> None:
    """Valide un ensemble : nom, éléments uniques et, pour un sous-ensemble, inclusion dans le parent ;
    pour un ensemble multidimensionnel, validité de ses ensembles de définition et de ses n-uplets.

    `all_sets_by_name` contient les ensembles déjà enregistrés (le candidat peut y figurer : il est ignoré).
    """
    validate_identifier(candidate.name, "ensemble")
    if candidate.is_multidimensional:
        _validate_multidimensional_set(candidate, all_sets_by_name)
        return
    if candidate.tuples:
        raise ValidationFailure(f"L'ensemble « {candidate.name} » a des n-uplets mais aucune dimension.")
    for element in candidate.elements:
        validate_element_label(element)
    if len(set(candidate.elements)) != len(candidate.elements):
        raise ValidationFailure(f"L'ensemble « {candidate.name} » contient des éléments en double.")
    if candidate.parent_set_name is not None:
        if candidate.parent_set_name == candidate.name:
            raise ValidationFailure("Un ensemble ne peut pas être son propre parent.")
        parent_set = all_sets_by_name.get(candidate.parent_set_name)
        if parent_set is None:
            raise ValidationFailure(f"Ensemble parent « {candidate.parent_set_name} » introuvable.")
        if parent_set.is_multidimensional:
            raise ValidationFailure(f"« {parent_set.name} » est un ensemble multidimensionnel : il ne peut pas être un parent.")
        elements_missing_in_parent = [e for e in candidate.elements if e not in set(parent_set.elements)]
        if elements_missing_in_parent:
            raise ValidationFailure(
                f"Éléments absents du parent « {parent_set.name} » : {elements_missing_in_parent[:5]}."
            )


def _validate_multidimensional_set(candidate: SetDefinition, all_sets_by_name: Mapping[str, SetDefinition]) -> None:
    """Règles d'un ensemble multidimensionnel : ≥ 2 dimensions à une dimension chacune, n-uplets valides et uniques."""
    dimensions = candidate.dimension_set_names
    if len(dimensions) < 2:
        raise ValidationFailure(f"L'ensemble multidimensionnel « {candidate.name} » doit avoir au moins 2 dimensions.")
    if candidate.elements or candidate.parent_set_name is not None or candidate.is_time_axis:
        raise ValidationFailure(
            f"L'ensemble multidimensionnel « {candidate.name} » n'a ni éléments simples, ni parent, ni axe de temps."
        )
    allowed_elements = []
    for dimension_name in dimensions:
        dimension_set = all_sets_by_name.get(dimension_name)
        if dimension_set is None or dimension_name == candidate.name:
            raise ValidationFailure(f"Ensemble « {dimension_name} » introuvable (dimension de « {candidate.name} »).")
        if dimension_set.is_multidimensional:
            raise ValidationFailure(f"« {dimension_name} » est un ensemble multidimensionnel : il ne peut pas servir de dimension.")
        allowed_elements.append(set(dimension_set.elements))
    if len(set(candidate.tuples)) != len(candidate.tuples):
        raise ValidationFailure(f"L'ensemble « {candidate.name} » contient des n-uplets en double.")
    for member in candidate.tuples:
        if len(member) != len(dimensions):
            raise ValidationFailure(f"N-uplet {list(member)} invalide : {len(dimensions)} élément(s) attendu(s).")
        for element, dimension_name, allowed in zip(member, dimensions, allowed_elements):
            if element not in allowed:
                raise ValidationFailure(f"« {element} » n'appartient pas à l'ensemble « {dimension_name} » (n-uplet de « {candidate.name} »).")


def sort_sets_parents_first(sets: Iterable[SetDefinition]) -> list[SetDefinition]:
    """Trie les ensembles pour que chacun suive ses dépendances : son parent (sous-ensemble) ou ses ensembles
    de définition (ensemble multidimensionnel). C'est l'ordre requis par GAMS."""
    remaining = list(sets)
    sorted_sets: list[SetDefinition] = []
    declared_names: set[str] = set()
    while remaining:
        progress_made = False
        for set_definition in list(remaining):
            dependencies = list(set_definition.dimension_set_names)
            if set_definition.parent_set_name is not None:
                dependencies.append(set_definition.parent_set_name)
            if all(name in declared_names for name in dependencies):
                sorted_sets.append(set_definition)
                declared_names.add(set_definition.name)
                remaining.remove(set_definition)
                progress_made = True
        if not progress_made:
            raise ValidationFailure("Cycle détecté dans la hiérarchie des ensembles.")
    return sorted_sets


def validate_dimension_set_names(
    dimension_set_names: tuple[str, ...], all_sets_by_name: Mapping[str, SetDefinition]
) -> None:
    """Vérifie que chaque dimension d'un paramètre ou d'une sortie référence un ensemble existant."""
    for set_name in dimension_set_names:
        if set_name not in all_sets_by_name:
            raise ValidationFailure(f"Ensemble « {set_name} » introuvable (dimension d'un paramètre ou d'une sortie).")
        if all_sets_by_name[set_name].is_multidimensional:
            raise ValidationFailure(f"« {set_name} » est un ensemble multidimensionnel : il ne peut pas servir de dimension.")


def validate_parameter_definition(
    candidate: ParameterDefinition, all_sets_by_name: Mapping[str, SetDefinition]
) -> None:
    """Valide la définition d'un paramètre (nom et dimensions)."""
    validate_identifier(candidate.name, "paramètre")
    validate_dimension_set_names(candidate.dimension_set_names, all_sets_by_name)
    if candidate.default_value is not None and not math.isfinite(candidate.default_value):
        raise ValidationFailure("La valeur par défaut doit être un nombre fini.")


def validate_output_definition(
    candidate: OutputDefinition, all_sets_by_name: Mapping[str, SetDefinition]
) -> None:
    """Valide la définition d'une sortie (nom et dimensions)."""
    validate_identifier(candidate.name, "sortie")
    validate_dimension_set_names(candidate.dimension_set_names, all_sets_by_name)


def validate_indexed_values(
    dimension_set_names: tuple[str, ...],
    values: IndexedValues,
    all_sets_by_name: Mapping[str, SetDefinition],
) -> None:
    """Vérifie que chaque clé a le bon nombre de dimensions, que chaque élément appartient à son ensemble
    et que chaque valeur est un nombre fini."""
    elements_by_dimension = [set(all_sets_by_name[name].elements) for name in dimension_set_names]
    for index_tuple, value in values.items():
        if len(index_tuple) != len(dimension_set_names):
            raise ValidationFailure(
                f"Index {list(index_tuple)} invalide : {len(dimension_set_names)} dimension(s) attendue(s)."
            )
        for element, dimension_name, allowed_elements in zip(index_tuple, dimension_set_names, elements_by_dimension):
            if element not in allowed_elements:
                raise ValidationFailure(f"« {element} » n'appartient pas à l'ensemble « {dimension_name} ».")
        if not math.isfinite(value):
            raise ValidationFailure(f"Valeur non finie pour l'index {list(index_tuple)}.")


def cartesian_product_size(
    dimension_set_names: tuple[str, ...], all_sets_by_name: Mapping[str, SetDefinition]
) -> int:
    """Nombre total de combinaisons possibles pour les dimensions données (1 pour un scalaire)."""
    size = 1
    for name in dimension_set_names:
        size *= len(all_sets_by_name[name].elements)
    return size


def iterate_full_domain(
    dimension_set_names: tuple[str, ...], all_sets_by_name: Mapping[str, SetDefinition]
) -> Iterable[tuple[str, ...]]:
    """Énumère toutes les combinaisons d'éléments d'un domaine, dans l'ordre naturel des ensembles."""
    if cartesian_product_size(dimension_set_names, all_sets_by_name) > MAX_CARTESIAN_PRODUCT_SIZE:
        raise ValidationFailure("Domaine trop grand pour appliquer une valeur par défaut sur toutes les combinaisons.")
    return product(*(all_sets_by_name[name].elements for name in dimension_set_names))


# ---------------------------------------------------------------------- courbes personnalisées

MAX_CURVE_SERIES = 20
# Types de tracé qui exigent un axe des abscisses par catégories (impossibles sur un axe de valeurs numériques).
CATEGORY_ONLY_CURVE_TYPES = ("bar", "stacked_bar")


def validate_curve_definition(
    curve: CurveDefinition,
    sets_by_name: Mapping[str, SetDefinition],
    parameters_by_name: Mapping[str, ParameterDefinition],
    outputs_by_name: Mapping[str, OutputDefinition],
) -> None:
    """Valide une courbe : types connus, axes et grandeurs existants, et traitement cohérent de chaque dimension.

    Règles principales : chaque axe « ensemble » doit correspondre à exactement une dimension « parcourue » (`point`) de
    chaque série ; chaque axe « grandeur » doit être relié, par ses dimensions « parcourues », à celles de chaque série.
    """
    if not curve.curve_id or not curve.label.strip():
        raise ValidationFailure("Une courbe a besoin d'un identifiant et d'un libellé.")
    is_surface = curve.mode == CURVE_MODE_SURFACE
    if curve.mode not in (CURVE_MODE_XY, CURVE_MODE_SURFACE):
        raise ValidationFailure(f"Mode de courbe inconnu : « {curve.mode} ».")
    allowed_types = CURVE_SURFACE_TYPES if is_surface else CURVE_XY_TYPES
    if curve.chart_type not in allowed_types:
        raise ValidationFailure(f"Type de tracé « {curve.chart_type} » invalide pour ce mode (attendu : {', '.join(allowed_types)}).")
    if is_surface and curve.y_axis is None:
        raise ValidationFailure("Une surface a besoin d'un second axe.")
    if not is_surface and curve.y_axis is not None:
        raise ValidationFailure("Une courbe 2D n'a qu'un axe des abscisses.")
    series_limit = 1 if is_surface else MAX_CURVE_SERIES
    if not 1 <= len(curve.series) <= series_limit:
        raise ValidationFailure("Une surface trace exactement une grandeur." if is_surface else f"Une courbe trace de 1 à {MAX_CURVE_SERIES} grandeurs.")

    axes = [curve.x_axis] + ([curve.y_axis] if curve.y_axis is not None else [])
    if len(axes) == 2 and (axes[0].source_kind, axes[0].source_name) == (axes[1].source_kind, axes[1].source_name):
        raise ValidationFailure("Les deux axes doivent être différents.")
    for axis in axes:
        _validate_curve_axis(axis, sets_by_name, parameters_by_name, outputs_by_name, is_surface)
        if axis.source_kind != "set" and curve.chart_type in CATEGORY_ONLY_CURVE_TYPES:
            raise ValidationFailure("Les histogrammes exigent un axe « ensemble » (catégories), pas une grandeur numérique.")
    for series in curve.series:
        _validate_curve_series(curve, series, axes, sets_by_name, parameters_by_name, outputs_by_name, is_surface)


def _quantity_dimensions(kind: str, name: str, parameters_by_name, outputs_by_name) -> tuple[str, ...]:
    """Ensembles de définition d'un paramètre ou d'une sortie ; lève si la grandeur n'existe pas."""
    if kind not in ("parameter", "output"):
        raise ValidationFailure(f"Type de grandeur inconnu : « {kind} ».")
    quantity = (parameters_by_name if kind == "parameter" else outputs_by_name).get(name)
    if quantity is None:
        raise ValidationFailure(f"{'Paramètre' if kind == 'parameter' else 'Sortie'} « {name} » introuvable.")
    return quantity.dimension_set_names


def _validate_dimension_choices(
    owner: str, choices: tuple[DimensionChoice, ...], dimension_set_names: tuple[str, ...],
    sets_by_name: Mapping[str, SetDefinition], allow_all: bool, allow_point: bool = True,
) -> None:
    """Un traitement valide par dimension : mode connu, élément fixe existant, pas de « une courbe par élément » si interdit."""
    if len(choices) != len(dimension_set_names):
        raise ValidationFailure(f"{owner} : {len(dimension_set_names)} dimension(s) attendue(s), {len(choices)} traitement(s) fourni(s).")
    for choice, set_name in zip(choices, dimension_set_names):
        if choice.mode not in DIMENSION_MODES:
            raise ValidationFailure(f"{owner} : traitement de dimension inconnu « {choice.mode} ».")
        if choice.mode == "all" and not allow_all:
            raise ValidationFailure(f"{owner} : « une courbe par élément » n'est pas possible ici.")
        if choice.mode == "point" and not allow_point:
            raise ValidationFailure(f"{owner} : la dimension « {set_name} » ne peut pas être parcourue ici.")
        if choice.mode == "element":
            target_set = sets_by_name.get(set_name)
            if choice.element is None or target_set is None or choice.element not in target_set.elements:
                raise ValidationFailure(f"{owner} : élément « {choice.element} » absent de l'ensemble « {set_name} ».")


def _validate_curve_axis(axis: CurveAxisDefinition, sets_by_name, parameters_by_name, outputs_by_name, is_surface: bool) -> None:
    """Un axe est soit un ensemble simple (catégories), soit une grandeur numérique avec au moins une dimension parcourue."""
    if axis.source_kind == "set":
        axis_set = sets_by_name.get(axis.source_name)
        if axis_set is None or axis_set.is_multidimensional:
            raise ValidationFailure(f"Axe : ensemble simple « {axis.source_name} » introuvable.")
        if axis.dimension_choices:
            raise ValidationFailure("Un axe « ensemble » n'a pas de traitement de dimensions.")
        return
    dimensions = _quantity_dimensions(axis.source_kind, axis.source_name, parameters_by_name, outputs_by_name)
    _validate_dimension_choices(f"Axe « {axis.source_name} »", axis.dimension_choices, dimensions, sets_by_name, allow_all=False)
    if not any(choice.mode == "point" for choice in axis.dimension_choices):
        raise ValidationFailure(f"Axe « {axis.source_name} » : au moins une dimension doit être parcourue pour relier ses valeurs à la série.")


def _validate_curve_series(
    curve: CurveDefinition, series: CurveSeriesDefinition, axes: list[CurveAxisDefinition],
    sets_by_name, parameters_by_name, outputs_by_name, is_surface: bool,
) -> None:
    """Valide une série et vérifie que ses dimensions « parcourues » correspondent aux axes."""
    owner = f"Série « {series.quantity_name} »"
    dimensions = _quantity_dimensions(series.quantity_kind, series.quantity_name, parameters_by_name, outputs_by_name)
    _validate_dimension_choices(owner, series.dimension_choices, dimensions, sets_by_name, allow_all=not is_surface)
    allowed_types = CURVE_SURFACE_TYPES if is_surface else CURVE_XY_TYPES
    if series.chart_type is not None and series.chart_type not in allowed_types:
        raise ValidationFailure(f"{owner} : type de tracé « {series.chart_type} » invalide.")
    if series.value_axis not in ("left", "right") or (is_surface and series.value_axis != "left"):
        raise ValidationFailure(f"{owner} : axe des ordonnées invalide.")
    if any(axis.source_kind != "set" for axis in axes) and series.chart_type in CATEGORY_ONLY_CURVE_TYPES:
        raise ValidationFailure(f"{owner} : histogramme impossible avec un axe numérique.")

    free_positions = [i for i, choice in enumerate(series.dimension_choices) if choice.mode == "point"]
    for axis in axes:
        if axis.source_kind != "set":
            continue
        position = next((i for i in free_positions if dimensions[i] == axis.source_name), None)
        if position is None:
            raise ValidationFailure(f"{owner} : aucune dimension « {axis.source_name} » à parcourir pour l'axe « {axis.source_name} ».")
        free_positions.remove(position)
    quantity_axes = [axis for axis in axes if axis.source_kind != "set"]
    if not quantity_axes and free_positions:
        extra = ", ".join(dimensions[i] for i in free_positions)
        raise ValidationFailure(f"{owner} : dimension(s) à parcourir en trop ({extra}) : agrégez-les, fixez-les ou déployez-les en courbes.")
    for axis in quantity_axes:
        axis_dimensions = _quantity_dimensions(axis.source_kind, axis.source_name, parameters_by_name, outputs_by_name)
        available = list(free_positions)
        for choice, set_name in zip(axis.dimension_choices, axis_dimensions):
            if choice.mode != "point":
                continue
            match = next((i for i in available if dimensions[i] == set_name), None)
            if match is None:
                raise ValidationFailure(f"{owner} : la dimension « {set_name} » de l'axe « {axis.source_name} » n'a pas de correspondance dans la série.")
            available.remove(match)

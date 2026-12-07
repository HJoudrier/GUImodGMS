"""Règles de validation métier, exprimées sous forme de fonctions pures et testables."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from itertools import product

from guimodgms.domain.entities import (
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

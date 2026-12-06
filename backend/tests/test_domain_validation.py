"""Tests des règles de validation du domaine."""

import pytest

from guimodgms.domain.entities import SetDefinition
from guimodgms.domain.errors import ValidationFailure
from guimodgms.domain.validation import (
    sort_sets_parents_first,
    validate_identifier,
    validate_indexed_values,
    validate_set_definition,
)


def test_identifier_rejects_spaces_and_leading_digit():
    validate_identifier("bess_power_max", "paramètre")
    for invalid_name in ("1abc", "a b", "é", ""):
        with pytest.raises(ValidationFailure):
            validate_identifier(invalid_name, "paramètre")


def test_subset_must_be_included_in_parent():
    parent = SetDefinition("components", "Composants", ("a", "b", "c"))
    valid_subset = SetDefinition("batteries", "Batteries", ("a", "b"), parent_set_name="components")
    invalid_subset = SetDefinition("batteries", "Batteries", ("a", "z"), parent_set_name="components")
    validate_set_definition(valid_subset, {"components": parent})
    with pytest.raises(ValidationFailure):
        validate_set_definition(invalid_subset, {"components": parent})


def test_duplicate_and_forbidden_elements_are_rejected():
    with pytest.raises(ValidationFailure):
        validate_set_definition(SetDefinition("s", "S", ("a", "a")), {})
    with pytest.raises(ValidationFailure):
        validate_set_definition(SetDefinition("s", "S", ("a.b",)), {})


def test_parents_are_sorted_before_children():
    child = SetDefinition("child", "C", ("a",), parent_set_name="parent")
    parent = SetDefinition("parent", "P", ("a", "b"))
    assert [s.name for s in sort_sets_parents_first([child, parent])] == ["parent", "child"]


def test_indexed_values_must_use_known_elements():
    sets_by_name = {"t": SetDefinition("t", "T", ("t1", "t2"))}
    validate_indexed_values(("t",), {("t1",): 1.0}, sets_by_name)
    with pytest.raises(ValidationFailure):
        validate_indexed_values(("t",), {("t9",): 1.0}, sets_by_name)
    with pytest.raises(ValidationFailure):
        validate_indexed_values(("t",), {("t1", "t2"): 1.0}, sets_by_name)
    with pytest.raises(ValidationFailure):
        validate_indexed_values(("t",), {("t1",): float("nan")}, sets_by_name)

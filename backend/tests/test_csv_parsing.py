"""Tests de l'import CSV des paramètres."""

import pytest

from guimodgms.application.csv_parsing import parse_parameter_csv
from guimodgms.domain.entities import ParameterDefinition, SetDefinition
from guimodgms.domain.errors import ValidationFailure

SETS = {
    "t": SetDefinition("t", "T", ("t1", "t2", "t3"), is_time_axis=True),
    "b": SetDefinition("b", "B", ("b1", "b2")),
}


def test_single_column_is_mapped_in_set_order_with_or_without_header():
    parameter = ParameterDefinition("load", "Load", dimension_set_names=("t",))
    expected = {("t1",): 1.0, ("t2",): 2.5, ("t3",): 3.0}
    assert parse_parameter_csv("1\n2.5\n3", parameter, SETS) == expected
    assert parse_parameter_csv("value\n1\n2.5\n3", parameter, SETS) == expected


def test_single_column_with_wrong_length_is_rejected():
    parameter = ParameterDefinition("load", "Load", dimension_set_names=("t",))
    with pytest.raises(ValidationFailure):
        parse_parameter_csv("1\n2", parameter, SETS)


def test_semicolon_and_decimal_comma_are_supported():
    parameter = ParameterDefinition("load", "Load", dimension_set_names=("t",))
    assert parse_parameter_csv("t;value\nt1;1,5\nt3;2,5", parameter, SETS) == {("t1",): 1.5, ("t3",): 2.5}


def test_long_format_for_two_dimensions():
    parameter = ParameterDefinition("availability", "A", dimension_set_names=("b", "t"))
    csv_text = "b,t,value\nb1,t1,1\nb2,t2,0.5"
    assert parse_parameter_csv(csv_text, parameter, SETS) == {("b1", "t1"): 1.0, ("b2", "t2"): 0.5}


def test_wide_format_for_two_dimensions():
    parameter = ParameterDefinition("availability", "A", dimension_set_names=("t", "b"))
    csv_text = "t,b1,b2\nt1,1,2\nt2,3,4"
    assert parse_parameter_csv(csv_text, parameter, SETS) == {
        ("t1", "b1"): 1.0, ("t1", "b2"): 2.0, ("t2", "b1"): 3.0, ("t2", "b2"): 4.0,
    }


def test_scalar_and_non_numeric_value():
    scalar = ParameterDefinition("eta", "Eta")
    assert parse_parameter_csv("0.95", scalar, SETS) == {(): 0.95}
    with pytest.raises(ValidationFailure):
        parse_parameter_csv("abc", scalar, SETS)

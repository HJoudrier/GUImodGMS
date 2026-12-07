"""Cas d'usage : lire, remplacer et importer les valeurs d'un paramètre."""

from __future__ import annotations

from guimodgms.application.csv_parsing import parse_parameter_csv
from guimodgms.application.ports.repositories import ParameterValueRepository, StructureRepository
from guimodgms.domain.entities import IndexedValues, ParameterDefinition
from guimodgms.domain.errors import EntityNotFoundError
from guimodgms.domain.validation import validate_indexed_values


class ParameterValueUseCases:
    """Gestion des valeurs saisies pour chaque paramètre."""

    def __init__(
        self, structure_repository: StructureRepository, value_repository: ParameterValueRepository
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository

    def get_parameter_values(self, parameter_name: str) -> tuple[ParameterDefinition, IndexedValues]:
        """Renvoie la définition d'un paramètre et toutes ses valeurs saisies."""
        parameter = self._get_parameter_or_raise(parameter_name)
        return parameter, self._value_repository.get_parameter_values(parameter_name)

    def replace_parameter_values(self, parameter_name: str, values: IndexedValues) -> IndexedValues:
        """Remplace entièrement les valeurs d'un paramètre après validation des index et des nombres."""
        parameter = self._get_parameter_or_raise(parameter_name)
        sets_by_name = {s.name: s for s in self._structure_repository.list_sets()}
        validate_indexed_values(parameter.dimension_set_names, values, sets_by_name)
        self._value_repository.replace_parameter_values(parameter_name, values)
        return values

    def import_parameter_values_from_csv(self, parameter_name: str, csv_text: str) -> IndexedValues:
        """Lit un CSV (voir `parse_parameter_csv`), le valide et remplace les valeurs du paramètre."""
        parameter = self._get_parameter_or_raise(parameter_name)
        sets_by_name = {s.name: s for s in self._structure_repository.list_sets()}
        imported_values = parse_parameter_csv(csv_text, parameter, sets_by_name)
        validate_indexed_values(parameter.dimension_set_names, imported_values, sets_by_name)
        self._value_repository.replace_parameter_values(parameter_name, imported_values)
        return imported_values

    def _get_parameter_or_raise(self, parameter_name: str) -> ParameterDefinition:
        """Renvoie la définition du paramètre ou lève `EntityNotFoundError`."""
        parameter = self._structure_repository.get_parameter(parameter_name)
        if parameter is None:
            raise EntityNotFoundError(f"Paramètre « {parameter_name} » introuvable.")
        return parameter

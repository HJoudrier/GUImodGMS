"""Cas d'usage : scénarios = jeux de valeurs de paramètres nommés, que l'on peut appliquer, comparer et lancer.

Un scénario est une photographie des valeurs saisies. L'appliquer remplace les valeurs actuelles ; le lancer dans un
calcul ne modifie rien (les valeurs du scénario sont transmises telles quelles au modèle).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from guimodgms.application.ports.repositories import ParameterValueRepository, ScenarioRepository, StructureRepository
from guimodgms.domain.entities import IndexedValues, ScenarioDefinition
from guimodgms.domain.errors import EntityNotFoundError, ValidationFailure
from guimodgms.domain.validation import validate_indexed_values

CURRENT_VALUES_REFERENCE = "current"  # désigne « les valeurs actuellement saisies » dans une comparaison
MAX_SCENARIO_LABEL_LENGTH = 120
MAX_DIFFERENCE_EXAMPLES = 5


@dataclass(frozen=True)
class ValueDifferenceExample:
    """Un index dont la valeur diffère (None = absente de ce côté)."""

    index: tuple[str, ...]
    left_value: float | None
    right_value: float | None


@dataclass(frozen=True)
class ParameterDifference:
    """Différence entre deux jeux de valeurs pour un paramètre : nombre de valeurs modifiées, ajoutées, retirées."""

    parameter_name: str
    parameter_label: str
    changed_count: int
    added_count: int  # présentes seulement à droite
    removed_count: int  # présentes seulement à gauche
    examples: list[ValueDifferenceExample] = field(default_factory=list)


@dataclass(frozen=True)
class ScenarioApplyResult:
    """Bilan de l'application d'un scénario aux valeurs actuelles."""

    applied_parameters: list[str]
    ignored_parameters: list[str]  # paramètres du scénario qui n'existent plus dans l'étude


class ScenarioUseCases:
    """Création, mise à jour, application, comparaison et suppression des scénarios."""

    def __init__(
        self,
        structure_repository: StructureRepository,
        value_repository: ParameterValueRepository,
        scenario_repository: ScenarioRepository,
    ) -> None:
        self._structure_repository = structure_repository
        self._value_repository = value_repository
        self._scenario_repository = scenario_repository

    # ------------------------------------------------------------------ lecture

    def list_scenarios(self) -> list[ScenarioDefinition]:
        """Renvoie les scénarios, dans l'ordre de création."""
        return self._scenario_repository.list_scenarios()

    def get_scenario(self, scenario_id: str) -> ScenarioDefinition:
        """Renvoie un scénario ou lève `EntityNotFoundError`."""
        scenario = self._scenario_repository.get_scenario(scenario_id)
        if scenario is None:
            raise EntityNotFoundError(f"Scénario « {scenario_id} » introuvable.")
        return scenario

    # ------------------------------------------------------------------ écriture

    def create_scenario(self, label: str, description: str = "") -> ScenarioDefinition:
        """Crée un scénario à partir des valeurs actuellement saisies."""
        scenario = ScenarioDefinition(
            scenario_id=uuid.uuid4().hex[:12], label=self._clean_label(label), description=description.strip(),
            created_at=datetime.now(timezone.utc), parameter_values=self._capture_current_values(),
        )
        self._scenario_repository.save_scenario(scenario)
        return scenario

    def duplicate_scenario(self, scenario_id: str, label: str) -> ScenarioDefinition:
        """Copie un scénario existant sous un autre nom."""
        source = self.get_scenario(scenario_id)
        copy = ScenarioDefinition(
            scenario_id=uuid.uuid4().hex[:12], label=self._clean_label(label), description=source.description,
            created_at=datetime.now(timezone.utc),
            parameter_values={name: dict(values) for name, values in source.parameter_values.items()},
        )
        self._scenario_repository.save_scenario(copy)
        return copy

    def update_scenario(self, scenario_id: str, label: str, description: str, capture_current: bool) -> ScenarioDefinition:
        """Renomme un scénario ; avec `capture_current`, remplace aussi ses valeurs par les valeurs actuelles."""
        scenario = self.get_scenario(scenario_id)
        scenario.label = self._clean_label(label)
        scenario.description = description.strip()
        if capture_current:
            scenario.parameter_values = self._capture_current_values()
        self._scenario_repository.save_scenario(scenario)
        return scenario

    def delete_scenario(self, scenario_id: str) -> None:
        """Supprime un scénario (les calculs déjà faits gardent son libellé)."""
        self.get_scenario(scenario_id)
        self._scenario_repository.delete_scenario(scenario_id)

    def apply_scenario(self, scenario_id: str) -> ScenarioApplyResult:
        """Remplace les valeurs actuelles de TOUS les paramètres par celles du scénario (après validation complète)."""
        scenario = self.get_scenario(scenario_id)
        valid_values, ignored_parameters = self.validated_values(scenario)
        for parameter in self._structure_repository.list_parameters():
            values = valid_values.get(parameter.name)
            if values:
                self._value_repository.replace_parameter_values(parameter.name, values)
            else:
                self._value_repository.delete_parameter_values(parameter.name)
        return ScenarioApplyResult(applied_parameters=sorted(valid_values), ignored_parameters=ignored_parameters)

    # ------------------------------------------------------------------ valeurs d'un scénario

    def validated_values(self, scenario: ScenarioDefinition) -> tuple[dict[str, IndexedValues], list[str]]:
        """Vérifie les valeurs d'un scénario contre la structure actuelle.

        Renvoie (valeurs des paramètres existants, noms des paramètres disparus). Lève `ValidationFailure` si une valeur
        ne correspond plus aux ensembles (élément supprimé, dimension changée).
        """
        sets_by_name = {s.name: s for s in self._structure_repository.list_sets()}
        parameters_by_name = {p.name: p for p in self._structure_repository.list_parameters()}
        valid_values: dict[str, IndexedValues] = {}
        ignored_parameters: list[str] = []
        for name, values in scenario.parameter_values.items():
            parameter = parameters_by_name.get(name)
            if parameter is None:
                ignored_parameters.append(name)
                continue
            try:
                validate_indexed_values(parameter.dimension_set_names, values, sets_by_name)
            except ValidationFailure as failure:
                raise ValidationFailure(
                    f"Le scénario « {scenario.label} » n'est plus compatible avec l'étude (paramètre « {name} ») : {failure}"
                ) from failure
            valid_values[name] = values
        return valid_values, ignored_parameters

    def load_validated_values(self, scenario_id: str) -> tuple[ScenarioDefinition, dict[str, IndexedValues]]:
        """Renvoie un scénario et ses valeurs validées (utilisé pour lancer un calcul avec ce scénario)."""
        scenario = self.get_scenario(scenario_id)
        return scenario, self.validated_values(scenario)[0]

    # ------------------------------------------------------------------ comparaison

    def compare(self, left_reference: str, right_reference: str) -> list[ParameterDifference]:
        """Compare les valeurs de deux scénarios (ou d'un scénario et des valeurs actuelles, référence « current »)."""
        left, right = self._values_of(left_reference), self._values_of(right_reference)
        labels = {parameter.name: parameter.label for parameter in self._structure_repository.list_parameters()}
        differences = []
        for name in sorted(set(left) | set(right)):
            difference = _compare_parameter(name, labels.get(name, name), left.get(name, {}), right.get(name, {}))
            if difference is not None:
                differences.append(difference)
        return differences

    # ------------------------------------------------------------------ outils internes

    def _values_of(self, reference: str) -> dict[str, IndexedValues]:
        """Valeurs désignées par une référence : « current » ou l'identifiant d'un scénario."""
        if reference == CURRENT_VALUES_REFERENCE:
            return self._capture_current_values()
        return self.get_scenario(reference).parameter_values

    def _capture_current_values(self) -> dict[str, IndexedValues]:
        """Valeurs saisies de chaque paramètre (les paramètres sans valeur sont omis)."""
        captured: dict[str, IndexedValues] = {}
        for parameter in self._structure_repository.list_parameters():
            values = self._value_repository.get_parameter_values(parameter.name)
            if values:
                captured[parameter.name] = dict(values)
        return captured

    @staticmethod
    def _clean_label(label: str) -> str:
        """Vérifie et nettoie le nom d'un scénario."""
        cleaned = label.strip()
        if not cleaned:
            raise ValidationFailure("Un scénario a besoin d'un nom.")
        if len(cleaned) > MAX_SCENARIO_LABEL_LENGTH:
            raise ValidationFailure(f"Nom de scénario trop long (> {MAX_SCENARIO_LABEL_LENGTH} caractères).")
        return cleaned


def _compare_parameter(name: str, label: str, left: IndexedValues, right: IndexedValues) -> ParameterDifference | None:
    """Différence entre deux jeux de valeurs d'un même paramètre ; None s'ils sont identiques."""
    changed = [index for index in left if index in right and left[index] != right[index]]
    removed = [index for index in left if index not in right]
    added = [index for index in right if index not in left]
    if not (changed or removed or added):
        return None
    examples = [
        ValueDifferenceExample(index, left.get(index), right.get(index))
        for index in (changed + removed + added)[:MAX_DIFFERENCE_EXAMPLES]
    ]
    return ParameterDifference(name, label, len(changed), len(added), len(removed), examples)

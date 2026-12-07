"""Construction de la photographie complète de l'étude à transmettre au calcul."""

from __future__ import annotations

from collections.abc import Mapping

from guimodgms.application.ports.repositories import ParameterValueRepository, StructureRepository
from guimodgms.domain.entities import IndexedValues, StudySnapshot
from guimodgms.domain.validation import cartesian_product_size, iterate_full_domain


def build_study_snapshot(
    structure_repository: StructureRepository,
    value_repository: ParameterValueRepository,
    values_override: Mapping[str, IndexedValues] | None = None,
) -> StudySnapshot:
    """Rassemble structure et valeurs ; applique la valeur par défaut des paramètres aux combinaisons non saisies.

    Une valeur par défaut est appliquée seulement si elle est renseignée et non nulle
    (en GAMS, une valeur absente vaut déjà 0).
    Avec `values_override` (valeurs d'un scénario), ces valeurs remplacent celles du dépôt : les paramètres qui n'y figurent
    pas n'ont aucune valeur saisie.
    """
    sets = structure_repository.list_sets()
    sets_by_name = {s.name: s for s in sets}
    parameters = structure_repository.list_parameters()

    parameter_values = {}
    for parameter in parameters:
        if values_override is not None:
            entered_values = dict(values_override.get(parameter.name, {}))
        else:
            entered_values = dict(value_repository.get_parameter_values(parameter.name))
        default_value = parameter.default_value
        if default_value not in (None, 0.0):
            if cartesian_product_size(parameter.dimension_set_names, sets_by_name) > 0:
                for index_tuple in iterate_full_domain(parameter.dimension_set_names, sets_by_name):
                    entered_values.setdefault(index_tuple, default_value)
        parameter_values[parameter.name] = entered_values

    return StudySnapshot(
        sets=sets,
        components=structure_repository.list_components(),
        parameters=parameters,
        outputs=structure_repository.list_outputs(),
        parameter_values=parameter_values,
    )

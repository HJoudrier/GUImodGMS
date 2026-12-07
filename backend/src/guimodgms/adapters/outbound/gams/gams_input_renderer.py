"""Génère le fichier d'entrée GAMS (.inc) décrivant les ensembles et les paramètres saisis dans l'interface.

Le modèle GAMS existant l'inclut avec : $include "%interface_data%"
"""

from __future__ import annotations

from guimodgms.domain.entities import (
    IndexedValues,
    ParameterDefinition,
    SetDefinition,
    StudySnapshot,
)
from guimodgms.domain.validation import sort_sets_parents_first


def quote_gams_text(text: str) -> str:
    """Met un texte entre apostrophes pour GAMS (les apostrophes internes sont remplacées)."""
    return "'" + text.replace("'", " ").replace("\n", " ") + "'"


def format_gams_number(value: float) -> str:
    """Écrit un nombre avec 15 chiffres significatifs, sans exposant inutile."""
    return format(value, ".15g")


class GamsIncludeFileRenderer:
    """Implémente le port `ModelInputRenderer` pour GAMS."""

    def render(self, snapshot: StudySnapshot) -> str:
        """Construit le texte complet du fichier .inc : ensembles (parents d'abord) puis paramètres."""
        text_lines = [
            "* ------------------------------------------------------------------",
            "* Fichier généré automatiquement par GUImodGMS. Ne pas modifier à la main.",
            "* ------------------------------------------------------------------",
            "$onEmpty",
            "",
        ]
        for set_definition in sort_sets_parents_first(snapshot.sets):
            text_lines.extend(self._render_set(set_definition))
        text_lines.append("")
        for parameter in snapshot.parameters:
            text_lines.extend(self._render_parameter(parameter, snapshot.parameter_values.get(parameter.name, {})))
        text_lines.extend(["", "$offEmpty", ""])
        return "\n".join(text_lines)

    @staticmethod
    def _render_set(set_definition: SetDefinition) -> list[str]:
        """Déclare un ensemble, un sous-ensemble ou un ensemble multidimensionnel avec ses éléments / n-uplets."""
        if set_definition.is_multidimensional:
            domain_text = f"({','.join(set_definition.dimension_set_names)})"
            element_lines = ["  " + ".".join(quote_gams_text(element) for element in member) for member in set_definition.tuples]
        else:
            domain_text = f"({set_definition.parent_set_name})" if set_definition.parent_set_name else ""
            element_lines = [f"  {quote_gams_text(element)}" for element in set_definition.elements]
        return [
            f"Set {set_definition.name}{domain_text} {quote_gams_text(set_definition.label)} /",
            *element_lines,
            "/;",
        ]

    @staticmethod
    def _render_parameter(parameter: ParameterDefinition, values: IndexedValues) -> list[str]:
        """Déclare un scalaire ou un paramètre indexé avec ses valeurs saisies."""
        label_text = quote_gams_text(parameter.label)
        if parameter.is_scalar:
            if () in values:
                return [f"Scalar {parameter.name} {label_text} / {format_gams_number(values[()])} /;"]
            return [
                f"* ATTENTION : aucune valeur saisie pour {parameter.name}, 0 par défaut.",
                f"Scalar {parameter.name} {label_text} / 0 /;",
            ]
        domain_text = ",".join(parameter.dimension_set_names)
        value_lines = [
            f"  {'.'.join(quote_gams_text(element) for element in index_tuple)} {format_gams_number(value)}"
            for index_tuple, value in values.items()
        ]
        return [f"Parameter {parameter.name}({domain_text}) {label_text} /", *value_lines, "/;"]

"""Format XML d'échange d'un composant (enregistrer / charger un composant dans un fichier).

Exemple (abrégé) :

    <guimodgms-component version="1" includes-values="false">
      <component name="battery" label="Stockage batteries" color="#22C55E"><description>…</description></component>
      <sets>
        <set name="bess_units" label="Batteries" time-axis="false">
          <elements><element>BESS_1</element><element>BESS_2</element></elements>
        </set>
      </sets>
      <parameters>
        <parameter name="bess_power_max" label="Puissance max" unit="kW" default="">
          <dimensions><dimension set="bess_units"/></dimensions>
          <values><value index="BESS_1">40</value></values>          <!-- seulement si includes-values="true" -->
        </parameter>
      </parameters>
      <outputs>
        <output name="bess_state_of_charge" label="Énergie stockée" unit="kWh">
          <dimensions><dimension set="bess_units"/><dimension set="t"/></dimensions>
        </output>
      </outputs>
    </guimodgms-component>

Sous-composants (facultatif) : un bloc <subcomponents> contient des <component name label color parent="…"/> ;
un <parameter>/<output> se rattache à l'un d'eux avec l'attribut component="…" (sinon : le composant principal).
Les index d'une valeur sont séparés par des virgules (interdites dans les éléments d'ensemble) ; vide pour un scalaire.
Sécurité : tout DOCTYPE / ENTITY est refusé (pas d'expansion d'entités) et la taille du fichier est plafonnée.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ElementTree

from guimodgms.domain.entities import (
    ComponentDefinition,
    ComponentPackage,
    IndexedValues,
    OutputDefinition,
    ParameterDefinition,
    SetDefinition,
)
from guimodgms.domain.errors import ValidationFailure

ROOT_TAG = "guimodgms-component"
FORMAT_VERSION = "1"
MAX_XML_CHARACTERS = 50_000_000
# Caractères interdits en XML 1.0 : on les retire à l'écriture plutôt que de produire un fichier illisible.
XML_INVALID_CHARACTERS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
FORBIDDEN_DECLARATIONS = re.compile(r"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)


def _clean(text: str) -> str:
    """Retire les caractères non représentables en XML."""
    return XML_INVALID_CHARACTERS.sub("", text)


def _format_number(value: float) -> str:
    """Écrit un nombre sans perte (repr Python = aller-retour exact)."""
    return repr(float(value))


class XmlComponentPackageSerializer:
    """Implémente le port `ComponentPackageSerializer` en XML."""

    # ------------------------------------------------------------------ écriture

    def to_text(self, package: ComponentPackage) -> str:
        """Construit le document XML (indenté, UTF-8) d'un composant échangeable."""
        root = ElementTree.Element(ROOT_TAG, {
            "version": FORMAT_VERSION, "includes-values": "true" if package.includes_values else "false",
        })
        component = ElementTree.SubElement(root, "component", {
            "name": package.component.name, "label": _clean(package.component.label), "color": package.component.color,
        })
        self._add_description(component, package.component.description)

        if package.sub_components:
            sub_components_element = ElementTree.SubElement(root, "subcomponents")
            for sub_component in package.sub_components:
                sub_element = ElementTree.SubElement(sub_components_element, "component", {
                    "name": sub_component.name, "label": _clean(sub_component.label), "color": sub_component.color,
                    "parent": sub_component.parent_component_name or package.component.name,
                })
                self._add_description(sub_element, sub_component.description)

        sets_element = ElementTree.SubElement(root, "sets")
        for set_definition in package.sets:
            attributes = {"name": set_definition.name, "label": _clean(set_definition.label),
                          "time-axis": "true" if set_definition.is_time_axis else "false"}
            if set_definition.parent_set_name:
                attributes["parent"] = set_definition.parent_set_name
            set_element = ElementTree.SubElement(sets_element, "set", attributes)
            self._add_description(set_element, set_definition.description)
            elements_element = ElementTree.SubElement(set_element, "elements")
            for element in set_definition.elements:
                ElementTree.SubElement(elements_element, "element").text = _clean(element)

        parameters_element = ElementTree.SubElement(root, "parameters")
        for parameter in package.parameters:
            attributes = {"name": parameter.name, "label": _clean(parameter.label), "unit": _clean(parameter.unit),
                          "default": "" if parameter.default_value is None else _format_number(parameter.default_value)}
            if parameter.component_name not in (None, package.component.name):
                attributes["component"] = parameter.component_name
            parameter_element = ElementTree.SubElement(parameters_element, "parameter", attributes)
            self._add_description(parameter_element, parameter.description)
            self._add_dimensions(parameter_element, parameter.dimension_set_names)
            if package.includes_values:
                values_element = ElementTree.SubElement(parameter_element, "values")
                for index_tuple, value in package.parameter_values.get(parameter.name, {}).items():
                    value_element = ElementTree.SubElement(values_element, "value", {"index": ",".join(index_tuple)})
                    value_element.text = _format_number(value)

        outputs_element = ElementTree.SubElement(root, "outputs")
        for output in package.outputs:
            output_attributes = {"name": output.name, "label": _clean(output.label), "unit": _clean(output.unit)}
            if output.component_name not in (None, package.component.name):
                output_attributes["component"] = output.component_name
            output_element = ElementTree.SubElement(outputs_element, "output", output_attributes)
            self._add_description(output_element, output.description)
            self._add_dimensions(output_element, output.dimension_set_names)

        ElementTree.indent(root, space="  ")
        return ElementTree.tostring(root, encoding="unicode", xml_declaration=False).join(
            ['<?xml version="1.0" encoding="UTF-8"?>\n', "\n"]
        )

    @staticmethod
    def _add_description(parent: ElementTree.Element, description: str) -> None:
        """Ajoute un sous-élément <description> s'il y a un texte."""
        if description:
            ElementTree.SubElement(parent, "description").text = _clean(description)

    @staticmethod
    def _add_dimensions(parent: ElementTree.Element, dimension_set_names: tuple[str, ...]) -> None:
        """Ajoute la liste ordonnée des ensembles sur lesquels l'élément est défini."""
        dimensions_element = ElementTree.SubElement(parent, "dimensions")
        for set_name in dimension_set_names:
            ElementTree.SubElement(dimensions_element, "dimension", {"set": set_name})

    # ------------------------------------------------------------------ lecture

    def from_text(self, text: str) -> ComponentPackage:
        """Lit un document XML ; toute anomalie est signalée par un `ValidationFailure` en français."""
        if len(text) > MAX_XML_CHARACTERS:
            raise ValidationFailure("Fichier XML trop volumineux.")
        if FORBIDDEN_DECLARATIONS.search(text):
            raise ValidationFailure("Fichier XML refusé : les déclarations DOCTYPE et ENTITY ne sont pas autorisées.")
        try:
            root = ElementTree.fromstring(text.lstrip("﻿"))
        except ElementTree.ParseError as error:
            raise ValidationFailure(f"Fichier XML invalide : {error}.") from error
        if root.tag != ROOT_TAG:
            raise ValidationFailure(f"Ce fichier n'est pas un composant GUImodGMS (élément racine « {root.tag} »).")
        if root.get("version") != FORMAT_VERSION:
            raise ValidationFailure(f"Version de format non prise en charge : « {root.get('version')} » (attendue : {FORMAT_VERSION}).")

        component_element = root.find("component")
        if component_element is None:
            raise ValidationFailure("Le fichier ne contient pas d'élément <component>.")
        component = ComponentDefinition(
            name=self._attribute(component_element, "name"), label=self._attribute(component_element, "label"),
            description=self._description(component_element), color=component_element.get("color", "#38BDF8"),
        )
        includes_values = root.get("includes-values") == "true"
        sub_components = [
            ComponentDefinition(
                name=self._attribute(element, "name"), label=element.get("label") or self._attribute(element, "name"),
                description=self._description(element), color=element.get("color", "#38BDF8"),
                parent_component_name=(element.get("parent") or "").strip() or component.name,
            )
            for element in root.findall("subcomponents/component")
        ]
        known_component_names = {component.name, *(c.name for c in sub_components)}

        def owner_of(element: ElementTree.Element) -> str:
            """Composant auquel se rattache un paramètre ou une sortie (le principal par défaut)."""
            owner_name = (element.get("component") or "").strip() or component.name
            if owner_name not in known_component_names:
                raise ValidationFailure(f"« {element.get('name')} » référence le composant inconnu « {owner_name} ».")
            return owner_name

        sets = [self._read_set(element) for element in root.findall("sets/set")]
        parameters, parameter_values = [], {}
        for element in root.findall("parameters/parameter"):
            parameter = ParameterDefinition(
                name=self._attribute(element, "name"), label=element.get("label") or self._attribute(element, "name"),
                unit=element.get("unit", ""), description=self._description(element),
                dimension_set_names=self._dimensions(element), component_name=owner_of(element),
                default_value=self._optional_number(element.get("default"), f"valeur par défaut de {element.get('name')}"),
            )
            parameters.append(parameter)
            if includes_values:
                parameter_values[parameter.name] = self._read_values(element, parameter)
        outputs = [
            OutputDefinition(
                name=self._attribute(element, "name"), label=element.get("label") or self._attribute(element, "name"),
                unit=element.get("unit", ""), description=self._description(element),
                dimension_set_names=self._dimensions(element), component_name=owner_of(element),
            )
            for element in root.findall("outputs/output")
        ]
        return ComponentPackage(
            component=component, sets=sets, sub_components=sub_components, parameters=parameters, outputs=outputs,
            parameter_values=parameter_values, includes_values=includes_values,
        )

    @staticmethod
    def _attribute(element: ElementTree.Element, name: str) -> str:
        """Attribut obligatoire non vide."""
        value = element.get(name)
        if value is None or value.strip() == "":
            raise ValidationFailure(f"Attribut « {name} » manquant sur <{element.tag}>.")
        return value.strip()

    @staticmethod
    def _description(element: ElementTree.Element) -> str:
        """Texte du sous-élément <description> (vide s'il n'existe pas)."""
        description = element.find("description")
        return (description.text or "").strip() if description is not None else ""

    def _dimensions(self, element: ElementTree.Element) -> tuple[str, ...]:
        """Ensembles de définition, dans l'ordre du fichier."""
        return tuple(self._attribute(dimension, "set") for dimension in element.findall("dimensions/dimension"))

    def _read_set(self, element: ElementTree.Element) -> SetDefinition:
        """Lit un <set> et ses éléments."""
        return SetDefinition(
            name=self._attribute(element, "name"), label=element.get("label") or self._attribute(element, "name"),
            elements=tuple((e.text or "").strip() for e in element.findall("elements/element")),
            parent_set_name=(element.get("parent") or "").strip() or None,
            is_time_axis=element.get("time-axis") == "true", description=self._description(element),
        )

    def _read_values(self, element: ElementTree.Element, parameter: ParameterDefinition) -> IndexedValues:
        """Lit les <value index="a,b">nombre</value> d'un paramètre."""
        values: IndexedValues = {}
        dimension_count = len(parameter.dimension_set_names)
        for value_element in element.findall("values/value"):
            index_text = value_element.get("index", "")
            index_tuple = tuple(part.strip() for part in index_text.split(",")) if dimension_count > 0 else ()
            number = self._optional_number(value_element.text, f"valeur de {parameter.name}")
            if number is None:
                raise ValidationFailure(f"Valeur vide pour l'index « {index_text} » du paramètre « {parameter.name} ».")
            if index_tuple in values:
                raise ValidationFailure(f"Index en double « {index_text} » pour le paramètre « {parameter.name} ».")
            values[index_tuple] = number
        return values

    @staticmethod
    def _optional_number(text: str | None, description: str) -> float | None:
        """Nombre fini, ou None si le texte est vide."""
        if text is None or text.strip() == "":
            return None
        try:
            number = float(text.strip())
        except ValueError as error:
            raise ValidationFailure(f"Nombre invalide pour {description} : « {text.strip()} ».") from error
        if not math.isfinite(number):
            raise ValidationFailure(f"Nombre non fini pour {description}.")
        return number

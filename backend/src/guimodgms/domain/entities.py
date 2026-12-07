"""Entités du domaine : la description de l'étude (ensembles, composants, paramètres, sorties) et des calculs.

Aucune dépendance externe : ce module ne connaît ni la base de données, ni HTTP, ni GAMS.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

# Une valeur indexée associe un tuple d'éléments d'ensembles à un nombre.
# Exemple pour Pmax(b) : {("BESS_1",): 50.0, ("BESS_2",): 80.0}
# Exemple pour availability(b, t) : {("BESS_1", "t01"): 1.0, ...}
# Pour un scalaire, la clé est le tuple vide : {(): 0.95}
IndexedValues = dict[tuple[str, ...], float]


@dataclass(frozen=True)
class SetDefinition:
    """Un ensemble GAMS (ex. t = pas de temps, b = batteries).

    - `parent_set_name` non vide : l'ensemble est un sous-ensemble de cet ensemble parent.
    - `is_time_axis` : cet ensemble sert d'axe des abscisses pour les séries temporelles.
    - `dimension_set_names` non vide (au moins 2) : ensemble MULTIDIMENSIONNEL (relation, ex. `map(i,j)`).
      Ses membres sont alors des n-uplets dans `tuples` (un élément par ensemble de définition) et `elements` reste vide.
      Un tel ensemble ne peut ni avoir de parent, ni être axe de temps, ni servir de dimension à un paramètre.
    """

    name: str
    label: str
    elements: tuple[str, ...]
    parent_set_name: str | None = None
    is_time_axis: bool = False
    description: str = ""
    dimension_set_names: tuple[str, ...] = ()
    tuples: tuple[tuple[str, ...], ...] = ()

    @property
    def is_multidimensional(self) -> bool:
        """Vrai pour une relation définie sur plusieurs ensembles."""
        return len(self.dimension_set_names) > 0


@dataclass(frozen=True)
class ComponentDefinition:
    """Un composant = un regroupement visuel de paramètres et de sorties qui agissent sur un même périmètre."""

    name: str
    label: str
    description: str = ""
    color: str = "#38BDF8"
    # Sous-composant facultatif : nom du composant parent (None = composant de premier niveau).
    parent_component_name: str | None = None


@dataclass(frozen=True)
class ParameterDefinition:
    """Un paramètre d'entrée du modèle GAMS.

    `dimension_set_names` donne les ensembles sur lesquels il est défini, dans l'ordre :
    - ()            : scalaire (ex. rendement commun à tout le système)
    - ("b",)        : une valeur par élément de l'ensemble b (ex. Pmax par batterie)
    - ("b", "t")    : une valeur par couple (batterie, pas de temps) ; série temporelle par batterie
    - ("t",)        : une série temporelle commune
    """

    name: str
    label: str
    unit: str = ""
    description: str = ""
    dimension_set_names: tuple[str, ...] = ()
    component_name: str | None = None
    default_value: float | None = None

    @property
    def is_scalar(self) -> bool:
        """Vrai si le paramètre n'a aucune dimension (une seule valeur)."""
        return len(self.dimension_set_names) == 0


@dataclass(frozen=True)
class OutputDefinition:
    """Un résultat que l'on souhaite récupérer après le calcul (variable, paramètre ou indicateur GAMS)."""

    name: str
    label: str
    unit: str = ""
    description: str = ""
    dimension_set_names: tuple[str, ...] = ()
    component_name: str | None = None


class RunStatus(str, Enum):
    """Cycle de vie d'un calcul."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class RunSettings:
    """Réglages d'exécution du calcul, modifiables depuis l'interface.

    - `runner_kind` : "demo" (simulation simplifiée intégrée) ou "gams_cli" (GAMS réel en ligne de commande).
    - `model_file_path` : chemin du fichier .gms existant du modèle.
    """

    runner_kind: str = "demo"
    gams_executable_path: str = "gams"
    gdxdump_executable_path: str = "gdxdump"
    model_file_path: str = ""
    extra_gams_arguments: str = ""


@dataclass(frozen=True)
class RunRecord:
    """Trace d'un calcul : statut, journaux, horodatages."""

    run_id: str
    label: str
    status: RunStatus
    runner_kind: str
    created_at: datetime
    finished_at: datetime | None = None
    log_text: str = ""
    error_message: str = ""


@dataclass
class StudySnapshot:
    """Photographie complète de l'étude à un instant donné, transmise au calcul.

    Contient la structure (ensembles, composants, définitions) et toutes les valeurs saisies.
    """

    sets: list[SetDefinition] = field(default_factory=list)
    components: list[ComponentDefinition] = field(default_factory=list)
    parameters: list[ParameterDefinition] = field(default_factory=list)
    outputs: list[OutputDefinition] = field(default_factory=list)
    parameter_values: dict[str, IndexedValues] = field(default_factory=dict)


@dataclass
class ComponentPackage:
    """Contenu échangeable d'un composant : de quoi le recréer dans une autre étude (export/import).

    Contient le composant, ses paramètres et sorties, et les ensembles dont ils dépendent (parents compris).
    Les valeurs saisies sont facultatives (`includes_values`).
    """

    component: ComponentDefinition
    sets: list[SetDefinition] = field(default_factory=list)
    # Sous-composants (tous niveaux) emportés avec le composant, parents avant enfants.
    sub_components: list[ComponentDefinition] = field(default_factory=list)
    parameters: list[ParameterDefinition] = field(default_factory=list)
    outputs: list[OutputDefinition] = field(default_factory=list)
    parameter_values: dict[str, IndexedValues] = field(default_factory=dict)
    includes_values: bool = False


@dataclass(frozen=True)
class GdxSetSymbol:
    """Ensemble à une dimension lu dans / écrit vers un fichier GDX."""

    name: str
    description: str
    # « * » (univers) ou nom de l'ensemble parent déclaré comme domaine.
    parent_name: str
    elements: tuple[str, ...]


@dataclass(frozen=True)
class GdxRelationSymbol:
    """Ensemble multidimensionnel (ex. `map(i,j)`) lu dans / écrit vers un fichier GDX."""

    name: str
    description: str
    domain_names: tuple[str, ...]  # un nom d'ensemble par dimension, ou « * » si le domaine n'est pas typé
    tuples: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class GdxDataSymbol:
    """Paramètre, ou variable (valeur « level » seulement), lu dans / écrit vers un fichier GDX."""

    name: str
    kind: str  # "parameter" | "variable"
    description: str
    domain_names: tuple[str, ...]  # un nom d'ensemble par dimension, ou « * » si le domaine n'est pas typé
    records: dict[tuple[str, ...], float]


@dataclass(frozen=True)
class GdxUnsupportedSymbol:
    """Symbole d'un GDX que l'application ne sait pas importer (équation, ensemble multidimensionnel, alias…)."""

    name: str
    kind: str
    reason: str


@dataclass
class GdxContent:
    """Contenu utile d'un fichier GDX."""

    sets: list[GdxSetSymbol] = field(default_factory=list)
    relations: list[GdxRelationSymbol] = field(default_factory=list)
    data_symbols: list[GdxDataSymbol] = field(default_factory=list)
    # Alias GAMS (nom -> ensemble visé, ou « * ») : un domaine qui cite un alias désigne en fait l'ensemble visé.
    aliases: dict[str, str] = field(default_factory=dict)
    unsupported: list[GdxUnsupportedSymbol] = field(default_factory=list)

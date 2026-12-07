"""Ports sortants liés au calcul."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from guimodgms.domain.entities import IndexedValues, RunSettings, StudySnapshot


@dataclass
class RunnerResult:
    """Résultat d'un calcul : valeurs par nom de sortie et journal d'exécution lisible."""

    output_values_by_name: dict[str, IndexedValues] = field(default_factory=dict)
    log_text: str = ""


class OptimizationRunner(Protocol):
    """Exécute le modèle sur une photographie de l'étude et renvoie les sorties demandées."""

    def run(
        self, snapshot: StudySnapshot, settings: RunSettings, working_directory: Path
    ) -> RunnerResult:
        """Lance le calcul dans `working_directory`. Lève `OptimizationFailedError` en cas d'échec."""
        ...


class ModelInputRenderer(Protocol):
    """Transforme la photographie de l'étude en texte d'entrée du modèle (fichier .inc GAMS)."""

    def render(self, snapshot: StudySnapshot) -> str: ...

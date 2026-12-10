"""Port sortant : conversion d'un projet complet vers/depuis un texte (le format JSON est un adaptateur)."""

from __future__ import annotations

from typing import Protocol

from guimodgms.domain.entities import ProjectContent


class ProjectSerializer(Protocol):
    """Écrit et lit un `ProjectContent` sous forme de texte."""

    def to_text(self, content: ProjectContent) -> str:
        """Produit le texte complet du fichier de projet."""
        ...

    def from_text(self, text: str) -> ProjectContent:
        """Reconstruit un projet. Lève `ValidationFailure` avec un message lisible si le texte n'est pas un projet lisible."""
        ...

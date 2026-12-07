"""Port sortant : conversion d'un composant échangeable vers/depuis un texte (le format XML est un adaptateur)."""

from __future__ import annotations

from typing import Protocol

from guimodgms.domain.entities import ComponentPackage


class ComponentPackageSerializer(Protocol):
    """Écrit et lit un `ComponentPackage` sous forme de texte."""

    def to_text(self, package: ComponentPackage) -> str:
        """Produit le texte complet du fichier d'échange."""
        ...

    def from_text(self, text: str) -> ComponentPackage:
        """Reconstruit un composant échangeable. Lève `ValidationFailure` avec un message lisible si le texte est invalide."""
        ...

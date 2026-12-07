"""Port sortant : lecture et écriture de fichiers GDX (format binaire de GAMS)."""

from __future__ import annotations

from typing import Protocol

from guimodgms.domain.entities import GdxContent


class GdxFileGateway(Protocol):
    """Convertit le contenu d'un fichier GDX vers/depuis des structures du domaine."""

    def read(self, gdx_bytes: bytes) -> GdxContent:
        """Lit un fichier GDX complet. Lève `ValidationFailure` si le fichier est illisible
        et `ExternalToolUnavailableError` si la bibliothèque GAMS nécessaire est absente."""
        ...

    def write(self, content: GdxContent) -> bytes:
        """Produit les octets d'un fichier GDX contenant ces ensembles, paramètres et variables."""
        ...

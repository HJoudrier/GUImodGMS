"""Erreurs métier. Les adaptateurs (HTTP, etc.) les traduisent dans leur propre langage."""


class DomainError(Exception):
    """Classe de base de toutes les erreurs métier de l'application."""


class EntityNotFoundError(DomainError):
    """Un ensemble, composant, paramètre, sortie ou calcul demandé n'existe pas."""


class ValidationFailure(DomainError):
    """Les données fournies ne respectent pas une règle métier (nom invalide, valeur hors ensemble...)."""


class ConflictError(DomainError):
    """L'opération est impossible car d'autres éléments en dépendent (ex. supprimer un ensemble utilisé)."""


class OptimizationFailedError(DomainError):
    """Le calcul (GAMS ou démo) s'est terminé en erreur. Le message contient la cause lisible."""

    def __init__(self, message: str, log_text: str = "") -> None:
        super().__init__(message)
        self.log_text = log_text


class ExternalToolUnavailableError(DomainError):
    """Un outil ou une bibliothèque externe nécessaire (ex. GAMS Transfer pour les fichiers GDX) est absent ou inutilisable."""

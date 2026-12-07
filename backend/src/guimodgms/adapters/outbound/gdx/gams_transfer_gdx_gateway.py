"""Lecture/écriture de fichiers GDX avec la bibliothèque officielle « GAMS Transfer » (paquet `gamsapi[transfer]`).

Elle n'exige pas de licence GAMS, seulement un dossier système GAMS (qui contient la bibliothèque GDX). Ordre de recherche :
1. le dossier de l'exécutable GAMS configuré dans les réglages de calcul ;
2. le dossier de la commande `gams` trouvée dans le PATH ;
3. le paquet pip `gamspy_base` s'il est installé (solution sans installation de GAMS) ;
4. la détection automatique de GAMS Transfer.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from guimodgms.domain.entities import GdxContent, GdxDataSymbol, GdxRelationSymbol, GdxSetSymbol, GdxUnsupportedSymbol
from guimodgms.domain.errors import ExternalToolUnavailableError, ValidationFailure

UNIVERSE = "*"
MAX_DESCRIPTION_LENGTH = 255
INSTALL_HINT = (
    "Pour lire et écrire des fichiers GDX, installez GAMS Transfer : "
    "« py -m pip install gamsapi[transfer] » (Windows) ou « pip install gamsapi[transfer] ». "
    "Sans installation de GAMS, ajoutez aussi « gamspy_base »."
)


class GamsTransferGdxGateway:
    """Implémente le port `GdxFileGateway`."""

    def __init__(self, configured_gams_executable: Callable[[], str] | None = None) -> None:
        """`configured_gams_executable` renvoie le chemin de l'exécutable GAMS des réglages (relu à chaque appel)."""
        self._configured_gams_executable = configured_gams_executable or (lambda: "")

    # ------------------------------------------------------------------ outils

    def _import_transfer_module(self):
        """Importe `gams.transfer` ou explique comment l'installer."""
        try:
            import gams.transfer as gams_transfer  # noqa: PLC0415 - import tardif : dépendance facultative
        except ImportError as error:
            raise ExternalToolUnavailableError(f"Bibliothèque GAMS Transfer introuvable. {INSTALL_HINT}") from error
        return gams_transfer

    def _candidate_system_directories(self) -> list[str | None]:
        """Dossiers système GAMS à essayer, du plus fiable au moins fiable."""
        candidates: list[str | None] = []
        for executable in (self._configured_gams_executable(), "gams"):
            resolved = shutil.which(executable) if executable else None
            if resolved:
                candidates.append(str(Path(resolved).resolve().parent))
        try:
            import gamspy_base  # noqa: PLC0415

            candidates.append(str(gamspy_base.directory))
        except ImportError:
            pass
        candidates.append(None)  # détection automatique
        return candidates

    def _new_container(self, gams_transfer, source_path: str | None = None):
        """Crée un conteneur GAMS Transfer avec le premier dossier système GAMS utilisable."""
        last_error: Exception | None = None
        for system_directory in self._candidate_system_directories():
            try:
                arguments = {} if system_directory is None else {"system_directory": system_directory}
                return gams_transfer.Container(source_path, **arguments) if source_path else gams_transfer.Container(**arguments)
            except ValueError as error:  # dossier GAMS introuvable : on essaie le suivant
                last_error = error
            except Exception as error:  # noqa: BLE001 - fichier GDX corrompu, etc.
                raise ValidationFailure(f"Fichier GDX illisible : {error}") from error
        raise ExternalToolUnavailableError(f"Aucune installation GAMS utilisable ({last_error}). {INSTALL_HINT}")

    # ------------------------------------------------------------------ lecture

    def read(self, gdx_bytes: bytes) -> GdxContent:
        """Lit un fichier GDX : ensembles 1-D, paramètres, variables (niveau) ; le reste est listé comme non pris en charge."""
        gams_transfer = self._import_transfer_module()
        with tempfile.TemporaryDirectory() as temporary_directory:
            gdx_path = Path(temporary_directory) / "input.gdx"
            gdx_path.write_bytes(gdx_bytes)
            container = self._new_container(gams_transfer, str(gdx_path))
            content = GdxContent()
            for name, symbol in container.data.items():
                kind = type(symbol).__name__
                try:
                    if kind == "Set":
                        self._read_set(name, symbol, content)
                    elif kind in ("Alias", "UniverseAlias"):
                        content.aliases[name] = self._alias_target(symbol, kind)
                    elif kind in ("Parameter", "Variable"):
                        content.data_symbols.append(self._read_data_symbol(name, symbol, kind))
                    else:
                        content.unsupported.append(GdxUnsupportedSymbol(name, kind.lower(), self._unsupported_reason(kind)))
                except Exception as error:  # noqa: BLE001 - un symbole illisible n'empêche pas de lire les autres
                    content.unsupported.append(GdxUnsupportedSymbol(name, kind.lower(), f"lecture impossible : {error}"))
            return content

    @staticmethod
    def _unsupported_reason(kind: str) -> str:
        """Message expliquant pourquoi un type de symbole GDX n'est pas importé."""
        return {
            "Equation": "les équations ne sont pas importées",
        }.get(kind, f"type « {kind} » non pris en charge")

    @staticmethod
    def _description(symbol) -> str:
        """Texte explicatif du symbole (vide si absent)."""
        return str(getattr(symbol, "description", "") or "")

    @staticmethod
    def _alias_target(symbol, kind: str) -> str:
        """Nom de l'ensemble désigné par un alias (« * » pour l'alias de l'univers)."""
        if kind == "UniverseAlias":
            return UNIVERSE
        return str(getattr(symbol.alias_with, "name", UNIVERSE))

    def _read_set(self, name: str, symbol, content: GdxContent) -> None:
        """Ajoute un ensemble 1-D, ou un ensemble multidimensionnel ; un ensemble sans dimension n'est pas pris en charge."""
        if symbol.dimension == 0:
            content.unsupported.append(GdxUnsupportedSymbol(name, "set", "ensemble sans dimension (scalaire) non pris en charge"))
            return
        if symbol.dimension > 1:
            records = symbol.records
            members = () if records is None else tuple(
                tuple(str(cell) for cell in row) for row in records.iloc[:, : symbol.dimension].itertuples(index=False, name=None)
            )
            content.relations.append(GdxRelationSymbol(name, self._description(symbol), tuple(symbol.domain_names), members))
            return
        records = symbol.records
        elements = () if records is None else tuple(str(element) for element in records.iloc[:, 0])
        parent_name = symbol.domain_names[0] if symbol.domain_names else UNIVERSE
        content.sets.append(GdxSetSymbol(name, self._description(symbol), parent_name, elements))

    def _read_data_symbol(self, name: str, symbol, kind: str) -> GdxDataSymbol:
        """Lit les enregistrements d'un paramètre (colonne « value ») ou d'une variable (colonne « level »)."""
        value_column = "value" if kind == "Parameter" else "level"
        dimension = symbol.dimension
        records_by_index: dict[tuple[str, ...], float] = {}
        if symbol.records is not None:
            index_columns = [symbol.records.iloc[:, position].astype(str).tolist() for position in range(dimension)]
            values = symbol.records[value_column].astype(float).tolist()
            for row_number, value in enumerate(values):
                records_by_index[tuple(column[row_number] for column in index_columns)] = value
        return GdxDataSymbol(
            name=name, kind=kind.lower(), description=self._description(symbol),
            domain_names=tuple(symbol.domain_names), records=records_by_index,
        )

    # ------------------------------------------------------------------ écriture

    def write(self, content: GdxContent) -> bytes:
        """Écrit un fichier GDX : ensembles (parents d'abord), puis paramètres et variables."""
        gams_transfer = self._import_transfer_module()
        container = self._new_container(gams_transfer)
        sets_by_name = {}
        for set_symbol in self._sets_parents_first(content.sets):
            parent = sets_by_name.get(set_symbol.parent_name)
            sets_by_name[set_symbol.name] = container.addSet(
                set_symbol.name, domain=[parent if parent is not None else UNIVERSE],
                records=list(set_symbol.elements) or None, description=set_symbol.description[:MAX_DESCRIPTION_LENGTH],
            )
        for relation in content.relations:
            container.addSet(
                relation.name, domain=[sets_by_name.get(name, UNIVERSE) for name in relation.domain_names],
                records=list(relation.tuples) or None, description=relation.description[:MAX_DESCRIPTION_LENGTH],
            )
        for data_symbol in content.data_symbols:
            domain = [sets_by_name.get(name, UNIVERSE) for name in data_symbol.domain_names]
            if data_symbol.kind == "variable":
                self._add_variable(gams_transfer, container, data_symbol, domain)
            else:
                records = [(*index, value) for index, value in data_symbol.records.items()] or None
                if records is not None and not domain:
                    records = records[0][-1]  # scalaire : la valeur seule
                container.addParameter(
                    data_symbol.name, domain=domain, records=records, description=data_symbol.description[:MAX_DESCRIPTION_LENGTH]
                )
        with tempfile.TemporaryDirectory() as temporary_directory:
            gdx_path = Path(temporary_directory) / "output.gdx"
            try:
                container.write(str(gdx_path))
            except Exception as error:  # noqa: BLE001
                raise ValidationFailure(f"Écriture du fichier GDX impossible : {error}") from error
            return gdx_path.read_bytes()

    @staticmethod
    def _add_variable(gams_transfer, container, data_symbol: GdxDataSymbol, domain: list) -> None:
        """Ajoute une variable dont seul le niveau est renseigné."""
        description = data_symbol.description[:MAX_DESCRIPTION_LENGTH]
        if not data_symbol.records:
            container.addVariable(data_symbol.name, domain=domain, description=description)
            return
        import pandas  # noqa: PLC0415 - installé avec GAMS Transfer

        column_names = [f"dim{position}" for position in range(len(domain))]
        rows = [(*index, value) for index, value in data_symbol.records.items()]
        frame = pandas.DataFrame(rows, columns=[*column_names, "level"])
        container.addVariable(data_symbol.name, domain=domain, records=frame, description=description)

    @staticmethod
    def _sets_parents_first(sets: list[GdxSetSymbol]) -> list[GdxSetSymbol]:
        """Place chaque ensemble après son parent (GAMS exige que le domaine soit déclaré avant)."""
        remaining, ordered, declared = list(sets), [], set()
        names = {s.name for s in sets}
        while remaining:
            ready = [s for s in remaining if s.parent_name not in names or s.parent_name in declared]
            if not ready:
                raise ValidationFailure("Cycle détecté dans la hiérarchie des ensembles.")
            for set_symbol in ready:
                ordered.append(set_symbol)
                declared.add(set_symbol.name)
                remaining.remove(set_symbol)
        return ordered



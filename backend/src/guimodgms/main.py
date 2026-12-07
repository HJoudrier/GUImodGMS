"""Point d'entrée : `python -m guimodgms.main` démarre l'API et l'interface sur http://127.0.0.1:8000.

Variables d'environnement :
- GUIMODGMS_DATA_DIR      dossier des données (défaut : ./data)
- GUIMODGMS_FRONTEND_DIR  dossier de l'interface statique HTML/CSS/JS (défaut : frontend/ à la racine du dépôt)
- GUIMODGMS_SEED_DEMO     « 0 » pour ne pas créer l'étude de démonstration au premier lancement
- GUIMODGMS_HOST / GUIMODGMS_PORT
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.bootstrap import build_application_container
from guimodgms.demo_study_seed import seed_demo_study


def create_app() -> FastAPI:
    """Construit l'application complète (utilisable par `uvicorn guimodgms.main:create_app --factory`)."""
    data_directory = Path(os.environ.get("GUIMODGMS_DATA_DIR", "data")).resolve()
    default_frontend_directory = Path(__file__).resolve().parents[3] / "frontend"
    frontend_directory = Path(os.environ.get("GUIMODGMS_FRONTEND_DIR", default_frontend_directory))

    container = build_application_container(data_directory)
    is_study_empty = not container.structure_use_cases.get_study_overview().sets
    if is_study_empty and os.environ.get("GUIMODGMS_SEED_DEMO", "1") != "0":
        seed_demo_study(container.structure_use_cases, container.parameter_value_use_cases)
    return create_http_app(container, frontend_directory)


def run_server() -> None:
    """Démarre le serveur web."""
    uvicorn.run(
        create_app(), host=os.environ.get("GUIMODGMS_HOST", "127.0.0.1"), port=int(os.environ.get("GUIMODGMS_PORT", "8000"))
    )


if __name__ == "__main__":
    run_server()

"""Fabrique de l'application FastAPI : routes, traduction des erreurs métier en codes HTTP, interface statique."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from guimodgms.adapters.inbound.http.routes import build_api_router
from guimodgms.bootstrap import ApplicationContainer
from guimodgms.domain.errors import ConflictError, EntityNotFoundError, ExternalToolUnavailableError, ValidationFailure


# Types MIME imposés pour l'interface statique : `mimetypes` lit parfois le registre du système (Windows) et peut
# renvoyer « text/plain » pour .js, ce qui fait refuser les modules JavaScript par Firefox comme par Chrome.
STATIC_MEDIA_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
}


def create_http_app(container: ApplicationContainer, frontend_directory: Path | None = None) -> FastAPI:
    """Crée l'application web. Si `frontend_directory` contient un index.html, l'interface statique est servie à la racine."""
    app = FastAPI(title="GUImodGMS", version="0.1.0")

    @app.exception_handler(EntityNotFoundError)
    async def handle_not_found(request: Request, error: EntityNotFoundError) -> JSONResponse:
        """Élément introuvable → 404."""
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(ValidationFailure)
    async def handle_validation_failure(request: Request, error: ValidationFailure) -> JSONResponse:
        """Données invalides → 422 avec un message lisible par l'utilisateur."""
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(ConflictError)
    async def handle_conflict(request: Request, error: ConflictError) -> JSONResponse:
        """Conflit avec l'existant (nom pris, élément utilisé) → 409."""
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(ExternalToolUnavailableError)
    async def handle_tool_unavailable(request: Request, error: ExternalToolUnavailableError) -> JSONResponse:
        """Outil externe absent (ex. GAMS Transfer) → 503 avec la marche à suivre."""
        return JSONResponse(status_code=503, content={"detail": str(error)})

    app.include_router(
        build_api_router(
            container.structure_use_cases,
            container.parameter_value_use_cases,
            container.run_use_cases,
            container.component_exchange_use_cases,
            container.gdx_exchange_use_cases,
            container.project_exchange_use_cases,
            container.scenario_use_cases,
        )
    )

    if frontend_directory is not None and (frontend_directory / "index.html").is_file():
        @app.get("/{requested_path:path}", include_in_schema=False)
        def serve_frontend(requested_path: str) -> FileResponse:
            """Sert un fichier statique s'il existe, sinon la page d'accueil (routage côté navigateur)."""
            candidate_file = (frontend_directory / requested_path).resolve()
            if requested_path and candidate_file.is_file() and frontend_directory.resolve() in candidate_file.parents:
                return FileResponse(candidate_file, media_type=STATIC_MEDIA_TYPES.get(candidate_file.suffix.lower()))
            return FileResponse(frontend_directory / "index.html")

    return app

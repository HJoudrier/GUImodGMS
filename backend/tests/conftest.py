"""Fixtures partagées : application complète sur une base temporaire, avec exécuteur de calcul synchrone."""

from concurrent.futures import Future

import pytest
from fastapi.testclient import TestClient

from guimodgms.adapters.inbound.http.app_factory import create_http_app
from guimodgms.bootstrap import build_application_container


class ImmediateExecutor:
    """Exécuteur de test : lance la tâche tout de suite, dans le même thread (résultat déterministe)."""

    def submit(self, function, *arguments):
        future: Future = Future()
        try:
            future.set_result(function(*arguments))
        except Exception as error:  # noqa: BLE001
            future.set_exception(error)
        return future


@pytest.fixture()
def container(tmp_path):
    """Conteneur applicatif sur un dossier de données jetable."""
    return build_application_container(tmp_path, background_executor=ImmediateExecutor())


@pytest.fixture()
def api_client(container):
    """Client HTTP de test branché sur l'application complète (sans interface statique)."""
    return TestClient(create_http_app(container))

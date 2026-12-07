"""Tests du service de l'interface statique : types MIME imposés, repli sur index.html, pas de sortie du dossier."""

import mimetypes

import pytest
from fastapi.testclient import TestClient

from guimodgms.adapters.inbound.http.app_factory import create_http_app


@pytest.fixture()
def static_client(container, tmp_path):
    """Client sur une application qui sert un mini dossier frontend."""
    frontend_directory = tmp_path / "frontend"
    (frontend_directory / "js").mkdir(parents=True)
    (frontend_directory / "index.html").write_text("<!doctype html><title>x</title>")
    (frontend_directory / "js" / "app.js").write_text("export const x = 1;")
    (tmp_path / "secret.txt").write_text("secret")
    return TestClient(create_http_app(container, frontend_directory))


def test_javascript_is_served_with_a_module_compatible_type_even_if_system_mimetypes_are_wrong(static_client):
    # Simule un registre système (Windows) qui déclare .js comme texte brut.
    mimetypes.add_type("text/plain", ".js")
    try:
        response = static_client.get("/js/app.js")
    finally:
        mimetypes.add_type("text/javascript", ".js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")


def test_unknown_routes_fall_back_to_index_for_client_side_routing(static_client):
    response = static_client.get("/components/battery")
    assert response.status_code == 200 and "<title>x</title>" in response.text


def test_files_outside_the_frontend_directory_are_not_served(static_client):
    response = static_client.get("/..%2fsecret.txt")
    assert "secret" not in response.text


def test_guide_page_is_served_as_html_and_not_replaced_by_the_index(container, tmp_path):
    frontend_directory = tmp_path / "frontend"
    frontend_directory.mkdir()
    (frontend_directory / "index.html").write_text("<!doctype html><title>index</title>")
    (frontend_directory / "guide.html").write_text("<!doctype html><title>guide</title>")
    client = TestClient(create_http_app(container, frontend_directory))
    response = client.get("/guide.html")
    assert response.status_code == 200 and "<title>guide</title>" in response.text
    assert response.headers["content-type"].startswith("text/html")
    assert client.get("/api/health").json() == {"status": "ok"}


def test_real_frontend_guide_page_exists_and_covers_install_start_and_documentation():
    from pathlib import Path

    guide = (Path(__file__).resolve().parents[2] / "frontend" / "guide.html").read_text(encoding="utf-8")
    for expected in ("Installation", "py -m guimodgms.main", "Dépannage", "Documentation", "GUIMODGMS_PORT", "/api/health"):
        assert expected in guide

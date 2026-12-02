"""Regression contracts for the local-only desktop storage boundary."""

import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("desktop", [True, False])
def test_backend_startup_respects_desktop_dotenv_boundary(tmp_path, desktop):
    shutil.copy2(ROOT / "app.py", tmp_path / "app.py")
    (tmp_path / ".env").write_text("AWS_ACCESS_KEY_ID=stale-hosted-key\n", encoding="utf-8")
    env = os.environ.copy()
    env.pop("AWS_ACCESS_KEY_ID", None)
    env.update({
        "CLIPPY_DESKTOP_MODE": "1" if desktop else "0",
        "BILLING_ENABLED": "1",
        "GEMINI_API_KEY": "local-key",
        "PYTHONPATH": str(ROOT),
        "OUTPUT_DIR": str(tmp_path / "output"),
        "UPLOAD_DIR": str(tmp_path / "uploads"),
        "CLIPPY_DATA_DIR": str(tmp_path / "data"),
        "CLIPPY_LIBRARY_DIR": str(tmp_path / "library"),
    })
    probe = (
        "import json, os, sys, app; "
        "print('BOUNDARY_RESULT=' + json.dumps({"
        "'aws': os.environ.get('AWS_ACCESS_KEY_ID'), "
        "'billing': app.BILLING_ENABLED, "
        "'mcp': '/mcp' in app.app.openapi()['paths'], "
        "'thumbnail': '/api/thumbnail/upload' in app.app.openapi()['paths'], "
        "'thumbnail_module': 'thumbnail' in sys.modules, "
        "'gemini': os.environ.get('GEMINI_API_KEY')}))"
    )
    result = subprocess.run([sys.executable, "-c", probe], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=90, check=True)
    line = next(line for line in result.stdout.splitlines() if line.startswith("BOUNDARY_RESULT="))
    values = json.loads(line.partition("=")[2])
    assert values == {"aws": None if desktop else "stale-hosted-key", "billing": False,
                      "mcp": not desktop, "thumbnail": not desktop, "thumbnail_module": not desktop,
                      "gemini": "local-key"}


def _module_tree(path):
    return ast.parse((ROOT / path).read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", ["app.py", "main.py", "quality_probe.py", "gemini_worker.py"])
@pytest.mark.parametrize("desktop,expected", [("1", False), ("true", False), ("0", True)])
def test_dotenv_is_loaded_only_outside_desktop(path, desktop, expected):
    tree = _module_tree(path)
    guard = next(
        node for node in tree.body
        if isinstance(node, ast.If)
        and any(isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
                and child.func.id == "load_dotenv" for child in ast.walk(node))
    )
    calls = []
    environment = {"CLIPPY_DESKTOP_MODE": desktop, "GEMINI_API_KEY": "local-key"}
    namespace = {
        "os": SimpleNamespace(environ=environment),
        "_DESKTOP_MODE": desktop.strip().lower() in ("1", "true", "yes"),
        "load_dotenv": lambda: calls.append(True),
    }
    exec(compile(ast.Module(body=[guard], type_ignores=[]), path, "exec"), namespace)
    assert bool(calls) is expected
    assert environment["GEMINI_API_KEY"] == "local-key"


def test_python_desktop_guard_precedes_dotenv_and_imports():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    guard = source.index('os.environ["BILLING_ENABLED"] = "0"')
    assert guard < source.index("from dotenv import load_dotenv")
    assert guard < source.index("import llm_backend")


def test_tauri_supervisor_forces_local_billing_mode():
    source = (ROOT / "desktop/src-tauri/src/supervisor.rs").read_text(encoding="utf-8")
    assert '.env("CLIPPY_DESKTOP_MODE", "1")' in source
    assert '.env("BILLING_ENABLED", "0")' in source


def test_hosted_billing_flag_cannot_enable_retired_hosted_mode():
    import app

    assert app._billing_enabled_from_env({
        "CLIPPY_DESKTOP_MODE": "1",
        "BILLING_ENABLED": "1",
    }) is False
    assert app._billing_enabled_from_env({
        "CLIPPY_DESKTOP_MODE": "true",
        "BILLING_ENABLED": "yes",
    }) is False
    assert app._billing_enabled_from_env({
        "CLIPPY_DESKTOP_MODE": "0",
        "BILLING_ENABLED": "1",
    }) is False


def test_local_generation_has_no_implicit_s3_archive():
    app_tree = _module_tree("app.py")
    names = {
        node.id
        for node in ast.walk(app_tree)
        if isinstance(node, ast.Name)
    }
    imported = {
        alias.name
        for node in ast.walk(app_tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }

    assert "upload_job_artifacts" not in names
    assert "upload_job_artifacts" not in imported


def test_retired_ugc_and_gallery_routes_are_not_registered():
    import app

    paths = app.app.openapi()["paths"]
    assert not any(path.startswith("/api/saasshorts/") for path in paths)
    assert "/video/{video_id}" not in paths


def test_local_provider_key_resolution_preserves_header_precedence(monkeypatch):
    import asyncio
    import app

    monkeypatch.setenv("GEMINI_API_KEY", "environment-key")
    request = SimpleNamespace(headers={"X-Gemini-Key": "request-key"})
    assert asyncio.run(app.resolve_gemini(request)) == "request-key"
    assert asyncio.run(app.resolve_gemini(SimpleNamespace(headers={}))) == "environment-key"

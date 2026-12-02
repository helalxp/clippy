"""Regression contracts for the local-only desktop storage boundary."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _module_tree(path):
    return ast.parse((ROOT / path).read_text(encoding="utf-8"))


def test_python_desktop_guard_precedes_dotenv_and_imports():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    guard = source.index('os.environ["BILLING_ENABLED"] = "0"')
    assert guard < source.index("from dotenv import load_dotenv")
    assert guard < source.index("import llm_backend")


def test_tauri_supervisor_forces_local_billing_mode():
    source = (ROOT / "desktop/src-tauri/src/supervisor.rs").read_text(encoding="utf-8")
    assert '.env("CLIPPY_DESKTOP_MODE", "1")' in source
    assert '.env("BILLING_ENABLED", "0")' in source


def test_desktop_mode_overrides_hosted_billing_flag():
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
    }) is True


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


def test_orphaned_s3_job_archive_helpers_are_removed():
    s3_tree = _module_tree("s3_uploader.py")
    defined = {
        node.name
        for node in s3_tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    assert "upload_job_artifacts" not in defined
    assert "upload_file_to_s3" not in defined
    assert "list_all_clips" not in defined
    assert "generate_presigned_url" not in defined
    assert not any(
        isinstance(node, ast.ImportFrom) and node.module == "dotenv"
        for node in ast.walk(s3_tree)
    )


def test_desktop_mode_disables_s3_even_with_ambient_credentials(monkeypatch):
    import s3_uploader

    monkeypatch.setenv("CLIPPY_DESKTOP_MODE", "1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ambient-access-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "ambient-secret-key")

    def unexpected_client(*args, **kwargs):
        pytest.fail("Desktop mode must not initialize an S3 client")

    monkeypatch.setattr(s3_uploader.boto3, "client", unexpected_client)
    assert s3_uploader.get_s3_client() is None

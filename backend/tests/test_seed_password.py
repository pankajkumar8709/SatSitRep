"""Copilot password consistency check (no database needed)."""
from app.db.seed import _password_conflict

HOST = "postgresql://copilot_ro:{}@ep-x.neon.tech/neondb?sslmode=require"


def test_no_explicit_url_is_fine(monkeypatch):
    monkeypatch.delenv("DATABASE_URL_COPILOT", raising=False)
    assert _password_conflict("anything%2") is None


def test_placeholder_url_is_ignored(monkeypatch):
    monkeypatch.setenv("DATABASE_URL_COPILOT", HOST.replace("ep-x.neon.tech", "YOUR_HOST").format("x"))
    assert _password_conflict("other") is None


def test_matching_password_url_encoded_in_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL_COPILOT", HOST.format("a%40b%23c"))
    assert _password_conflict("a@b#c") is None


def test_mismatch_is_reported_without_secrets(monkeypatch):
    monkeypatch.setenv("DATABASE_URL_COPILOT", HOST.format("secretOne"))
    msg = _password_conflict("secretTwo")
    assert msg and "secretOne" not in msg and "secretTwo" not in msg


def test_url_encoded_env_password_gets_hint(monkeypatch):
    # URL holds a@b (encoded as a%40b); the env var was given the encoded form instead of the plain password
    monkeypatch.setenv("DATABASE_URL_COPILOT", HOST.format("a%40b"))
    msg = _password_conflict("a%40b")
    assert msg is not None and "URL-encoded" in msg
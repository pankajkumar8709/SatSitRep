import pytest

from app.copilot import llm

KEYS = ("GROQ_API_KEY", "GROQ_BASE_URL", "GROQ_MODEL")


def clear(monkeypatch):
    for k in KEYS + ("XAI_API_KEY", "LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def test_no_key_means_template_mode(monkeypatch):
    clear(monkeypatch)
    assert llm.providers() == [] and llm.llm_status() == "template"
    with pytest.raises(RuntimeError):
        llm.chat([{"role": "user", "content": "x"}])


def test_key_uses_default_model_and_groq_url(monkeypatch):
    clear(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    ps = llm.providers()
    assert llm.llm_status() == "live" and len(ps) == 1 and ps[0].name == "groq"
    assert ps[0].model == "openai/gpt-oss-120b"
    assert str(ps[0].client.base_url).startswith("https://api.groq.com/openai/v1")


def test_model_override(monkeypatch):
    clear(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    assert llm.providers()[0].model == "openai/gpt-oss-20b"


def test_other_providers_are_ignored(monkeypatch):
    clear(monkeypatch)
    monkeypatch.setenv("XAI_API_KEY", "x")
    monkeypatch.setenv("LLM_API_KEY", "y")
    assert llm.providers() == []
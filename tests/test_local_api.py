import os

from herbie import local_api


def test_offline_start_selects_existing_pilot_and_disables_hosted_calls(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "module2-smoke.sqlite").touch()
    monkeypatch.setattr(local_api, "environment", lambda: {})
    with monkeypatch.context() as env:
        for name in (
            "HERBIE_API_KNOWLEDGE_DB",
            "UPSTASH_VECTOR_REST_URL",
            "UPSTASH_VECTOR_REST_TOKEN",
            "HERBIE_LLM_PROVIDER",
            "HERBIE_GROQ_MODEL",
            "HERBIE_LLM_FREE_TARGETS",
            "HERBIE_LLM_FALLBACK",
        ):
            env.setenv(name, "fixture")
        local_api.configure_local(offline=True)
        assert (
            os.environ["HERBIE_API_KNOWLEDGE_DB"].replace("\\", "/") == "data/module2-smoke.sqlite"
        )
        assert os.environ["UPSTASH_VECTOR_REST_URL"] == ""
        assert os.environ["UPSTASH_VECTOR_REST_TOKEN"] == ""
        assert os.environ["HERBIE_LLM_PROVIDER"] == "groq"
        assert os.environ["HERBIE_GROQ_MODEL"] == "openai/gpt-oss-120b"
        assert os.environ["HERBIE_LLM_FREE_TARGETS"] == ""
        assert os.environ["HERBIE_LLM_FALLBACK"] == "false"


def test_verified_groq_start_uses_named_key_with_fallback_disabled(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(local_api, "environment", lambda: {"GROQ_GPT_OSS_120B_API_KEY": "fixture"})
    names = (
        "GROQ_API_KEY",
        "HERBIE_LLM_PROVIDER",
        "HERBIE_GROQ_MODEL",
        "HERBIE_LLM_FREE_TARGETS",
        "HERBIE_LLM_FALLBACK",
    )
    for name in names:
        monkeypatch.setenv(name, "fixture")
    local_api.configure_local(verified_groq=True)
    assert [os.environ[name] for name in names] == [
        "fixture",
        "groq",
        "openai/gpt-oss-120b",
        "groq:openai/gpt-oss-120b",
        "false",
    ]

"""Tests for embedding runtime configuration."""

import pytest

from sentiment_system.adapters.outbound.embeddings.mock import DeterministicEmbeddings
from sentiment_system.bootstrap.config import (
    EmbeddingConfig,
    EmbeddingConfigurationError,
    LLMConfig,
    LLMConfigurationError,
    RuntimeConfig,
    RuntimeConfigurationError,
    build_embedding_provider,
)


@pytest.mark.parametrize("missing", ("DATABASE_URL", "QDRANT_URL", "SENTIMENT_DATA_ROOT"))
def test_research_runtime_requires_each_durable_dependency(tmp_path, missing) -> None:
    values = {
        "APP_ENV": "research",
        "DATABASE_URL": "postgresql://localhost/research",
        "QDRANT_URL": "http://localhost:6333",
        "SENTIMENT_DATA_ROOT": str(tmp_path),
    }
    values[missing] = "  "
    with pytest.raises(RuntimeConfigurationError, match=missing):
        RuntimeConfig.from_env(values)


@pytest.mark.parametrize(
    ("setting", "value"),
    (("DATABASE_URL", "sqlite:///:memory:"), ("QDRANT_URL", ":memory:"), ("SENTIMENT_DATA_ROOT", "/missing/cache")),
)
def test_research_runtime_rejects_invalid_durable_configuration(tmp_path, setting, value) -> None:
    values = {
        "APP_ENV": "research",
        "DATABASE_URL": "postgresql://localhost/research",
        "QDRANT_URL": "http://localhost:6333",
        "SENTIMENT_DATA_ROOT": str(tmp_path),
    }
    values[setting] = value
    with pytest.raises(RuntimeConfigurationError, match=setting):
        RuntimeConfig.from_env(values)


def test_research_guard_runs_before_building_any_provider(monkeypatch) -> None:
    from sentiment_system.bootstrap import container

    monkeypatch.setenv("APP_ENV", "research")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(container, "build_embedding_provider", lambda _: pytest.fail("guard must run first"))
    with pytest.raises(RuntimeConfigurationError, match="DATABASE_URL"):
        container.build_container()


def test_explicit_development_runtime_allows_in_memory_dependencies() -> None:
    config = RuntimeConfig.from_env({"APP_ENV": "development"})
    assert not config.research_mode
    assert config.database_url is config.qdrant_url is config.data_root is None


def test_research_startup_rejects_an_empty_cache_before_database_access(tmp_path, monkeypatch):
    from sentiment_system.bootstrap import container

    for key, value in {
        "APP_ENV": "research",
        "DATABASE_URL": "postgresql://localhost/research",
        "QDRANT_URL": "http://localhost:6333",
        "SENTIMENT_DATA_ROOT": str(tmp_path),
        "LLM_BACKEND": "ollama",
        "EMBEDDING_BACKEND": "local",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(container.PostgresDatabase, "migrate", lambda _: pytest.fail("cache guard must run first"))
    with pytest.raises(RuntimeConfigurationError, match="no supported cached source"):
        container.build_container()


def test_research_configuration_rejects_mock_embeddings() -> None:
    config = EmbeddingConfig.from_env({"APP_ENV": "research", "EMBEDDING_BACKEND": "mock"})

    with pytest.raises(EmbeddingConfigurationError, match="mock embeddings are not allowed"):
        build_embedding_provider(config)


def test_development_configuration_can_explicitly_use_deterministic_embeddings() -> None:
    config = EmbeddingConfig.from_env({"APP_ENV": "development", "EMBEDDING_BACKEND": "mock"})

    provider = build_embedding_provider(config)

    assert isinstance(provider, DeterministicEmbeddings)


def test_embedding_configuration_defaults_to_local_backend() -> None:
    config = EmbeddingConfig.from_env({})

    assert config.backend == "local"
    assert config.model_name == "BAAI/bge-small-en-v1.5"
    assert config.research_mode is False


def test_research_configuration_requires_a_real_llm_backend() -> None:
    with pytest.raises(LLMConfigurationError, match="deterministic LLM scoring is not allowed"):
        LLMConfig.from_env({"APP_ENV": "research", "LLM_BACKEND": "deterministic"})


def test_ollama_configuration_defaults_to_local_compatible_settings() -> None:
    config = LLMConfig.from_env({"APP_ENV": "research", "LLM_BACKEND": "ollama"})

    assert config.backend == "ollama"
    assert config.model_name == "llama3.1:8b"
    assert config.base_url == "http://localhost:11434/v1"
    assert config.api_key == "ollama"
    assert config.research_mode is True


@pytest.mark.parametrize("backend", ("ollama", "cyfronet"))
def test_llm_profiles_keep_provider_credentials_and_models_separate(backend) -> None:
    values = {
        "APP_ENV": "research",
        "LLM_BACKEND": backend,
        "OLLAMA_LLM_MODEL": "local-test-model",
        "OLLAMA_LLM_BASE_URL": "http://localhost:11434/v1",
        "OLLAMA_LLM_API_KEY": "test-only-local-token",
        "CYFRONET_LLM_MODEL": "remote-test-model",
        "CYFRONET_LLM_BASE_URL": "https://llmlab.plgrid.pl/api/v1",
        "CYFRONET_LLM_API_KEY": "test-only-remote-token",
        "LLM_MODEL": "legacy-model",
        "LLM_BASE_URL": "https://legacy.example/v1",
        "LLM_API_KEY": "test-only-legacy-token",
    }

    config = LLMConfig.from_env(values)

    prefix = backend.upper()
    assert config.backend == backend
    assert config.model_name == values[f"{prefix}_LLM_MODEL"]
    assert config.base_url == values[f"{prefix}_LLM_BASE_URL"]
    assert config.api_key == values[f"{prefix}_LLM_API_KEY"]
    assert config.api_key not in repr(config)


@pytest.mark.parametrize("missing", ("CYFRONET_LLM_MODEL", "CYFRONET_LLM_API_KEY"))
def test_cyfronet_requires_its_own_model_and_key_without_legacy_fallback(missing) -> None:
    values = {
        "LLM_BACKEND": "cyfronet",
        "CYFRONET_LLM_MODEL": "remote-test-model",
        "CYFRONET_LLM_API_KEY": "test-only-remote-token",
        "LLM_MODEL": "local-model",
        "LLM_API_KEY": "ollama",
    }
    values.pop(missing)

    with pytest.raises(LLMConfigurationError, match=missing):
        LLMConfig.from_env(values)


def test_cyfronet_defaults_to_documented_https_endpoint_and_builds_adapter(monkeypatch) -> None:
    from sentiment_system.bootstrap import config as configuration

    config = LLMConfig.from_env(
        {
            "LLM_BACKEND": "cyfronet",
            "CYFRONET_LLM_MODEL": "remote-test-model",
            "CYFRONET_LLM_API_KEY": "test-only-remote-token",
        }
    )
    captured = {}
    scorer = object()

    def build_adapter(**kwargs):
        captured.update(kwargs)
        return scorer

    monkeypatch.setattr(configuration, "LocalLlamaLLMScorer", build_adapter)

    assert configuration.build_llm_scorer(config) is scorer
    assert captured == {
        "model_name": "remote-test-model",
        "base_url": "https://llmlab.plgrid.pl/api/v1",
        "api_key": "test-only-remote-token",
        "provider": "cyfronet",
        "budget": None,
    }


def test_ollama_still_accepts_legacy_provider_settings() -> None:
    config = LLMConfig.from_env(
        {
            "LLM_BACKEND": "ollama",
            "LLM_MODEL": "legacy-model",
            "LLM_BASE_URL": "https://legacy.example/v1",
            "LLM_API_KEY": "test-only-legacy-token",
        }
    )

    assert config.model_name == "legacy-model"
    assert config.base_url == "https://legacy.example/v1"
    assert config.api_key == "test-only-legacy-token"


@pytest.mark.parametrize("base_url", ("http://llmlab.plgrid.pl/api/v1", "https:///api/v1"))
def test_cyfronet_rejects_invalid_or_unencrypted_endpoints(base_url) -> None:
    with pytest.raises(LLMConfigurationError, match="CYFRONET_LLM_BASE_URL must be an HTTPS URL"):
        LLMConfig.from_env(
            {
                "LLM_BACKEND": "cyfronet",
                "CYFRONET_LLM_MODEL": "remote-test-model",
                "CYFRONET_LLM_API_KEY": "test-only-remote-token",
                "CYFRONET_LLM_BASE_URL": base_url,
            }
        )

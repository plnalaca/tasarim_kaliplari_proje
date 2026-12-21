"""Factory Method: yapay zekâ servisi fabrikaları.

Yazan: Handan VURAL
"""

from collections.abc import Mapping

import pytest

from nearswap.ai import (
    DEFAULT_GEMINI_FALLBACK_MODELS,
    AIConfigurationError,
    AIService,
    FakeAIAdapter,
    GeminiAdapter,
    OpenAIAdapter,
    create_ai_service,
)
from nearswap.factory import (
    DEFAULT_FACTORIES,
    AIServiceFactory,
    FakeAIServiceFactory,
    GeminiServiceFactory,
    OpenAIServiceFactory,
    factory_for,
    provider_from_env,
)


def test_factory_interface_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        AIServiceFactory()  # type: ignore[abstract]


@pytest.mark.parametrize(
    ("provider", "factory_type"),
    [
        ("fake", FakeAIServiceFactory),
        ("openai", OpenAIServiceFactory),
        ("gemini", GeminiServiceFactory),
        ("  GEMINI ", GeminiServiceFactory),
    ],
)
def test_factory_for_picks_the_factory_of_the_provider(
    provider: str, factory_type: type[AIServiceFactory]
) -> None:
    assert isinstance(factory_for(provider), factory_type)


def test_every_default_factory_has_a_unique_provider_name() -> None:
    names = [factory.provider for factory in DEFAULT_FACTORIES]

    assert sorted(names) == ["fake", "gemini", "openai"]


def test_unknown_provider_lists_the_valid_names() -> None:
    with pytest.raises(AIConfigurationError, match="fake, openai, gemini"):
        factory_for("llama")


def test_provider_defaults_to_fake() -> None:
    assert provider_from_env({}) == "fake"
    assert provider_from_env({"NEARSWAP_AI_PROVIDER": " OpenAI "}) == "openai"


def test_fake_factory_creates_fake_adapter_without_a_key() -> None:
    service = FakeAIServiceFactory().create({})

    assert isinstance(service, FakeAIAdapter)


def test_create_ai_service_delegates_to_the_selected_factory() -> None:
    assert isinstance(create_ai_service({}), FakeAIAdapter)


@pytest.mark.parametrize(
    ("factory", "key_name"),
    [(OpenAIServiceFactory(), "OPENAI_API_KEY"), (GeminiServiceFactory(), "GEMINI_API_KEY")],
)
def test_real_factories_require_their_own_api_key(factory: AIServiceFactory, key_name: str) -> None:
    pytest.importorskip("openai" if key_name.startswith("OPENAI") else "google.genai")

    with pytest.raises(AIConfigurationError, match=key_name):
        factory.create({})


def test_openai_factory_creates_openai_adapter() -> None:
    pytest.importorskip("openai")

    service = OpenAIServiceFactory().create({"OPENAI_API_KEY": "test-anahtar"})

    assert isinstance(service, OpenAIAdapter)


def test_gemini_factory_creates_gemini_adapter_with_settings() -> None:
    pytest.importorskip("google.genai")

    service = GeminiServiceFactory().create(
        {"GEMINI_API_KEY": "test-anahtar", "NEARSWAP_GEMINI_MODEL": "ana-model"}
    )

    assert isinstance(service, GeminiAdapter)
    assert service._models == ["ana-model", *DEFAULT_GEMINI_FALLBACK_MODELS]


def test_gemini_settings_are_read_by_the_factory() -> None:
    assert GeminiServiceFactory._thinking_level({}) == "low"
    assert GeminiServiceFactory._thinking_level({"NEARSWAP_GEMINI_THINKING": ""}) is None
    assert GeminiServiceFactory._fallback_models({}) == DEFAULT_GEMINI_FALLBACK_MODELS
    assert GeminiServiceFactory._fallback_models({"NEARSWAP_GEMINI_FALLBACK_MODELS": ""}) == ()
    assert GeminiServiceFactory._fallback_models(
        {"NEARSWAP_GEMINI_FALLBACK_MODELS": "a, b ,"}
    ) == ("a", "b")


class _EchoAIServiceFactory(AIServiceFactory):
    """Yeni bir sağlayıcının mevcut kodu değiştirmeden eklenebildiğini göstermek için."""

    @property
    def provider(self) -> str:
        return "echo"

    def create(self, env: Mapping[str, str]) -> AIService:
        return FakeAIAdapter()


def test_new_provider_can_be_added_without_changing_existing_factories() -> None:
    factories = (*DEFAULT_FACTORIES, _EchoAIServiceFactory())

    factory = factory_for("echo", factories)

    assert isinstance(factory, _EchoAIServiceFactory)
    assert isinstance(factory.create({}), AIService)

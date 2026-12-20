"""Factory Method kalıbı: yapay zekâ servislerinin oluşturulması.

Yazan: Handan VURAL

Problem
    Her sağlayıcının (fake, OpenAI, Gemini) kurulumu farklıdır: farklı SDK, farklı API anahtarı,
    farklı zaman aşımı ve yeniden deneme ayarları, Gemini'de ayrıca düşünme düzeyi ve yedek
    modeller. Bu kurulumlar tek bir fonksiyonda if/elif zinciriyle yapıldığında, yeni bir
    sağlayıcı eklemek o fonksiyonu değiştirmeyi gerektirir ve fonksiyon büyüdükçe test etmek
    zorlaşır.

Çözüm
    Her sağlayıcının kurulum bilgisi kendi fabrika sınıfına taşındı. Uygulama yalnızca
    AIServiceFactory arayüzünü bilir ve create() çağırır; hangi somut uyarlayıcının (Adapter)
    oluşturulacağına seçilen fabrika karar verir. Yeni bir sağlayıcı eklemek için yeni bir
    fabrika sınıfı yazılıp sağlayıcı tablosuna eklenir; mevcut fabrikalar değişmez.

Roller (GoF Factory Method)
    Creator          -> AIServiceFactory (factory method: create)
    ConcreteCreator  -> FakeAIServiceFactory, OpenAIServiceFactory, GeminiServiceFactory
    Product          -> AIService (Adapter kalıbının Target arayüzü)
    ConcreteProduct  -> FakeAIAdapter, OpenAIAdapter, GeminiAdapter

Adapter ile ilişkisi: Factory "hangi nesne oluşturulacak?" sorusunu, Adapter "oluşturulan nesne
uygulamaya nasıl tek bir arayüz sunacak?" sorusunu çözer. İkisi birlikte, sağlayıcı değişse de
uygulama kodunun değişmemesini sağlar.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping

from nearswap.ai import (
    _RETRYABLE_STATUS_CODES,
    AI_RETRY_ATTEMPTS,
    AI_TIMEOUT_SECONDS,
    DEFAULT_GEMINI_FALLBACK_MODELS,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GEMINI_THINKING,
    DEFAULT_OPENAI_MODEL,
    AIConfigurationError,
    AIService,
    FakeAIAdapter,
    GeminiAdapter,
    OpenAIAdapter,
)

PROVIDER_ENV = "NEARSWAP_AI_PROVIDER"
DEFAULT_PROVIDER = "fake"


def _require(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise AIConfigurationError(f"{name} tanımlı değil. Anahtarı .env dosyasına yazın.")
    return value


class AIServiceFactory(ABC):
    """Creator: bir yapay zekâ servisini (AIService) oluşturan fabrika arayüzü.

    Her somut fabrika tek bir sağlayıcıyı bilir. SDK'lar yalnızca o sağlayıcının create()
    metodu içinde içe aktarılır; böylece testler ve "fake" sağlayıcı için openai ve
    google-genai paketlerinin kurulu olması gerekmez.
    """

    @property
    @abstractmethod
    def provider(self) -> str:
        """.env dosyasında NEARSWAP_AI_PROVIDER için yazılan ad (örn. "gemini")."""

    @abstractmethod
    def create(self, env: Mapping[str, str]) -> AIService:
        """Factory method: ortam değişkenlerine göre yapılandırılmış bir AIService döner."""


class FakeAIServiceFactory(AIServiceFactory):
    """Ağa çıkmayan sahte servisi oluşturur. Anahtar gerektirmez; testlerde ve demoda kullanılır."""

    @property
    def provider(self) -> str:
        return "fake"

    def create(self, env: Mapping[str, str]) -> AIService:
        return FakeAIAdapter()


class OpenAIServiceFactory(AIServiceFactory):
    """OpenAI istemcisini zaman aşımı ve yeniden deneme ayarlarıyla kurar, OpenAIAdapter'a sarar."""

    @property
    def provider(self) -> str:
        return "openai"

    def create(self, env: Mapping[str, str]) -> AIService:
        from openai import OpenAI

        client = OpenAI(
            api_key=_require(env, "OPENAI_API_KEY"),
            timeout=AI_TIMEOUT_SECONDS,
            max_retries=AI_RETRY_ATTEMPTS - 1,  # OpenAI SDK geçici hataları kendisi tekrar dener
        )
        return OpenAIAdapter(client, model=env.get("NEARSWAP_OPENAI_MODEL") or DEFAULT_OPENAI_MODEL)


class GeminiServiceFactory(AIServiceFactory):
    """Gemini istemcisini kurar; düşünme düzeyi ve yedek modelleri ayarlayıp GeminiAdapter'a sarar."""

    @property
    def provider(self) -> str:
        return "gemini"

    def create(self, env: Mapping[str, str]) -> AIService:
        from google import genai

        client = genai.Client(
            api_key=_require(env, "GEMINI_API_KEY"),
            http_options={
                "timeout": AI_TIMEOUT_SECONDS * 1000,  # milisaniye
                # SDK varsayılan olarak hiç tekrar denemez; Google'ın geçici yoğunluk hatalarında
                # (503 UNAVAILABLE) isteği birkaç saniye arayla tekrarlıyoruz.
                "retry_options": {
                    "attempts": AI_RETRY_ATTEMPTS,
                    "initial_delay": 2.0,
                    "max_delay": 8.0,
                    "http_status_codes": _RETRYABLE_STATUS_CODES,
                },
            },
        )
        return GeminiAdapter(
            client,
            model=env.get("NEARSWAP_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
            thinking_level=self._thinking_level(env),
            fallback_models=self._fallback_models(env),
        )

    @staticmethod
    def _thinking_level(env: Mapping[str, str]) -> str | None:
        return env.get("NEARSWAP_GEMINI_THINKING", DEFAULT_GEMINI_THINKING).strip().lower() or None

    @staticmethod
    def _fallback_models(env: Mapping[str, str]) -> tuple[str, ...]:
        value = env.get("NEARSWAP_GEMINI_FALLBACK_MODELS")
        if value is None:
            return DEFAULT_GEMINI_FALLBACK_MODELS
        return tuple(model.strip() for model in value.split(",") if model.strip())


DEFAULT_FACTORIES: tuple[AIServiceFactory, ...] = (
    FakeAIServiceFactory(),
    OpenAIServiceFactory(),
    GeminiServiceFactory(),
)
"""Uygulamanın tanıdığı sağlayıcılar. Yeni bir sağlayıcı için buraya bir fabrika eklenir."""


def factory_for(
    provider: str, factories: tuple[AIServiceFactory, ...] = DEFAULT_FACTORIES
) -> AIServiceFactory:
    """Sağlayıcı adına karşılık gelen fabrikayı döner (büyük/küçük harf duyarsız)."""
    wanted = provider.strip().lower()
    for factory in factories:
        if factory.provider == wanted:
            return factory
    names = ", ".join(factory.provider for factory in factories)
    raise AIConfigurationError(
        f"Bilinmeyen {PROVIDER_ENV}: {provider!r}. Geçerli değerler: {names}."
    )


def provider_from_env(env: Mapping[str, str]) -> str:
    return env.get(PROVIDER_ENV, DEFAULT_PROVIDER).strip().lower()

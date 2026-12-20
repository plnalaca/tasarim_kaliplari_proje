"""Chain of Responsibility kalıbı: yayın öncesi ilan denetimi (LLM literatüründeki Guardrail).

Halkaların ortak akışı Template Method kalıbıyla CheckingHandler sınıfında toplanmıştır
(Yazan: Handan VURAL): her halka yalnızca kendi kontrolünü (_find_problem) yazar; "sorun varsa
reddet, yoksa sonraki halkaya ilet" akışı tek bir şablon metotta (handle) durur.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable
from decimal import Decimal
from typing import final

from nearswap.ai import AIService
from nearswap.models import Listing, ModerationResult, turkish_lower

DEFAULT_BANNED_WORDS: frozenset[str] = frozenset(
    {"silah", "tabanca", "uyuşturucu", "esrar", "sahte kimlik", "sahte rapor", "kaçak"}
)

DEFAULT_MAX_PRICE = Decimal("50000")


class ModerationHandler(ABC):
    """Handler arayüzü.

    Her ConcreteHandler handle() içinde kendi kontrolünü yapar:
    - sorun bulursa ModerationResult.reject(...) döner (zincir durur),
    - sorun yoksa self._pass_to_next(listing) döner.
    """

    def __init__(self) -> None:
        self._next: ModerationHandler | None = None

    def set_next(self, handler: ModerationHandler) -> ModerationHandler:
        """Sonraki halkayı bağlar ve onu döner: a.set_next(b).set_next(c)"""
        self._next = handler
        return handler

    @abstractmethod
    def handle(self, listing: Listing) -> ModerationResult: ...

    def _pass_to_next(self, listing: Listing) -> ModerationResult:
        if self._next is None:
            return ModerationResult.approve()
        return self._next.handle(listing)


class CheckingHandler(ModerationHandler):
    """Template Method kalıbında AbstractClass (Yazan: Handan VURAL).

    Bütün denetim halkaları aynı akışı izler: ilanı kontrol et, sorun bulursan ilanı reddet,
    bulmazsan sonraki halkaya ilet. Bu akış handle() şablon metodunda bir kez yazılır ve alt
    sınıflar onu değiştiremez (@final). Alt sınıflar yalnızca değişen adımı doldurur:

    - _find_problem(listing): ilkel işlem (primitive operation). Sorun varsa ret sebebini,
      yoksa None döner. Her halka bunu kendisi yazmak zorundadır.
    - _checker_name(): kanca (hook). Ret sonucunda hangi denetimin reddettiği yazılır;
      varsayılanı sınıf adıdır, istenirse alt sınıf değiştirebilir.

    Böylece yeni bir denetim eklemek için yalnızca _find_problem yazılır; reddetme ve zincirde
    ilerleme kodu tekrar edilmez, yanlışlıkla unutulamaz.
    """

    @final
    def handle(self, listing: Listing) -> ModerationResult:
        problem = self._find_problem(listing)
        if problem is not None:
            return ModerationResult.reject(problem, checked_by=self._checker_name())
        return self._pass_to_next(listing)

    @abstractmethod
    def _find_problem(self, listing: Listing) -> str | None:
        """Sorun varsa ret sebebini, yoksa None döner."""

    def _checker_name(self) -> str:
        return type(self).__name__


def _listing_text(listing: Listing) -> str:
    return f"{listing.title}\n{listing.description}"


class BannedWordsHandler(CheckingHandler):
    """Başlık ve açıklamada yasaklı kelime arar.

    Karşılaştırma turkish_lower ile yapılır ("SİLAH" da yakalanır). Kelimenin başına ve
    sonuna bakılır; böylece "esrar" yasaklıyken "esrarengiz bir tablo" reddedilmez.
    """

    def __init__(self, banned_words: Iterable[str] = DEFAULT_BANNED_WORDS) -> None:
        super().__init__()
        words = sorted({turkish_lower(w).strip() for w in banned_words if w.strip()})
        self._patterns = [(w, re.compile(rf"(?<!\w){re.escape(w)}(?!\w)")) for w in words]

    def _find_problem(self, listing: Listing) -> str | None:
        text = turkish_lower(_listing_text(listing))
        for word, pattern in self._patterns:
            if pattern.search(text):
                return f"Yasaklı kelime: '{word}'"
        return None


class ContactInfoHandler(CheckingHandler):
    """İlan metninde telefon numarası ya da e-posta adresi olup olmadığını denetler.

    Yazan: Handan VURAL. NearSwap'ta alıcı ile satıcı uygulama içinden buluşur; ilan metnine
    yazılan iletişim bilgisi odadaki herkese açık kalır ve konuşmayı uygulama dışına taşır.
    Template Method sayesinde bu yeni denetim yalnızca _find_problem yazılarak eklenmiştir.

    Telefon için en az 10 haneli Türk cep numarası biçimleri aranır (0532 123 45 67,
    +90 532 123 45 67, 05321234567); "1500 TL" ya da "2023 model" gibi sayılar reddedilmez.
    """

    _PHONE = re.compile(r"(?<!\d)(?:\+?90[\s-]?)?0?5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)")
    _EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

    def _find_problem(self, listing: Listing) -> str | None:
        text = _listing_text(listing)
        if self._PHONE.search(text):
            return "İlan metninde telefon numarası var; iletişim uygulama içinden kurulmalı"
        if self._EMAIL.search(text):
            return "İlan metninde e-posta adresi var; iletişim uygulama içinden kurulmalı"
        return None


class PriceSanityHandler(CheckingHandler):
    """Fiyatın makul olup olmadığını denetler.

    Fiyatın 0'dan büyük olmasını Builder zorunlu tutar; burada üst sınır denetlenir.
    Varsayılan üst sınır 50.000 TL.
    """

    def __init__(self, max_price: Decimal = DEFAULT_MAX_PRICE) -> None:
        super().__init__()
        self._max_price = max_price

    def _find_problem(self, listing: Listing) -> str | None:
        if listing.price > self._max_price:
            return f"Fiyat üst sınırı aşıyor ({self._max_price} TL)"
        return None


class AIModerationHandler(CheckingHandler):
    """İlan metnini yapay zekâya denetletir. Zincirin SONUNDA durmalı.

    Yapay zekâya yalnızca AIService (Adapter'ın Target arayüzü) üzerinden erişir; hangi
    sağlayıcının kullanıldığını bilmez. Adapter ile Chain of Responsibility burada buluşur.
    """

    def __init__(self, ai: AIService) -> None:
        super().__init__()
        self._ai = ai

    def _find_problem(self, listing: Listing) -> str | None:
        result = self._ai.moderate(_listing_text(listing))
        if not result.approved:
            return result.reason or "Yapay zekâ denetimi onaylamadı"
        return None


def build_default_chain(ai: AIService) -> ModerationHandler:
    """Varsayılan zinciri kurar ve başını döner.

    Sıra: yasaklı kelime → iletişim bilgisi → fiyat → yapay zekâ. Ucuz yerel kontroller önce,
    yapay zekâ en sonda çalışır.
    """
    head = BannedWordsHandler()
    head.set_next(ContactInfoHandler()).set_next(PriceSanityHandler()).set_next(AIModerationHandler(ai))
    return head

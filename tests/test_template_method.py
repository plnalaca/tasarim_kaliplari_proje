"""Template Method: denetim halkalarının ortak akışı (CheckingHandler) ve iletişim bilgisi denetimi.

Yazan: Handan VURAL
"""

from decimal import Decimal

import pytest

from nearswap.ai import FakeAIAdapter
from nearswap.models import Listing
from nearswap.moderation import (
    AIModerationHandler,
    BannedWordsHandler,
    CheckingHandler,
    ContactInfoHandler,
    ModerationHandler,
    PriceSanityHandler,
    build_default_chain,
)
from tests.helpers import make_listing


class _ProblemIfTitle(CheckingHandler):
    """Başlık belirli bir metne eşitse sorun bildiren deneme halkası."""

    def __init__(self, bad_title: str, log: list[str]) -> None:
        super().__init__()
        self._bad_title = bad_title
        self._log = log

    def _find_problem(self, listing: Listing) -> str | None:
        self._log.append(self._bad_title)
        return "uygun değil" if listing.title == self._bad_title else None


class _NamedCheck(_ProblemIfTitle):
    def _checker_name(self) -> str:
        return "özel-ad"


# --- Şablon metot -------------------------------------------------------------------


def test_checking_handler_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        CheckingHandler()  # type: ignore[abstract]


def test_template_rejects_with_the_reason_and_the_class_name() -> None:
    result = _ProblemIfTitle("Lamba", []).handle(make_listing(title="Lamba"))

    assert not result.approved
    assert result.reason == "uygun değil"
    assert result.checked_by == "_ProblemIfTitle"


def test_template_passes_to_the_next_handler_when_there_is_no_problem() -> None:
    log: list[str] = []
    head = _ProblemIfTitle("a", log)
    head.set_next(_ProblemIfTitle("b", log))

    result = head.handle(make_listing(title="Lamba"))

    assert result.approved
    assert log == ["a", "b"]


def test_template_stops_the_chain_at_the_first_problem() -> None:
    log: list[str] = []
    head = _ProblemIfTitle("Lamba", log)
    head.set_next(_ProblemIfTitle("b", log))

    head.handle(make_listing(title="Lamba"))

    assert log == ["Lamba"]


def test_hook_can_change_the_reported_checker_name() -> None:
    result = _NamedCheck("Lamba", []).handle(make_listing(title="Lamba"))

    assert result.checked_by == "özel-ad"


@pytest.mark.parametrize(
    "handler_type",
    [BannedWordsHandler, ContactInfoHandler, PriceSanityHandler, AIModerationHandler],
    ids=lambda cls: cls.__name__,
)
def test_concrete_handlers_only_fill_the_primitive_step(handler_type: type[ModerationHandler]) -> None:
    """Somut halkalar akışı (handle) yeniden yazmaz, yalnızca _find_problem'i doldurur."""
    assert issubclass(handler_type, CheckingHandler)
    assert "handle" not in vars(handler_type)
    assert "_find_problem" in vars(handler_type)


# --- İletişim bilgisi denetimi ---------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Bana 0532 123 45 67'den ulaşın",
        "Numaram 05321234567",
        "+90 532 123 45 67 arayın",
        "Tel: 532-123-45-67",
    ],
)
def test_phone_number_is_rejected(text: str) -> None:
    result = ContactInfoHandler().handle(make_listing(description=text))

    assert not result.approved
    assert result.checked_by == "ContactInfoHandler"
    assert "telefon" in (result.reason or "")


def test_email_is_rejected() -> None:
    result = ContactInfoHandler().handle(make_listing(description="Yazın: handan@ornek.com"))

    assert not result.approved
    assert "e-posta" in (result.reason or "")


@pytest.mark.parametrize(
    "text",
    ["Fiyat 1500 TL, pazarlık payı var", "2023 model, 256 GB", "Ölçüler 120x60 cm", "Oda 305'te teslim"],
)
def test_ordinary_numbers_are_not_mistaken_for_phone_numbers(text: str) -> None:
    assert ContactInfoHandler().handle(make_listing(description=text)).approved


# --- Varsayılan zincir ----------------------------------------------------------------


def _chain_names(head: ModerationHandler) -> list[str]:
    names: list[str] = []
    current: ModerationHandler | None = head
    while current is not None:
        names.append(type(current).__name__)
        current = current._next
    return names


def test_default_chain_checks_contact_info_before_price_and_ai() -> None:
    assert _chain_names(build_default_chain(FakeAIAdapter())) == [
        "BannedWordsHandler",
        "ContactInfoHandler",
        "PriceSanityHandler",
        "AIModerationHandler",
    ]


def test_default_chain_does_not_call_ai_when_contact_info_rejects() -> None:
    ai = FakeAIAdapter()

    result = build_default_chain(ai).handle(
        make_listing(description="0532 123 45 67", price=Decimal("100"))
    )

    assert result.checked_by == "ContactInfoHandler"
    assert ai.moderate_calls == []

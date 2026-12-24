"""Composite ile Builder'ın birlikte çalışması: paket ilanın kurulması."""

from decimal import Decimal

import pytest

from nearswap.builder import MAX_TITLE_LENGTH, ListingDirector, StandardListingBuilder
from nearswap.items import ItemBundle, ListingItem, SingleItem
from nearswap.models import Category, ListingValidationError
from tests.helpers import make_listing

PHOTO = "https://ornek.com/paket.jpg"


def _item(name: str, price: str) -> SingleItem:
    return SingleItem(name, Decimal(price))


def _kitchen_set() -> ItemBundle:
    return ItemBundle("Mutfak seti").add(_item("Tava", "120")).add(_item("Tencere", "150")).add(_item("Bardak seti", "60"))


def _room() -> ItemBundle:
    return ItemBundle("Oda eşyaları").add(_item("Masa", "300")).add(_item("Sandalye", "100")).add(_kitchen_set())


def _builder() -> StandardListingBuilder:
    return StandardListingBuilder().set_owner("yurt-a", "pelin").set_category(Category.KITCHEN).add_photo(PHOTO)


def _problems(item: ListingItem, builder: StandardListingBuilder | None = None) -> list[str]:
    with pytest.raises(ListingValidationError) as error:
        (builder or _builder()).set_item(item).build()
    return error.value.problems


# --- Fiyat, başlık ve açıklama içindekilerden ---------------------------------------------


def test_listing_keeps_its_item_and_single_listings_have_none() -> None:
    bundle = _kitchen_set()
    assert _builder().set_item(bundle).build().item is bundle
    assert make_listing().item is None


def test_price_title_and_description_come_from_the_bundle() -> None:
    listing = _builder().set_item(_room()).build()
    assert (listing.price, listing.title) == (Decimal("730"), "Oda eşyaları")
    assert listing.description == _room().describe()
    assert listing.status == "taslak"


def test_given_title_and_seller_note_are_kept() -> None:
    listing = _builder().set_title("Toplu mutfak").set_description("Hepsi temiz.").set_item(_kitchen_set()).build()
    assert listing.title == "Toplu mutfak"
    assert listing.description.split("\n\n") == ["Hepsi temiz.", _kitchen_set().describe()]


def test_single_item_goes_through_the_same_path() -> None:
    listing = _builder().set_item(_item("Çalışma lambası", "150")).build()
    assert (listing.price, listing.title, listing.description) == (
        Decimal("150"),
        "Çalışma lambası",
        "- Çalışma lambası (150 ₺)",
    )


def test_bundle_listing_follows_the_same_state_rules() -> None:
    listing = _builder().set_item(_kitchen_set()).build()
    listing.publish()
    listing.reserve()
    listing.mark_sold()
    assert listing.status == "satildi"


# --- Doğrulama ------------------------------------------------------------------------------


def test_price_cannot_be_given_for_a_bundle_listing() -> None:
    builder = _builder().set_price(Decimal("999"))
    assert _problems(_kitchen_set(), builder) == ["Paket ilanında fiyat ayrıca girilmez; içindekilerden hesaplanır."]


def test_empty_bundles_are_rejected_by_name() -> None:
    assert '"Mutfak seti" paketi boş.' in _problems(ItemBundle("Mutfak seti"))
    room = ItemBundle("Oda").add(_item("Masa", "300")).add(_item("Sandalye", "100")).add(ItemBundle("Kitaplar"))
    assert _problems(room) == ['"Kitaplar" paketi boş.']


def test_bundle_needs_at_least_two_products_at_any_depth() -> None:
    assert _problems(ItemBundle("Mutfak").add(_item("Tava", "120"))) == ["Paket en az 2 ürün içermeli."]
    nested = ItemBundle("Oda").add(_item("Masa", "300")).add(ItemBundle("Mutfak").add(_item("Tava", "120")))
    assert _builder().set_item(nested).build().price == Decimal("420")


def test_bundle_total_must_be_positive_but_free_items_are_allowed() -> None:
    free = ItemBundle("Hediyeler").add(_item("Askı", "0")).add(_item("Kutu", "0"))
    assert _problems(free) == ["Fiyat sıfırdan büyük olmalı."]
    assert _builder().set_item(_kitchen_set().add(_item("Askı", "0"))).build().price == Decimal("330")


def test_too_long_bundle_name_is_rejected_as_a_title() -> None:
    bundle = ItemBundle("P" * (MAX_TITLE_LENGTH + 1)).add(_item("Tava", "120")).add(_item("Tencere", "150"))
    assert _problems(bundle) == [f"Başlık en fazla {MAX_TITLE_LENGTH} karakter olabilir."]


def test_bundle_problems_are_reported_with_the_other_problems() -> None:
    builder = StandardListingBuilder().set_price(Decimal("10"))
    assert _problems(ItemBundle("Mutfak seti"), builder) == [
        "Paket ilanında fiyat ayrıca girilmez; içindekilerden hesaplanır.",
        '"Mutfak seti" paketi boş.',
        "İlanın odası ve satıcısı belirtilmeli.",
        "Fiyat sıfırdan büyük olmalı.",
        "En az bir fotoğraf eklenmeli.",
        "Kategori seçilmeli.",
    ]


# --- Director -------------------------------------------------------------------------------


def test_director_builds_a_bundle_listing() -> None:
    listing = ListingDirector(StandardListingBuilder()).from_bundle(
        _room(),
        room_id="yurt-a",
        seller_id="pelin",
        category=Category.FURNITURE,
        photo_urls=[PHOTO, "https://ornek.com/2.jpg"],
        description="Pazar gününe kadar.",
    )
    assert (listing.title, listing.price, listing.category) == ("Oda eşyaları", Decimal("730"), Category.FURNITURE)
    assert listing.description.startswith("Pazar gününe kadar.\n\n- Oda eşyaları")
    assert len(listing.photos) == 2


def test_bundle_does_not_leak_into_the_next_listing() -> None:
    director = ListingDirector(StandardListingBuilder())
    director.from_bundle(_kitchen_set(), room_id="yurt-a", seller_id="pelin", category=Category.KITCHEN, photo_urls=[PHOTO])
    listing = director.from_form(
        room_id="yurt-a",
        seller_id="pelin",
        title="Lamba",
        price=Decimal("150"),
        category=Category.ELECTRONICS,
        description="",
        photo_urls=[PHOTO],
    )
    assert (listing.item, listing.description) == (None, "")

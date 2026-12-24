"""Composite kalıbı: tek ürün (Leaf), paket (Composite) ve ortak arayüz (Component)."""

from decimal import Decimal

import pytest

from nearswap.items import InvalidItemError, ItemBundle, ListingItem, SingleItem, format_price
from nearswap.models import NearSwapError


def _item(name: str, price: str) -> SingleItem:
    return SingleItem(name, Decimal(price))


def _kitchen_set() -> ItemBundle:
    """Mutfak seti: tava 120 + tencere 150 + bardak seti 60 = 330."""
    return ItemBundle("Mutfak seti").add(_item("Tava", "120")).add(_item("Tencere", "150")).add(_item("Bardak seti", "60"))


def _room() -> tuple[ItemBundle, ItemBundle]:
    """Oda eşyaları: masa 300 + sandalye 100 + mutfak seti 330 = 730."""
    kitchen = _kitchen_set()
    return ItemBundle("Oda eşyaları").add(_item("Masa", "300")).add(_item("Sandalye", "100")).add(kitchen), kitchen


# --- Component ------------------------------------------------------------------------------


def test_component_is_abstract_and_shared_by_leaf_and_composite() -> None:
    with pytest.raises(TypeError):
        ListingItem("Bir şey")  # type: ignore[abstract]
    assert issubclass(SingleItem, ListingItem) and issubclass(ItemBundle, ListingItem)
    assert issubclass(InvalidItemError, NearSwapError)


def test_child_management_exists_only_on_the_composite() -> None:
    for method in ("add", "remove", "children"):
        assert not hasattr(_item("Lamba", "150"), method)
        assert callable(getattr(ItemBundle("Paket"), method))


def test_client_code_treats_single_items_and_bundles_the_same_way() -> None:
    room, _ = _room()
    items: list[ListingItem] = [_item("Lamba", "150"), room]
    assert sum((item.price() for item in items), Decimal("0")) == Decimal("880")
    assert [item.count() for item in items] == [1, 5]


# --- Leaf -----------------------------------------------------------------------------------


def test_single_item_keeps_trimmed_name_price_and_count() -> None:
    item = _item("  Çalışma lambası ", "150")
    assert (item.name, item.price(), item.count()) == ("Çalışma lambası", Decimal("150"), 1)
    assert item.parent is None and item.find_problems() == []


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_empty_names_are_rejected(name: str) -> None:
    with pytest.raises(InvalidItemError, match="adı boş"):
        SingleItem(name, Decimal("10"))
    with pytest.raises(InvalidItemError, match="adı boş"):
        ItemBundle(name)


@pytest.mark.parametrize("price", ["-1", "-0.01"])
def test_negative_price_is_rejected_but_free_is_allowed(price: str) -> None:
    with pytest.raises(InvalidItemError, match='"Tava" ürününün fiyatı negatif'):
        _item("Tava", price)
    assert _item("Askı", "0").price() == Decimal("0")


def test_single_item_describes_itself_on_one_indented_line() -> None:
    assert _item("Tava", "120").describe() == "- Tava (120 ₺)"
    assert _item("Tava", "120").describe(depth=2) == "    - Tava (120 ₺)"


# --- Composite: fiyat ve sayım -------------------------------------------------------------


def test_empty_bundle_costs_nothing() -> None:
    bundle = ItemBundle("Mutfak seti")
    assert (bundle.price(), bundle.count(), bundle.children()) == (Decimal("0"), 0, ())


def test_price_and_count_include_every_level() -> None:
    room, kitchen = _room()
    assert (kitchen.price(), kitchen.count()) == (Decimal("330"), 3)
    assert (room.price(), room.count()) == (Decimal("730"), 5)


def test_price_is_exact_with_decimals() -> None:
    bundle = ItemBundle("Kırtasiye").add(_item("Kalem", "0.10")).add(_item("Silgi", "0.20"))
    assert bundle.price() == Decimal("0.30")


def test_price_follows_add_and_remove_at_any_depth() -> None:
    room, kitchen = _room()
    kitchen.add(_item("Çaydanlık", "70"))
    assert (room.price(), room.count()) == (Decimal("800"), 6)
    kitchen.remove(kitchen.children()[0])
    assert room.price() == Decimal("680")


# --- Composite: çocuk yönetimi -------------------------------------------------------------


def test_children_are_direct_items_in_order_and_a_copy() -> None:
    room, kitchen = _room()
    assert [child.name for child in room.children()] == ["Masa", "Sandalye", "Mutfak seti"]
    assert kitchen.parent is room and room.parent is None
    copy = list(room.children())
    copy.clear()
    assert len(room.children()) == 3


def test_add_sets_parent_and_remove_clears_it() -> None:
    first, second = ItemBundle("Birinci"), ItemBundle("İkinci")
    pan = _item("Tava", "120")
    assert first.add(pan) is first and pan.parent is first
    first.remove(pan)
    second.add(pan)
    assert pan.parent is second and first.children() == ()


def test_remove_needs_the_same_object_as_a_direct_child() -> None:
    room, kitchen = _room()
    with pytest.raises(InvalidItemError, match='"Tava" "Mutfak seti" paketinde değil'):
        kitchen.remove(_item("Tava", "120"))  # aynı adlı başka bir nesne
    with pytest.raises(InvalidItemError, match="paketinde değil"):
        room.remove(kitchen.children()[0])  # iç paketteki ürün
    assert room.count() == 5


def test_same_name_twice_is_fine_but_same_object_twice_is_not() -> None:
    bundle = ItemBundle("Sandalyeler").add(_item("Sandalye", "100")).add(_item("Sandalye", "100"))
    assert bundle.count() == 2
    chair = bundle.children()[0]
    with pytest.raises(InvalidItemError, match='"Sandalye" zaten "Sandalyeler" paketinde'):
        ItemBundle("Başka").add(chair)


@pytest.mark.parametrize("depth", [0, 1, 2])
def test_bundle_cannot_contain_itself_at_any_depth(depth: int) -> None:
    chain = [ItemBundle(f"Paket {i}") for i in range(depth + 1)]
    for outer, inner in zip(chain, chain[1:]):
        outer.add(inner)
    before = chain[-1].children()
    with pytest.raises(InvalidItemError, match="kendi içine|döngü"):
        chain[-1].add(chain[0])
    assert chain[-1].children() == before


# --- describe() ve find_problems() ----------------------------------------------------------


def test_nested_bundle_description_is_indented_by_level() -> None:
    room, _ = _room()
    assert room.describe().splitlines() == [
        "- Oda eşyaları (5 ürün, 730 ₺)",
        "  - Masa (300 ₺)",
        "  - Sandalye (100 ₺)",
        "  - Mutfak seti (3 ürün, 330 ₺)",
        "    - Tava (120 ₺)",
        "    - Tencere (150 ₺)",
        "    - Bardak seti (60 ₺)",
    ]
    assert ItemBundle("Kutu").describe() == "- Kutu (boş paket)"


def test_every_empty_bundle_is_reported() -> None:
    room, _ = _room()
    assert room.find_problems() == []
    inner = ItemBundle("Orta").add(_item("Sandalye", "100")).add(ItemBundle("Alt"))
    top = ItemBundle("Üst").add(inner).add(ItemBundle("Kitaplar"))
    assert top.find_problems() == ['"Alt" paketi boş.', '"Kitaplar" paketi boş.']


@pytest.mark.parametrize(
    ("value", "shown"),
    [("0", "0 ₺"), ("1250", "1.250 ₺"), ("99.5", "99,50 ₺"), ("1234567.89", "1.234.567,89 ₺")],
)
def test_prices_are_shown_in_turkish_format(value: str, shown: str) -> None:
    assert format_price(Decimal(value)) == shown

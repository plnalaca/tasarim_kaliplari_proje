"""Paket ilanın HTTP uçları ve kaydı: Composite'in uygulamaya bağlanması.

Paketin kendisi (ListingItem, SingleItem, ItemBundle) test_items.py'de, Builder ile kurulması
test_bundle_listing.py'de sınanır. Burada istekten pakete, paketten yanıta ve diske giden yol var.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from nearswap.ai import FakeAIAdapter
from nearswap.api import MAX_BUNDLE_DEPTH, MAX_BUNDLE_ITEMS, ItemIn, build_item, create_app
from nearswap.builder import ListingDirector, StandardListingBuilder
from nearswap.items import InvalidItemError, ItemBundle, SingleItem
from nearswap.models import Category
from nearswap.moderation import build_default_chain
from nearswap.service import ListingService
from nearswap.storage import JsonFileStore
from tests.helpers import make_listing


def _service(store: JsonFileStore | None = None) -> ListingService:
    ai = FakeAIAdapter(flagged_words=frozenset({"kopya"}))
    return ListingService(ai, build_default_chain(ai), ListingDirector(StandardListingBuilder()), store)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(_service()))


def _kitchen() -> dict[str, Any]:
    return {
        "name": "Mutfak seti",
        "items": [{"name": "Tava", "price": "120"}, {"name": "Tencere", "price": "150"}],
    }


def _room() -> dict[str, Any]:
    return {"name": "Oda eşyaları", "items": [{"name": "Masa", "price": "300"}, _kitchen()]}


def _body(item: dict[str, Any], **overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "room_id": "yurt-a",
        "seller_id": "handan",
        "category": "mutfak",
        "item": item,
        "photo_urls": ["https://ornek.com/paket.jpg"],
    }
    body.update(overrides)
    return body


# --- İstekten pakete: build_item -----------------------------------------------------------


def test_build_item_turns_a_price_into_a_single_item() -> None:
    item = build_item(ItemIn(name="Masa", price=Decimal("300")))

    assert isinstance(item, SingleItem)
    assert item.price() == Decimal("300")


def test_build_item_turns_nested_items_into_nested_bundles() -> None:
    item = build_item(ItemIn.model_validate(_room()))

    assert isinstance(item, ItemBundle)
    inner = item.children()[1]
    assert isinstance(inner, ItemBundle)
    assert [child.name for child in inner.children()] == ["Tava", "Tencere"]
    assert item.price() == Decimal("570")
    assert item.count() == 3


def test_build_item_rejects_price_and_items_together() -> None:
    spec = ItemIn(name="Mutfak seti", price=Decimal("10"), items=[ItemIn(name="Tava", price=Decimal("1"))])

    with pytest.raises(InvalidItemError, match="ikisi birden"):
        build_item(spec)


def test_build_item_rejects_a_product_without_price() -> None:
    with pytest.raises(InvalidItemError, match="fiyatı girilmeli"):
        build_item(ItemIn(name="Masa"))


def test_build_item_limits_how_deep_bundles_can_go() -> None:
    spec = ItemIn(name="Tava", price=Decimal("1"))
    for level in range(MAX_BUNDLE_DEPTH + 1):
        spec = ItemIn(name=f"Paket {level}", items=[spec, ItemIn(name=f"Ürün {level}", price=Decimal("1"))])

    with pytest.raises(InvalidItemError, match="düzey"):
        build_item(spec)


def test_build_item_limits_the_number_of_products() -> None:
    products = [ItemIn(name=f"Kitap {i}", price=Decimal("5")) for i in range(MAX_BUNDLE_ITEMS + 1)]

    with pytest.raises(InvalidItemError, match=str(MAX_BUNDLE_ITEMS)):
        build_item(ItemIn(name="Kitaplık", items=products))


# --- HTTP: POST /listings/bundle -----------------------------------------------------------


def test_bundle_listing_is_published_with_price_from_its_contents(client: TestClient) -> None:
    response = client.post("/listings/bundle", json=_body(_kitchen()))

    assert response.status_code == 201
    listing = response.json()
    assert listing["status"] == "aktif"
    assert listing["price"] == "270"
    assert listing["title"] == "Mutfak seti"


def test_bundle_listing_returns_the_whole_tree(client: TestClient) -> None:
    item = client.post("/listings/bundle", json=_body(_room())).json()["item"]

    assert item["kind"] == "paket"
    assert item["price"] == "570"
    assert item["count"] == 3
    masa, mutfak = item["items"]
    assert masa == {"name": "Masa", "kind": "urun", "price": "300", "count": 1, "items": []}
    assert mutfak["kind"] == "paket"
    assert [child["name"] for child in mutfak["items"]] == ["Tava", "Tencere"]


def test_bundle_listing_description_lists_the_contents(client: TestClient) -> None:
    listing = client.post("/listings/bundle", json=_body(_room(), description="Taşınıyorum.")).json()

    assert listing["description"].startswith("Taşınıyorum.")
    assert "Mutfak seti" in listing["description"]
    assert "Tencere" in listing["description"]


def test_bundle_listing_keeps_a_given_title(client: TestClient) -> None:
    listing = client.post("/listings/bundle", json=_body(_kitchen(), title="Mezuniyet indirimi")).json()

    assert listing["title"] == "Mezuniyet indirimi"


def test_single_listing_has_no_item(client: TestClient) -> None:
    body = {
        "room_id": "yurt-a",
        "seller_id": "handan",
        "title": "Roman seti",
        "price": "90",
        "category": "kitap",
        "photo_urls": ["https://ornek.com/kitap.jpg"],
    }

    assert client.post("/listings", json=body).json()["item"] is None


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"name": "Masa"}, "fiyatı girilmeli"),
        ({"name": "Mutfak seti", "price": "10", "items": [{"name": "Tava", "price": "1"}]}, "ikisi birden"),
        ({"name": "  ", "price": "10"}, "boş olamaz"),
        ({"name": "Masa", "price": "-5"}, "negatif"),
    ],
)
def test_malformed_bundle_is_rejected_with_422(client: TestClient, item: dict[str, Any], message: str) -> None:
    response = client.post("/listings/bundle", json=_body(item))

    assert response.status_code == 422
    assert response.json()["error"] == "gecersiz_paket"
    assert message in response.json()["detail"]


def test_empty_bundle_is_rejected_by_the_builder(client: TestClient) -> None:
    response = client.post("/listings/bundle", json=_body({"name": "Boş kutu", "items": []}))

    assert response.status_code == 422
    assert response.json()["error"] == "gecersiz_ilan"
    assert any("boş" in problem for problem in response.json()["problems"])


def test_bundle_with_one_product_is_rejected_by_the_builder(client: TestClient) -> None:
    response = client.post("/listings/bundle", json=_body({"name": "Tek tava", "items": [{"name": "Tava", "price": "1"}]}))

    assert response.status_code == 422
    assert any("en az" in problem for problem in response.json()["problems"])


def test_bundle_without_photo_is_rejected(client: TestClient) -> None:
    response = client.post("/listings/bundle", json=_body(_kitchen(), photo_urls=[]))

    assert response.status_code == 422
    assert any("fotoğraf" in problem for problem in response.json()["problems"])


def test_bundle_goes_through_the_moderation_chain(client: TestClient) -> None:
    item = {"name": "Kitaplar", "items": [{"name": "Roman", "price": "40"}, {"name": "Ara 0532 123 45 67", "price": "1"}]}

    response = client.post("/listings/bundle", json=_body(item))

    assert response.status_code == 422
    assert response.json()["error"] == "denetim_reddi"
    assert response.json()["checked_by"] == "ContactInfoHandler"


def test_bundle_listing_appears_on_the_room_board(client: TestClient) -> None:
    created = client.post("/listings/bundle", json=_body(_kitchen())).json()

    board = client.get("/rooms/yurt-a/listings").json()

    assert [listing["listing_id"] for listing in board] == [created["listing_id"]]
    assert board[0]["item"]["count"] == 2


def test_bundle_listing_keeps_its_contents_through_state_changes(client: TestClient) -> None:
    listing_id = client.post("/listings/bundle", json=_body(_room())).json()["listing_id"]

    reserved = client.post(f"/listings/{listing_id}/reserve").json()
    undone = client.post(f"/listings/{listing_id}/undo").json()["listing"]

    assert reserved["status"] == "rezerve"
    assert reserved["item"]["count"] == 3
    assert undone["status"] == "aktif"
    assert undone["item"]["price"] == "570"


# --- Kayıt: paket ağacı diske yazılıp geri okunur ---------------------------------------------


def test_bundle_survives_a_server_restart(tmp_path: Path) -> None:
    first = TestClient(create_app(_service(JsonFileStore(tmp_path))))
    listing_id = first.post("/listings/bundle", json=_body(_room())).json()["listing_id"]

    second = TestClient(create_app(_service(JsonFileStore(tmp_path))))
    item = second.get(f"/listings/{listing_id}").json()["item"]

    assert item["price"] == "570"
    assert item["items"][1]["name"] == "Mutfak seti"
    assert [child["name"] for child in item["items"][1]["items"]] == ["Tava", "Tencere"]


def test_store_round_trips_a_nested_bundle(tmp_path: Path) -> None:
    kitchen = ItemBundle("Mutfak seti").add(SingleItem("Tava", Decimal("120"))).add(SingleItem("Tencere", Decimal("150")))
    room = ItemBundle("Oda eşyaları").add(SingleItem("Masa", Decimal("300"))).add(kitchen)
    store = JsonFileStore(tmp_path)

    store.save_listings([make_listing(item=room, category=Category.KITCHEN)])
    loaded = store.load_listings()["l-1"].item

    assert isinstance(loaded, ItemBundle)
    assert loaded.price() == Decimal("570")
    assert loaded.describe() == room.describe()


def test_store_still_reads_listings_saved_without_item(tmp_path: Path) -> None:
    store = JsonFileStore(tmp_path)
    store.save_listings([make_listing()])

    assert store.load_listings()["l-1"].item is None


def test_store_skips_a_listing_whose_bundle_is_broken(tmp_path: Path) -> None:
    store = JsonFileStore(tmp_path)
    store.save_listings([make_listing(listing_id="iyi"), make_listing(listing_id="bozuk")])
    raw = (tmp_path / "listings.json").read_text(encoding="utf-8")
    broken = raw.replace('"listing_id": "bozuk"', '"listing_id": "bozuk", "item": {"name": "Kutu", "price": "-1"}')
    (tmp_path / "listings.json").write_text(broken, encoding="utf-8")

    assert list(store.load_listings()) == ["iyi"]

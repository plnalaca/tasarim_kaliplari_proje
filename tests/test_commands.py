"""Command kalıbı: komutların çalıştırılması, geri alınması ve işlem geçmişi."""

from collections.abc import Callable
from datetime import UTC
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nearswap.ai import FakeAIAdapter
from nearswap.api import create_app
from nearswap.builder import ListingDirector, StandardListingBuilder
from nearswap.commands import (
    CancelReservationCommand,
    CommandHistory,
    ListingCommand,
    MarkSoldCommand,
    PublishCommand,
    ReserveCommand,
)
from nearswap.models import (
    Category,
    InvalidTransitionError,
    Listing,
    ListingNotFoundError,
    NothingToUndoError,
)
from nearswap.moderation import build_default_chain
from nearswap.service import ListingService
from nearswap.states import ActiveState, DraftState, ListingState, ReservedState, SoldState
from nearswap.storage import JsonFileStore
from tests.helpers import make_listing

CommandType = Callable[[Listing], ListingCommand]

# (komut, başlangıç durumu, çalıştırınca beklenen durum)
CASES: list[tuple[CommandType, Callable[[], ListingState], str]] = [
    (PublishCommand, DraftState, "aktif"),
    (ReserveCommand, ActiveState, "rezerve"),
    (MarkSoldCommand, ActiveState, "satildi"),
    (MarkSoldCommand, ReservedState, "satildi"),
    (CancelReservationCommand, ReservedState, "aktif"),
]


# --- Komutlar -------------------------------------------------------------------------------


def test_command_interface_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        ListingCommand(make_listing())  # type: ignore[abstract]


@pytest.mark.parametrize(("command_type", "start", "expected"), CASES)
def test_execute_moves_listing_to_the_next_state(
    command_type: CommandType, start: Callable[[], ListingState], expected: str
) -> None:
    listing = make_listing(start())
    command_type(listing).execute()
    assert listing.status == expected


@pytest.mark.parametrize(("command_type", "start", "expected"), CASES)
def test_undo_returns_listing_to_the_previous_state(
    command_type: CommandType, start: Callable[[], ListingState], expected: str
) -> None:
    listing = make_listing(start())
    before = listing.status
    command = command_type(listing)
    command.execute()
    command.undo()
    assert listing.status == before


def test_every_command_has_a_readable_name() -> None:
    listing = make_listing()
    names = [command_type(listing).name for command_type, _, _ in CASES]
    assert names == [
        "yayınla",
        "rezerve et",
        "satıldı olarak işaretle",
        "satıldı olarak işaretle",
        "rezervasyonu iptal et",
    ]


def test_undo_before_execute_is_an_error() -> None:
    with pytest.raises(RuntimeError):
        ReserveCommand(make_listing(ActiveState())).undo()


# --- Invoker: CommandHistory ----------------------------------------------------------------


def test_run_records_the_command_with_a_utc_timestamp() -> None:
    history = CommandHistory()
    listing = make_listing()
    entry = history.run(PublishCommand(listing))
    assert entry.name == "yayınla"
    assert entry.executed_at.tzinfo is UTC
    assert history.entries("l-1") == (entry,)


def test_forbidden_action_is_rejected_and_not_recorded() -> None:
    history = CommandHistory()
    listing = make_listing(SoldState())
    with pytest.raises(InvalidTransitionError):
        history.run(ReserveCommand(listing))
    assert listing.status == "satildi"
    assert history.entries("l-1") == ()


def test_undo_last_undoes_only_the_last_command() -> None:
    history = CommandHistory()
    listing = make_listing()
    history.run(PublishCommand(listing))
    history.run(ReserveCommand(listing))
    history.run(MarkSoldCommand(listing))

    undone = history.undo_last("l-1")

    assert undone.name == "satıldı olarak işaretle"
    assert listing.status == "rezerve"
    assert [e.name for e in history.entries("l-1")] == ["yayınla", "rezerve et"]


def test_two_undos_in_a_row() -> None:
    history = CommandHistory()
    listing = make_listing()
    history.run(PublishCommand(listing))
    history.run(ReserveCommand(listing))
    history.run(MarkSoldCommand(listing))

    history.undo_last("l-1")
    history.undo_last("l-1")

    assert listing.status == "aktif"
    assert [e.name for e in history.entries("l-1")] == ["yayınla"]


def test_nothing_to_undo_raises_a_clear_error() -> None:
    history = CommandHistory()
    with pytest.raises(NothingToUndoError, match="geri alınacak"):
        history.undo_last("l-1")


def test_all_commands_can_be_undone_back_to_the_start() -> None:
    history = CommandHistory()
    listing = make_listing()
    history.run(PublishCommand(listing))
    history.run(ReserveCommand(listing))
    history.run(CancelReservationCommand(listing))
    for _ in range(3):
        history.undo_last("l-1")
    assert listing.status == "taslak"
    with pytest.raises(NothingToUndoError):
        history.undo_last("l-1")


def test_each_listing_has_its_own_history() -> None:
    history = CommandHistory()
    first = make_listing(listing_id="a")
    second = make_listing(listing_id="b")
    history.run(PublishCommand(first))
    history.run(PublishCommand(second))
    history.run(ReserveCommand(second))

    history.undo_last("a")

    assert first.status == "taslak"
    assert second.status == "rezerve"
    assert [e.name for e in history.entries("b")] == ["yayınla", "rezerve et"]


# --- Client: ListingService -----------------------------------------------------------------


def _service(store: JsonFileStore | None = None) -> ListingService:
    ai = FakeAIAdapter()
    return ListingService(ai, build_default_chain(ai), ListingDirector(StandardListingBuilder()), store)


def _publish(service: ListingService) -> Listing:
    return service.create_from_form(
        room_id="r-1",
        seller_id="u-1",
        title="Çalışma lambası",
        price=Decimal("150"),
        category=Category.ELECTRONICS,
        description="Az kullanılmış.",
        photo_urls=["https://example.com/lamba.jpg"],
    )


def test_service_records_every_state_change() -> None:
    service = _service()
    listing = _publish(service)
    service.reserve(listing.listing_id)
    service.mark_sold(listing.listing_id)
    names = [e.name for e in service.history(listing.listing_id)]
    assert names == ["yayınla", "rezerve et", "satıldı olarak işaretle"]


def test_service_undo_restores_the_previous_state() -> None:
    service = _service()
    listing = _publish(service)
    service.mark_sold(listing.listing_id)

    entry = service.undo_last(listing.listing_id)

    assert entry.name == "satıldı olarak işaretle"
    assert service.get(listing.listing_id).status == "aktif"


def test_service_undo_is_saved_to_disk(tmp_path: Path) -> None:
    service = _service(JsonFileStore(tmp_path))
    listing = _publish(service)
    service.mark_sold(listing.listing_id)
    service.undo_last(listing.listing_id)

    reloaded = _service(JsonFileStore(tmp_path))

    assert reloaded.get(listing.listing_id).status == "aktif"


def test_service_undo_and_history_need_an_existing_listing() -> None:
    service = _service()
    with pytest.raises(ListingNotFoundError):
        service.undo_last("yok")
    with pytest.raises(ListingNotFoundError):
        service.history("yok")


# --- API: /undo ve /history -----------------------------------------------------------------


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(_service()))


def _create(client: TestClient) -> str:
    body = {
        "room_id": "yurt-a",
        "seller_id": "pelin",
        "title": "Çalışma lambası",
        "price": "150",
        "category": "elektronik",
        "description": "Az kullanılmış.",
        "photo_urls": ["https://ornek.com/lamba.jpg"],
    }
    listing_id: str = client.post("/listings", json=body).json()["listing_id"]
    return listing_id


def test_api_undo_returns_the_undone_action_and_the_listing(client: TestClient) -> None:
    listing_id = _create(client)
    client.post(f"/listings/{listing_id}/sold")

    res = client.post(f"/listings/{listing_id}/undo")

    assert res.status_code == 200
    assert res.json()["undone"] == "satıldı olarak işaretle"
    assert res.json()["listing"]["status"] == "aktif"
    assert client.get(f"/listings/{listing_id}").json()["status"] == "aktif"


def test_api_history_lists_actions_in_order(client: TestClient) -> None:
    listing_id = _create(client)
    client.post(f"/listings/{listing_id}/reserve")
    client.post(f"/listings/{listing_id}/cancel-reservation")

    res = client.get(f"/listings/{listing_id}/history")

    assert res.status_code == 200
    assert [e["action"] for e in res.json()] == ["yayınla", "rezerve et", "rezervasyonu iptal et"]
    assert all(e["executed_at"] for e in res.json())


def test_api_undo_with_nothing_to_undo_returns_409(client: TestClient) -> None:
    listing_id = _create(client)
    client.post(f"/listings/{listing_id}/undo")  # yayınlamayı geri alır

    res = client.post(f"/listings/{listing_id}/undo")

    assert res.status_code == 409
    assert res.json()["error"] == "geri_alinacak_islem_yok"


def test_api_rejected_action_is_not_added_to_history(client: TestClient) -> None:
    listing_id = _create(client)
    client.post(f"/listings/{listing_id}/sold")

    assert client.post(f"/listings/{listing_id}/reserve").status_code == 409
    actions = [e["action"] for e in client.get(f"/listings/{listing_id}/history").json()]
    assert actions == ["yayınla", "satıldı olarak işaretle"]


def test_api_undo_and_history_of_unknown_listing_return_404(client: TestClient) -> None:
    assert client.post("/listings/yok/undo").status_code == 404
    assert client.get("/listings/yok/history").status_code == 404

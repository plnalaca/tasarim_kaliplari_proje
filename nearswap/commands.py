"""Command kalıbı: ilan işlemlerinin geri alınması ve işlem geçmişi.

Roller:
    Command          -> ListingCommand (name, execute, undo)
    ConcreteCommand  -> PublishCommand, ReserveCommand, MarkSoldCommand, CancelReservationCommand
    Invoker          -> CommandHistory
    Receiver         -> Listing (asıl işi State kalıbıyla yapar)
    Client           -> service.ListingService

Her işlem, kendi geri alma bilgisini (işlemden önceki durumu) taşıyan bir nesneye dönüşür.
Geçiş kuralları State kalıbında kalır: komut işi ilana devreder, izin verilmeyen işlem yine
InvalidTransitionError ile reddedilir ve geçmişe eklenmez.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime

from nearswap.models import Listing, NothingToUndoError
from nearswap.states import ListingState


class ListingCommand(ABC):
    """Command: bir ilan üzerinde yapılan, geri alınabilen tek işlem."""

    def __init__(self, listing: Listing) -> None:
        self._listing = listing
        self._previous: ListingState | None = None

    @property
    def listing(self) -> Listing:
        return self._listing

    @property
    @abstractmethod
    def name(self) -> str:
        """Kullanıcıya gösterilen işlem adı (örn. "rezerve et")."""

    @abstractmethod
    def execute(self) -> None:
        """İşlemi ilana uygular. İzin verilmeyen işlemde InvalidTransitionError fırlatır."""

    def undo(self) -> None:
        """İlanı işlemden önceki durumuna döndürür.

        Geri alma, geçiş tablosunun bir parçası değildir; bu yüzden durum, State nesneleri
        üzerinden değil doğrudan transition_to() ile eski haline getirilir.
        """
        if self._previous is None:
            raise RuntimeError(f"'{self.name}' komutu çalıştırılmadan geri alınamaz.")
        self._listing.transition_to(self._previous)
        self._previous = None

    def _remember_state(self) -> None:
        self._previous = self._listing.state


class PublishCommand(ListingCommand):
    @property
    def name(self) -> str:
        return "yayınla"

    def execute(self) -> None:
        self._remember_state()
        self._listing.publish()


class ReserveCommand(ListingCommand):
    @property
    def name(self) -> str:
        return "rezerve et"

    def execute(self) -> None:
        self._remember_state()
        self._listing.reserve()


class MarkSoldCommand(ListingCommand):
    @property
    def name(self) -> str:
        return "satıldı olarak işaretle"

    def execute(self) -> None:
        self._remember_state()
        self._listing.mark_sold()


class CancelReservationCommand(ListingCommand):
    @property
    def name(self) -> str:
        return "rezervasyonu iptal et"

    def execute(self) -> None:
        self._remember_state()
        self._listing.cancel_reservation()


@dataclass(frozen=True)
class HistoryEntry:
    """İşlem geçmişindeki tek kayıt: hangi komut, ne zaman çalıştırıldı."""

    command: ListingCommand
    executed_at: datetime

    @property
    def name(self) -> str:
        return self.command.name


class CommandHistory:
    """Invoker: komutları çalıştırır ve her ilan için ayrı bir geçmiş tutar."""

    def __init__(self) -> None:
        self._entries: dict[str, list[HistoryEntry]] = {}

    def run(self, command: ListingCommand) -> HistoryEntry:
        """Komutu çalıştırır. Yalnızca başarılı olan komut geçmişe eklenir."""
        command.execute()
        entry = HistoryEntry(command, datetime.now(UTC))
        self._entries.setdefault(command.listing.listing_id, []).append(entry)
        return entry

    def undo_last(self, listing_id: str) -> HistoryEntry:
        """İlandaki son işlemi geri alır ve geçmişten çıkarır."""
        entries = self._entries.get(listing_id)
        if not entries:
            raise NothingToUndoError(listing_id)
        entry = entries.pop()
        entry.command.undo()
        return entry

    def entries(self, listing_id: str) -> tuple[HistoryEntry, ...]:
        """İlanın geçmişi, en eski işlem başta olacak şekilde."""
        return tuple(self._entries.get(listing_id, ()))

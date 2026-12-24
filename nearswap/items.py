"""Composite kalıbı: tek ürün ve paket ilan.

Roller:
    Component  -> ListingItem (name, price(), describe())
    Leaf       -> SingleItem
    Composite  -> ItemBundle (add(), remove(), children())
    Client     -> builder.StandardListingBuilder, service.ListingService

Bir ilan tek bir üründen ya da bir paketten oluşabilir. Paketin içinde ürünler ya da başka
paketler olabilir (örneğin "Oda eşyaları" paketinin içinde "Mutfak seti" paketi). Paketin
fiyatı ve açıklaması içindekilerden hesaplanır; istemci tek ürünle paketi aynı arayüzle kullanır.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Self

from nearswap.models import NearSwapError

INDENT = "  "
"""describe() çıktısında her paket düzeyi için girinti."""


class InvalidItemError(NearSwapError):
    """Ürün ya da paket kurallara uymuyor (boş ad, negatif fiyat, döngü, aynı ürün iki yerde)."""


def format_price(value: Decimal) -> str:
    """Türkçe para gösterimi: 1250 -> "1.250 ₺", 99.5 -> "99,50 ₺"."""
    text = f"{value.quantize(Decimal('0.01')):,.2f}"
    text = text.replace(",", "_").replace(".", ",").replace("_", ".")
    if text.endswith(",00"):
        text = text[:-3]
    return f"{text} ₺"


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise InvalidItemError("Ürün ya da paket adı boş olamaz.")
    return cleaned


class ListingItem(ABC):
    """Component: ilanda satılan şey. Tek ürün de paket de bu arayüzle kullanılır."""

    def __init__(self, name: str) -> None:
        self._name = _clean_name(name)
        self._parent: ItemBundle | None = None

    @property
    def name(self) -> str:
        return self._name

    @property
    def parent(self) -> ItemBundle | None:
        """İçinde bulunduğu paket; en dıştaki öğe için None."""
        return self._parent

    @abstractmethod
    def price(self) -> Decimal:
        """Öğenin fiyatı. Pakette içindekilerin toplamıdır."""

    @abstractmethod
    def describe(self, depth: int = 0) -> str:
        """Kartta gösterilecek, satır satır açıklama. depth, girinti düzeyidir."""

    @abstractmethod
    def count(self) -> int:
        """İçerdiği tek ürün sayısı. Tek ürün için 1."""

    def find_problems(self) -> list[str]:
        """İlan olarak yayınlanmayı engelleyen sorunlar. Tek ürünün sorunu olmaz (kanca)."""
        return []


class SingleItem(ListingItem):
    """Leaf: tek bir ürün. Fiyatı kendisine aittir."""

    def __init__(self, name: str, price: Decimal) -> None:
        super().__init__(name)
        if price < 0:
            raise InvalidItemError(f'"{self.name}" ürününün fiyatı negatif olamaz.')
        self._price = price

    def price(self) -> Decimal:
        return self._price

    def describe(self, depth: int = 0) -> str:
        return f"{INDENT * depth}- {self.name} ({format_price(self._price)})"

    def count(self) -> int:
        return 1

    def __repr__(self) -> str:
        return f"SingleItem({self.name!r}, {self._price!r})"


class ItemBundle(ListingItem):
    """Composite: ürünlerden ve başka paketlerden oluşan paket."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self._children: list[ListingItem] = []

    # --- Çocuk yönetimi (yalnızca Composite'te) ----------------------------------------

    def add(self, item: ListingItem) -> Self:
        if item is self:
            raise InvalidItemError(f'"{self.name}" paketi kendi içine eklenemez.')
        if item.parent is not None:
            raise InvalidItemError(
                f'"{item.name}" zaten "{item.parent.name}" paketinde; önce oradan çıkarılmalı.'
            )
        if isinstance(item, ItemBundle) and item._contains(self):
            raise InvalidItemError(
                f'"{item.name}" paketi "{self.name}" paketini zaten içeriyor; döngü oluşur.'
            )
        self._children.append(item)
        item._parent = self
        return self

    def remove(self, item: ListingItem) -> Self:
        for index, child in enumerate(self._children):
            if child is item:
                del self._children[index]
                item._parent = None
                return self
        raise InvalidItemError(f'"{item.name}" "{self.name}" paketinde değil.')

    def children(self) -> tuple[ListingItem, ...]:
        """Doğrudan içindekiler, eklenme sırasıyla. Kopya döner; paketi değiştirmez."""
        return tuple(self._children)

    def _contains(self, item: ListingItem) -> bool:
        """item bu paketin içinde (herhangi bir derinlikte) mi?"""
        for child in self._children:
            if child is item:
                return True
            if isinstance(child, ItemBundle) and child._contains(item):
                return True
        return False

    # --- Component işlemleri: içindekilere devredilir -----------------------------------

    def price(self) -> Decimal:
        return sum((child.price() for child in self._children), Decimal("0"))

    def describe(self, depth: int = 0) -> str:
        prefix = INDENT * depth
        if not self._children:
            return f"{prefix}- {self.name} (boş paket)"
        header = f"{prefix}- {self.name} ({self.count()} ürün, {format_price(self.price())})"
        return "\n".join([header, *(child.describe(depth + 1) for child in self._children)])

    def count(self) -> int:
        return sum(child.count() for child in self._children)

    def find_problems(self) -> list[str]:
        if not self._children:
            return [f'"{self.name}" paketi boş.']
        problems: list[str] = []
        for child in self._children:
            problems.extend(child.find_problems())
        return problems

    def __repr__(self) -> str:
        return f"ItemBundle({self.name!r}, children={len(self._children)})"

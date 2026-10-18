from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ListingItem:
    external_id: str
    url: str


@dataclass(frozen=True)
class Extracted:
    field: str
    value: Any
    method: str
    source_url: str
    status: str = "ok"           # ok | missing | conflict
    note: str | None = None


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    listing_path: str
    parse_listing: Callable[[str, str], list[ListingItem]]

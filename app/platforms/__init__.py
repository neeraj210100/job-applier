"""Platform adapter registry."""

from __future__ import annotations

from .adzuna import AdzunaAdapter
from .base import AdapterError, FetchResult, JobListing, PlatformAdapter
from .demo import DemoAdapter
from .greenhouse import GreenhouseAdapter
from .instahyre import InstahyreAdapter
from .lever import LeverAdapter
from .remoteok import RemoteOkAdapter

_ADAPTERS: dict[str, PlatformAdapter] = {
    a.key: a
    for a in (
        DemoAdapter(),
        GreenhouseAdapter(),
        LeverAdapter(),
        RemoteOkAdapter(),
        AdzunaAdapter(),
        InstahyreAdapter(),
    )
}


def get_adapter(key: str) -> PlatformAdapter:
    if key not in _ADAPTERS:
        raise AdapterError(f"Unknown platform: {key}")
    return _ADAPTERS[key]


def all_adapters() -> list[PlatformAdapter]:
    return list(_ADAPTERS.values())


def catalog() -> list[dict]:
    return [a.catalog_entry() for a in _ADAPTERS.values()]


__all__ = [
    "AdapterError",
    "FetchResult",
    "JobListing",
    "PlatformAdapter",
    "all_adapters",
    "catalog",
    "get_adapter",
]

"""Mic model adapters: map a configured address to host audio device settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from benchgate.instruments.errors import ConfigError

from .logitech_c930e import LogitechC930eAdapter

if TYPE_CHECKING:
    from benchgate.instruments.audio.adapters.base import MicModelAdapter

ADAPTER_REGISTRY: dict[str, type[MicModelAdapter]] = {
    "logitech_c930e": LogitechC930eAdapter,
}


def get_adapter(name: str) -> MicModelAdapter:
    cls = ADAPTER_REGISTRY.get(name)
    if cls is None:
        raise ConfigError(
            f"Unknown mic adapter {name!r}; known: {sorted(ADAPTER_REGISTRY)}"
        )
    return cls()

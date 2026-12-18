"""Host audio capture — device-agnostic PortAudio surface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class HostInputDevice:
    index: int
    name: str
    max_input_channels: int
    default_sample_rate: float


@runtime_checkable
class AudioInputBackend(Protocol):
    """Lowest layer: list inputs and record PCM by device index."""

    def list_input_devices(self) -> list[HostInputDevice]:
        ...

    def record(
        self,
        device_index: int,
        *,
        sample_rate_hz: float,
        duration_s: float,
        input_channel: int,
    ) -> list[float]:
        ...

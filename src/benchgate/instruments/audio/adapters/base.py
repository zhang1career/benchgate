"""Mic model adapter contract (switch C930e → another webcam by registry name)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from benchgate.instruments.audio.backend import AudioInputBackend, HostInputDevice


@dataclass(frozen=True)
class ResolvedMicInput:
    device_index: int
    device_name: str
    sample_rate_hz: float
    input_channel: int


@runtime_checkable
class MicModelAdapter(Protocol):
    adapter_id: str

    def resolve(
        self,
        backend: AudioInputBackend,
        *,
        address: str,
        sample_rate_hz: float | None,
        input_channel: int | None,
    ) -> ResolvedMicInput:
        ...

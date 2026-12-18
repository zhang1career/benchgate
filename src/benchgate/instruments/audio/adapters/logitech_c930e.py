"""Logitech Webcam C930e integrated microphone."""

from __future__ import annotations

from benchgate.instruments.errors import ConfigError

from ..backend import AudioInputBackend, HostInputDevice
from .base import ResolvedMicInput

DEFAULT_SAMPLE_RATE_HZ = 48_000.0
DEFAULT_INPUT_CHANNEL = 0
FALLBACK_NAME = "Logitech Webcam C930e"


class LogitechC930eAdapter:
    adapter_id = "logitech_c930e"

    def resolve(
        self,
        backend: AudioInputBackend,
        *,
        address: str,
        sample_rate_hz: float | None,
        input_channel: int | None,
    ) -> ResolvedMicInput:
        needle = address.strip() or FALLBACK_NAME
        devices = backend.list_input_devices()
        matches = [dev for dev in devices if needle in dev.name]
        if not matches:
            known = [d.name for d in devices]
            raise ConfigError(
                f"No input device name contains {needle!r}; "
                f"available inputs: {known!r}"
            )
        if len(matches) > 1:
            raise ConfigError(
                f"Multiple input devices match {needle!r}: {[m.name for m in matches]!r}"
            )
        match = matches[0]
        rate = float(sample_rate_hz or DEFAULT_SAMPLE_RATE_HZ)
        ch = DEFAULT_INPUT_CHANNEL if input_channel is None else int(input_channel)
        if ch >= match.max_input_channels:
            raise ConfigError(
                f"C930e channel {ch} invalid for {match.name!r} "
                f"(max_input_channels={match.max_input_channels})"
            )
        return ResolvedMicInput(
            device_index=match.index,
            device_name=match.name,
            sample_rate_hz=rate,
            input_channel=ch,
        )

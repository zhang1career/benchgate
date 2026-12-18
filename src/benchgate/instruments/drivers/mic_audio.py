"""Mic role driver: ``AudioRecorder`` via adapter + PortAudio backend."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from ..audio.adapters import get_adapter
from ..audio.portaudio_backend import PortAudioBackend
from ..base import Instrument
from ..errors import ConfigError
from ..types import AudioRecordConfig, AudioRecording, InstrumentInfo

DRIVER_NAME = "mic_audio"


class MicAudio(Instrument):
    """Top-level mic instrument: delegates hardware to a named model adapter."""

    def __init__(
        self,
        name: str,
        address: str,
        *,
        adapter: str = "logitech_c930e",
        sample_rate_hz: float | None = None,
        input_channel: int | None = None,
        **kwargs: object,
    ) -> None:
        from ..types import RetryPolicy

        retry = kwargs.get("retry")
        super().__init__(name, address, retry=retry if isinstance(retry, RetryPolicy) else None)
        self._adapter_name = str(adapter)
        self._default_rate = sample_rate_hz
        self._default_channel = input_channel
        self._backend = PortAudioBackend()
        self._resolved = None

    @property
    def info(self) -> InstrumentInfo:
        meta = {}
        if self._resolved:
            meta = {
                "adapter": self._adapter_name,
                "device_name": self._resolved.device_name,
                "device_index": str(self._resolved.device_index),
            }
        return InstrumentInfo(
            driver=DRIVER_NAME,
            address=self._address,
            transport="portaudio",
            idn=f"mic_audio adapter={self._adapter_name}",
            metadata=meta,
        )

    def connect(self) -> None:
        adapter = get_adapter(self._adapter_name)
        self._resolved = adapter.resolve(
            self._backend,
            address=self._address,
            sample_rate_hz=self._default_rate,
            input_channel=self._default_channel,
        )

    def disconnect(self) -> None:
        self._resolved = None

    def record(self, config: AudioRecordConfig | None = None) -> AudioRecording:
        if self._resolved is None:
            raise ConfigError("MicAudio.record() called before connect()")
        cfg = config or AudioRecordConfig()
        rate = float(cfg.sample_rate_hz or self._resolved.sample_rate_hz)
        duration = max(0.05, float(cfg.duration_s))
        samples = self._backend.record(
            self._resolved.device_index,
            sample_rate_hz=rate,
            duration_s=duration,
            input_channel=self._resolved.input_channel,
        )
        n = len(samples)
        time_s = (np.arange(n, dtype=np.float64) / rate).astype(np.float64)
        ts = datetime.now(timezone.utc)
        return AudioRecording(
            time_s=time_s,
            samples=np.asarray(samples, dtype=np.float32),
            sample_rate_hz=rate,
            channel=self._resolved.input_channel,
            timestamp=ts,
            metadata={
                "adapter": self._adapter_name,
                "device_name": self._resolved.device_name,
                "device_index": self._resolved.device_index,
            },
        )

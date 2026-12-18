"""sounddevice (PortAudio) implementation."""

from __future__ import annotations

import numpy as np

from benchgate.instruments.errors import InstrumentConnectionError, InstrumentError

from .backend import AudioInputBackend, HostInputDevice


class PortAudioBackend(AudioInputBackend):
    def list_input_devices(self) -> list[HostInputDevice]:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise InstrumentConnectionError(
                "sounddevice is not installed; pip install 'benchgate[audio]'"
            ) from exc
        out: list[HostInputDevice] = []
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_input_channels"] < 1:
                continue
            out.append(
                HostInputDevice(
                    index=i,
                    name=str(dev["name"]),
                    max_input_channels=int(dev["max_input_channels"]),
                    default_sample_rate=float(dev["default_samplerate"]),
                )
            )
        return out

    def record(
        self,
        device_index: int,
        *,
        sample_rate_hz: float,
        duration_s: float,
        input_channel: int,
    ) -> list[float]:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise InstrumentConnectionError(
                "sounddevice is not installed; pip install 'benchgate[audio]'"
            ) from exc
        n_frames = max(1, int(round(sample_rate_hz * duration_s)))
        dev = sd.query_devices(device_index, "input")
        max_ch = int(dev["max_input_channels"])
        if input_channel < 0 or input_channel >= max_ch:
            raise InstrumentError(
                f"input_channel {input_channel} out of range for device (max {max_ch - 1})"
            )
        data = sd.rec(
            n_frames,
            samplerate=sample_rate_hz,
            channels=max_ch,
            dtype="float32",
            device=device_index,
        )
        sd.wait()
        mono = np.asarray(data[:, input_channel], dtype=np.float64)
        if not np.any(np.abs(mono) > 1e-12):
            raise InstrumentError(
                "audio capture is all zeros (mic permission denied or wrong device?)"
            )
        return mono.tolist()

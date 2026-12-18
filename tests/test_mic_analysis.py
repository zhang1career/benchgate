"""Unit tests for mic analysis (no hardware)."""

from __future__ import annotations

import math

import numpy as np

from benchgate.instruments.types import AudioRecording
from benchgate.mic.analysis import analyze_recording, band_peak_dbfs, magnitude_spectrum
from benchgate.instruments.audio.adapters.logitech_c930e import LogitechC930eAdapter
from benchgate.instruments.audio.backend import HostInputDevice


class _FakeBackend:
    def list_input_devices(self):
        return [
            HostInputDevice(
                index=3,
                name="Logitech Webcam C930e",
                max_input_channels=2,
                default_sample_rate=48000.0,
            )
        ]

    def record(self, device_index, *, sample_rate_hz, duration_s, input_channel):
        return [0.0]


def test_c930e_adapter_resolves_by_name():
    adapter = LogitechC930eAdapter()
    resolved = adapter.resolve(
        _FakeBackend(),
        address="Logitech Webcam C930e",
        sample_rate_hz=None,
        input_channel=None,
    )
    assert resolved.device_index == 3
    assert resolved.sample_rate_hz == 48000.0


def test_sine_peak_near_frequency():
    fs = 48_000.0
    n = int(fs)
    t = np.arange(n) / fs
    f0 = 4000.0
    x = 0.1 * np.sin(2 * math.pi * f0 * t)
    rec = AudioRecording(
        time_s=t.astype(np.float64),
        samples=x.astype(np.float32),
        sample_rate_hz=fs,
        channel=0,
        timestamp=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )
    spec, derived = analyze_recording(rec, bands_hz={"4k": 4000.0})
    assert abs(derived["peak_freq_hz"] - f0) < 50.0
    assert derived["band_4k_dbfs"] > -40.0
    assert band_peak_dbfs(spec, 4000.0) == derived["band_4k_dbfs"]

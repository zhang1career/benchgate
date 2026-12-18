"""PCM → dBFS metrics and magnitude spectrum (relative A/B, not SPL)."""

from __future__ import annotations

from typing import Any

import numpy as np

from benchgate.instruments.types import AudioRecording, AudioSpectrum


def _a_weight_linear(freq_hz: np.ndarray) -> np.ndarray:
    """IEC 61672-inspired A-weighting magnitude (no +20000² term in denominator)."""
    f2 = np.maximum(freq_hz, 1.0) ** 2
    c1 = 12194.0**2
    num = c1 * f2**2
    den = (
        (f2 + 20.6**2)
        * np.sqrt((f2 + 107.7**2) * (f2 + 737.9**2) + 1e-30)
        * (f2 + c1)
    )
    return num / den


def rms_dbfs(samples: np.ndarray) -> float:
    x = np.asarray(samples, dtype=np.float64)
    if x.size == 0:
        return float("-inf")
    rms = float(np.sqrt(np.mean(x * x)))
    if rms <= 1e-15:
        return float("-inf")
    return 20.0 * np.log10(rms)


def magnitude_spectrum(rec: AudioRecording) -> AudioSpectrum:
    x = np.asarray(rec.samples, dtype=np.float64)
    n = x.size
    if n < 8:
        raise ValueError("audio too short for spectrum")
    win = np.hanning(n)
    spec = np.fft.rfft(x * win)
    freq = np.fft.rfftfreq(n, d=1.0 / rec.sample_rate_hz)
    mag = np.abs(spec) / (np.sum(win) / 2.0)
    mag = np.maximum(mag, 1e-20)
    dbfs = 20.0 * np.log10(mag)
    return AudioSpectrum(
        freq_hz=freq.astype(np.float64),
        magnitude_dbfs=dbfs.astype(np.float64),
        timestamp=rec.timestamp,
        metadata=dict(rec.metadata),
    )


def band_peak_dbfs(spec: AudioSpectrum, center_hz: float, *, bandwidth_hz: float = 400.0) -> float:
    f = spec.freq_hz
    m = spec.magnitude_dbfs
    mask = np.abs(f - center_hz) <= bandwidth_hz / 2.0
    if not np.any(mask):
        return float("-inf")
    return float(np.max(m[mask]))


def analyze_recording(
    rec: AudioRecording,
    *,
    bands_hz: dict[str, float] | None = None,
    peak_min_hz: float = 100.0,
) -> tuple[AudioSpectrum, dict[str, Any]]:
    x = np.asarray(rec.samples, dtype=np.float64)
    x = x - float(np.mean(x))
    spec = magnitude_spectrum(
        AudioRecording(
            time_s=rec.time_s,
            samples=x.astype(np.float32),
            sample_rate_hz=rec.sample_rate_hz,
            channel=rec.channel,
            timestamp=rec.timestamp,
            metadata=rec.metadata,
        )
    )
    peak = float(np.max(np.abs(x)))
    clipped = bool(peak >= 0.99)

    rms = rms_dbfs(x)
    n = x.size
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, d=1.0 / rec.sample_rate_hz)
    ref = float(_a_weight_linear(np.array([1000.0]))[0])
    w = _a_weight_linear(f) / ref
    x_a = np.fft.irfft(X * w, n=n)
    a_rms_dbfs = rms_dbfs(x_a)

    mask_peak = spec.freq_hz >= peak_min_hz
    if not np.any(mask_peak):
        peak_hz = 0.0
        peak_mag = float("-inf")
    else:
        idx = np.where(mask_peak)[0][int(np.argmax(spec.magnitude_dbfs[mask_peak]))]
        peak_hz = float(spec.freq_hz[idx])
        peak_mag = float(spec.magnitude_dbfs[idx])

    bands = bands_hz or {"4k": 4000.0, "8k": 8000.0}
    band_out: dict[str, float] = {}
    for name, hz in bands.items():
        band_out[f"band_{name}_dbfs"] = band_peak_dbfs(spec, float(hz))

    derived: dict[str, Any] = {
        "rms_dbfs": rms,
        "a_weighted_dbfs": a_rms_dbfs,
        "peak_dbfs": float(20.0 * np.log10(peak)) if peak > 1e-15 else float("-inf"),
        "peak_freq_hz": peak_hz,
        "peak_spectrum_dbfs": peak_mag,
        "clipped": float(clipped),
        "sample_rate_hz": float(rec.sample_rate_hz),
        "n_samples": float(n),
        "duration_s": float(n / rec.sample_rate_hz),
        **band_out,
    }
    return spec, derived

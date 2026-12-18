"""Store a mic role capture + derived spectrum metrics."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from benchgate.instruments.capabilities import AudioRecorder
from benchgate.instruments.registry import Bench
from benchgate.instruments.types import AudioRecordConfig, AudioRecording, AudioSpectrum
from benchgate.lab.store import LabDataStore
from benchgate.mic.analysis import analyze_recording


def capture_mic_session(
    bench: Bench,
    store: LabDataStore,
    *,
    role: str = "mic",
    instrument: str | None = None,
    duration_s: float = 2.0,
    sample_rate_hz: float | None = None,
    bands_hz: dict[str, float] | None = None,
    design: str | None = None,
    component_ref: str | None = None,
    tags: list[str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    inst = bench.select(role=role, instrument=instrument)
    if not isinstance(inst, AudioRecorder):
        raise TypeError(f"Instrument for role {role!r} is not an AudioRecorder")
    try:
        rec = inst.record(
            AudioRecordConfig(duration_s=duration_s, sample_rate_hz=sample_rate_hz)
        )
        spec, derived = analyze_recording(rec, bands_hz=bands_hz)
        bound = bench.instrument_for_role(role)
        meta = store.write_session(
            design=design,
            component_ref=component_ref,
            tags=tags or ["mic"],
            notes=notes,
            roles={role: bound},
            instruments={role: inst.name},
            payloads={
                "mic_pcm": ("audio", rec),
                "mic_spectrum": ("audio_spectrum", spec),
            },
            derived={k: float(v) for k, v in derived.items() if isinstance(v, (int, float))},
            captured_at=datetime.now(timezone.utc),
        )
        return {
            "session_id": meta.session_id,
            "derived": derived,
            "recording": _recording_summary(rec),
        }
    finally:
        inst.disconnect()


def _recording_summary(rec: AudioRecording) -> dict[str, Any]:
    return {
        "sample_rate_hz": rec.sample_rate_hz,
        "channel": rec.channel,
        "n_samples": len(rec),
        "metadata": dict(rec.metadata),
    }

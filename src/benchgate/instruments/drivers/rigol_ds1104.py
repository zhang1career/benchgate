"""Rigol DS1104Z oscilloscope driver (USB VISA, SCPI).

Implements ``Oscilloscope``. Ported from the standalone DS1104 capture script;
the inline SCPI sequence is wrapped behind the capability methods and runs under
the uniform retry policy. Only the DS1104Z is targeted (no DS1000 family base).

NOTE: USB capture is validated on the system VISA backend (NI-VISA);
``ResourceManager("@py")`` does not enumerate this scope reliably, so the VISA
backend defaults to the system backend and is overridable per instrument.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np

from ..base import Instrument, run_with_retry
from ..errors import TimeoutInstrumentError
from ..transport import VisaTransport
from ..types import InstrumentInfo, RetryPolicy, TriggerConfig, TriggerSlope, Waveform

_CAPTURE_WALL_S = 25.0
_WAV_ATTEMPTS = 3

DRIVER_NAME = "rigol_ds1104z"

_MEAS_INVALID = frozenset({"9.9E37", "MEASURE ERROR!", "*****"})


def _parse_meas(raw: str) -> float | None:
    text = raw.strip()
    if text.upper() in _MEAS_INVALID:
        return None
    try:
        v = float(text)
        return None if v > 1e30 else v
    except ValueError:
        return None


class DS1104Scope(Instrument):
    def __init__(
        self,
        name: str,
        address: str,
        *,
        timeout_ms: int = 25_000,
        visa_backend: str | None = None,
        retry: RetryPolicy | None = None,
        transport: VisaTransport | None = None,
    ) -> None:
        super().__init__(name, address, retry=retry)
        self._t = transport or VisaTransport(address, timeout_ms=timeout_ms, backend=visa_backend)
        self._idn = ""
        self._channel_vertical: dict[int, tuple[float | None, float | None]] = {}

    @property
    def info(self) -> InstrumentInfo:
        return InstrumentInfo(
            driver=DRIVER_NAME,
            address=self._address,
            transport="visa",
            idn=self._idn,
        )

    def connect(self) -> None:
        self._t.open()
        self._idn = run_with_retry(self.retry, lambda: self._t.query("*IDN?").strip(), op="ds1104.idn")

    def disconnect(self) -> None:
        self._t.close()

    def identify(self) -> str:
        return self._idn

    def auto_setup(self) -> None:
        self._t.write(":AUT")
        time.sleep(2.0)

    def configure_trigger(self, config: TriggerConfig) -> None:
        slope = "POS" if config.slope == TriggerSlope.RISING else "NEG"
        self._t.write(":TRIG:MODE EDGE")
        self._t.write(f":TRIG:EDGE:SOUR CHAN{config.source_channel}")
        self._t.write(f":TRIG:EDGE:SLOP {slope}")
        self._t.write(f":TRIG:EDGE:LEV {config.level_v}")

    def set_timebase(self, seconds_per_div: float) -> None:
        self._t.write(f":TIM:SCAL {seconds_per_div}")
        time.sleep(0.05)

    def enable_channel(self, channel: int = 1, enabled: bool = True) -> None:
        self._t.write(f":CHAN{channel}:DISP {'ON' if enabled else 'OFF'}")

    def configure_channel(
        self, channel: int, *, vdiv: float | None = None, offset_v: float | None = None
    ) -> None:
        """Override vertical scale before the next capture on this channel."""
        self._channel_vertical[channel] = (vdiv, offset_v)

    def _prepare_dc_channel(self, channel: int) -> None:
        """Rough 0–3.3 V window for bench TP / IOUT probes (10x)."""
        self._t.write(f":CHAN{channel}:COUP DC")
        override = self._channel_vertical.get(channel)
        if override and override[0] is not None:
            scal = float(override[0])
            offs = -15.0 if override[1] is None else float(override[1])
        elif channel in (3,):
            scal, offs = 1.0, -2.0
        elif channel in (4,):
            scal, offs = 0.2, -0.5
        else:
            scal, offs = 0.5, -1.5
        self._t.write(f":CHAN{channel}:SCAL {scal}")
        self._t.write(f":CHAN{channel}:OFFS {offs}")
        self._t.write(f":CHAN{channel}:PROB 10")

    def _meas_level(self, channel: int) -> dict[str, float | None]:
        self._t.write(":MEAS:CLE")
        time.sleep(0.05)
        out: dict[str, float | None] = {}
        for key in ("VAVG", "VMAX", "VMIN", "VRMS"):
            raw = self._t.query(f":MEAS:ITEM? {key},CHAN{channel}").strip()
            out[key.lower()] = _parse_meas(raw)
        vavg = out.get("vavg")
        if vavg is None and out.get("vmax") is not None and out.get("vmin") is not None:
            out["vavg"] = (out["vmax"] + out["vmin"]) / 2.0
        return out

    def single_capture(self) -> None:
        self._t.write(":SING")

    def wait_acquired(self, timeout_s: float = 5.0) -> bool:
        """True when Rigol reports trigger done (TD), not while still STOP before arm."""
        deadline = time.monotonic() + timeout_s
        saw_active = False
        while time.monotonic() < deadline:
            stat = self._t.query(":TRIG:STAT?").strip().upper()
            if stat in {"ARM", "WAIT", "RUN", "TD"}:
                saw_active = True
            if stat == "TD":
                return True
            if saw_active and stat == "STOP":
                time.sleep(0.08)
                if self._t.query(":TRIG:STAT?").strip().upper() == "TD":
                    return True
            time.sleep(0.05)
        return False

    def acquire_free_run(self) -> None:
        """One screen of whatever is on the input, including a flat level."""
        self._t.write(":TRIG:SWE AUTO")
        self._t.write(":RUN")
        time.sleep(1.0)
        self._t.write(":STOP")
        time.sleep(0.55)

    def _wav_payload_bytes(self, *, deadline: float) -> bytes:
        """Rigol WAV:DATA; one read style per attempt (no binary→block mix on USB)."""
        last_err: Exception | None = None
        for attempt in range(_WAV_ATTEMPTS):
            if time.monotonic() > deadline:
                raise TimeoutInstrumentError("ds1104 WAV:DATA wall timeout")
            try:
                data = self._t.query_binary_values(
                    ":WAV:DATA?", datatype="B", container=np.array
                )
                if len(data) > 0:
                    return bytes(np.asarray(data, dtype=np.uint8))
            except TimeoutInstrumentError:
                raise
            except Exception as ex:
                last_err = ex
            time.sleep(0.12 * (attempt + 1))
        if last_err is not None:
            raise RuntimeError(str(last_err))
        return b""

    def acquire_rising_edge(
        self, channel: int, *, level_v: float = 8.0, timeout_s: float = 5.0
    ) -> bool:
        """Arm CHAN{n} rising-edge trigger, single acquire (motor VOUT PWM)."""
        self._prepare_dc_channel(channel)
        self._t.write(":TRIG:MODE EDGE")
        self._t.write(f":TRIG:EDGE:SOUR CHAN{channel}")
        self._t.write(":TRIG:EDGE:SLOP POS")
        self._t.write(f":TRIG:EDGE:LEV {level_v}")
        self._t.write(":TRIG:SWE NORM")
        self._t.write(":SING")
        if not self.wait_acquired(timeout_s=max(timeout_s, 3.0)):
            raise RuntimeError(f"DS1104: trigger timeout CHAN{channel} level={level_v}")

    def capture_waveform(self, channel: int = 1, *, skip_acquire: bool = False) -> Waveform:
        def _do() -> Waveform:
            deadline = time.monotonic() + _CAPTURE_WALL_S
            if not skip_acquire:
                self._prepare_dc_channel(channel)
                self.acquire_free_run()
            ch = f"CHAN{channel}"
            self._t.write(f":WAV:SOUR {ch}")
            self._t.write(":WAV:MODE NORM")
            self._t.write(":WAV:FORM BYTE")
            time.sleep(0.05)
            data = np.array([], dtype=np.uint8)
            last_err: Exception | None = None
            for attempt in range(_WAV_ATTEMPTS):
                if time.monotonic() > deadline:
                    raise TimeoutInstrumentError("ds1104 capture_waveform wall timeout")
                try:
                    raw = self._wav_payload_bytes(deadline=deadline)
                    data = np.frombuffer(raw, dtype=np.uint8) if raw else np.array([], dtype=np.uint8)
                except TimeoutInstrumentError:
                    raise
                except Exception as ex:
                    last_err = ex
                    data = np.array([], dtype=np.uint8)
                if len(data) > 0:
                    break
                if skip_acquire:
                    self._t.write(":STOP")
                    time.sleep(0.2)
                elif time.monotonic() < deadline - 2.0:
                    self.acquire_free_run()
            scaling: dict[str, float | str | None] = {}
            for key, cmd in (
                ("scale_vdiv", f":CHAN{channel}:SCAL?"),
                ("offset_v", f":CHAN{channel}:OFFS?"),
                ("probe", f":CHAN{channel}:PROB?"),
            ):
                try:
                    scaling[key] = float(self._t.query(cmd))
                except Exception:
                    pass

            if len(data) > 0:
                xinc = float(self._t.query(":WAV:XINC?"))
                xorg = float(self._t.query(":WAV:XOR?"))
                yinc = float(self._t.query(":WAV:YINC?"))
                yorg = float(self._t.query(":WAV:YOR?"))
                yref = float(self._t.query(":WAV:YREF?"))
                samples = np.asarray(data, dtype=float)
                voltage = (samples - yref - yorg) * yinc
                time_s = np.arange(len(voltage)) * xinc + xorg
                scaling.update({"xinc": xinc, "xorg": xorg, "yinc": yinc, "yorg": yorg, "yref": yref})
                source = "wav"
            else:
                detail = f"WAV:DATA empty CH{channel}"
                if last_err is not None:
                    detail = f"{detail}: {last_err}"
                raise RuntimeError(detail)

            scaling["capture_source"] = "wav"
            scaling["visa_backend"] = self._t.backend or "system"
            xinc_f = scaling.get("xinc")
            sr = None
            if isinstance(xinc_f, float) and xinc_f > 0 and xinc_f < 1e30:
                sr = 1.0 / xinc_f
            return Waveform(
                time_s=time_s,
                voltage_v=voltage,
                channel=channel,
                timestamp=datetime.now(timezone.utc),
                sample_rate_hz=sr,
                raw_adc=np.asarray(data) if len(data) else None,
                scaling=scaling,
            )

        return run_with_retry(self.retry, _do, op="ds1104.capture")

    def screenshot_png(self) -> bytes:
        def _do() -> bytes:
            self._t.write(":DISP:DATA? ON,0,PNG")
            return self._t.read_raw()

        return run_with_retry(self.retry, _do, op="ds1104.screenshot")

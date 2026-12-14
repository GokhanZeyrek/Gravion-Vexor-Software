"""Real-time Windows WASAPI Loopback audio spectrum analyzer (pure ctypes).

Captures system playback audio without external dependencies and computes
12 logarithmically spaced equalizer bands via the Goertzel algorithm.
When no audio is playing, bands decay cleanly to 0.0.
"""

from __future__ import annotations

from collections import deque
import ctypes
from ctypes import wintypes
import math
import struct
import threading
import time
from typing import Deque, List, Tuple


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_guid(s: str) -> _GUID:
    p = s.strip("{}").split("-")
    return _GUID(
        int(p[0], 16),
        int(p[1], 16),
        int(p[2], 16),
        (ctypes.c_ubyte * 8)(*bytes.fromhex(p[3] + p[4])),
    )


_CLSID_MMDeviceEnumerator = _make_guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = _make_guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_IAudioClient = _make_guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2")
_IID_IAudioCaptureClient = _make_guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317")

_CLSCTX_ALL = 23
_AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
_AUDCLNT_BUFFERFLAGS_SILENT = 0x00000002

BAND_FREQS = [60, 110, 170, 260, 400, 620, 950, 1400, 2100, 3100, 4500, 6200]
WINDOW_SIZE = 512
_HANN = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (WINDOW_SIZE - 1))) for i in range(WINDOW_SIZE)]


def _com_call(ptr: int, idx: int, restype, *argtypes):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents.value
    fn_addr = ctypes.cast(vtbl, ctypes.POINTER(ctypes.c_void_p))[idx]
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(fn_addr)


def _release(ptr: ctypes.c_void_p) -> None:
    if ptr and ptr.value:
        _com_call(ptr.value, 2, wintypes.ULONG)(ptr.value)
        ptr.value = None


class AudioSpectrumAnalyzer:
    """Background WASAPI loopback analyzer providing 12 normalized bands [0..1]."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bands: List[float] = [0.0] * len(BAND_FREQS)
        self._running = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._samples: Deque[float] = deque([0.0] * WINDOW_SIZE, maxlen=WINDOW_SIZE)
        self._peak_agc = 0.08
        self._band_peaks: List[float] = [0.01] * len(BAND_FREQS)
        self._last_sound_t = 0.0

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=0.5)
        with self._lock:
            self._bands = [0.0] * len(BAND_FREQS)

    def get_bands(self, sensitivity: float = 1.0) -> List[float]:
        if not self._running:
            self.start()
        with self._lock:
            if sensitivity == 1.0:
                return list(self._bands)
            return [min(1.0, b * sensitivity) for b in self._bands]

    def _run_loop(self) -> None:
        ole32 = ctypes.windll.ole32
        ole32.CoInitializeEx(None, 0)
        try:
            while not self._stop_event.is_set():
                self._capture_session(ole32)
                if not self._stop_event.is_set():
                    time.sleep(0.4)
        finally:
            ole32.CoUninitialize()

    def _capture_session(self, ole32) -> None:
        enum = ctypes.c_void_p()
        dev = ctypes.c_void_p()
        ac = ctypes.c_void_p()
        cap = ctypes.c_void_p()
        pwfx = ctypes.c_void_p()
        started = False
        try:
            if ole32.CoCreateInstance(
                ctypes.byref(_CLSID_MMDeviceEnumerator),
                None,
                _CLSCTX_ALL,
                ctypes.byref(_IID_IMMDeviceEnumerator),
                ctypes.byref(enum),
            ) != 0:
                return

            if _com_call(
                enum.value, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
            )(enum.value, 0, 0, ctypes.byref(dev)) != 0:
                return

            if _com_call(
                dev.value, 3, ctypes.c_long, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
            )(dev.value, ctypes.byref(_IID_IAudioClient), _CLSCTX_ALL, None, ctypes.byref(ac)) != 0:
                return

            if _com_call(ac.value, 8, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ac.value, ctypes.byref(pwfx)) != 0:
                return

            raw_wfx = bytes((ctypes.c_ubyte * 40).from_address(pwfx.value))
            w_tag, n_ch, sr, _avg, block_align, bits, _cb = struct.unpack_from("<HHIIHHH", raw_wfx, 0)
            is_float = (bits == 32) and (w_tag == 3 or (w_tag == 0xFFFE and raw_wfx[24:26] == b"\x03\x00"))
            is_pcm16 = (bits == 16)

            if _com_call(
                ac.value, 3, ctypes.c_long, ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p
            )(ac.value, 0, _AUDCLNT_STREAMFLAGS_LOOPBACK, 10000000, 0, pwfx.value, None) != 0:
                return

            if _com_call(
                ac.value, 14, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)
            )(ac.value, ctypes.byref(_IID_IAudioCaptureClient), ctypes.byref(cap)) != 0:
                return

            if _com_call(ac.value, 10, ctypes.c_long)(ac.value) != 0:
                return
            started = True

            # Precompute Goertzel coefficients for this sample rate
            coeffs = [2.0 * math.cos(2.0 * math.pi * f / sr) for f in BAND_FREQS]
            pkt_sz = wintypes.UINT(0)
            pdata = ctypes.c_void_p()
            n_frames = wintypes.UINT(0)
            flags = wintypes.DWORD(0)

            get_next = _com_call(cap.value, 5, ctypes.c_long, ctypes.POINTER(wintypes.UINT))
            get_buf = _com_call(
                cap.value, 3, ctypes.c_long,
                ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.DWORD),
                ctypes.c_void_p, ctypes.c_void_p,
            )
            rel_buf = _com_call(cap.value, 4, ctypes.c_long, wintypes.UINT)

            while not self._stop_event.is_set():
                got_audio = False
                while not self._stop_event.is_set():
                    hr = get_next(cap.value, ctypes.byref(pkt_sz))
                    if hr != 0:
                        return  # Device changed/invalidated -> reconnect
                    if pkt_sz.value == 0:
                        break
                    hr = get_buf(cap.value, ctypes.byref(pdata), ctypes.byref(n_frames), ctypes.byref(flags), None, None)
                    if hr != 0:
                        return
                    try:
                        frames = n_frames.value
                        if frames > 0:
                            if flags.value & _AUDCLNT_BUFFERFLAGS_SILENT:
                                pass
                            elif pdata.value and n_ch > 0:
                                total_bytes = frames * block_align
                                raw = ctypes.string_at(pdata.value, total_bytes)
                                peak = 0.0
                                if is_float:
                                    floats = memoryview(raw).cast("f")
                                    for i in range(0, frames * n_ch, n_ch):
                                        val = floats[i] if n_ch == 1 else 0.5 * (floats[i] + floats[i + 1])
                                        a = abs(val)
                                        if a > peak:
                                            peak = a
                                        self._samples.append(val)
                                elif is_pcm16:
                                    shorts = memoryview(raw).cast("h")
                                    for i in range(0, frames * n_ch, n_ch):
                                        val = (shorts[i] if n_ch == 1 else 0.5 * (shorts[i] + shorts[i + 1])) / 32768.0
                                        a = abs(val)
                                        if a > peak:
                                            peak = a
                                        self._samples.append(val)
                                if peak > 0.002:
                                    got_audio = True
                                    self._last_sound_t = time.monotonic()
                    finally:
                        rel_buf(cap.value, n_frames.value)

                now = time.monotonic()
                if not got_audio and (now - self._last_sound_t) > 0.10:
                    # Silence: decay all bars cleanly to 0.0
                    with self._lock:
                        self._bands = [0.0 if b < 0.03 else b * 0.50 for b in self._bands]
                else:
                    self._compute_bands(coeffs)

                time.sleep(0.018)
        finally:
            if started and ac.value:
                _com_call(ac.value, 11, ctypes.c_long)(ac.value)
            if pwfx.value:
                ole32.CoTaskMemFree(pwfx)
            _release(cap)
            _release(ac)
            _release(dev)
            _release(enum)

    def _compute_bands(self, coeffs: List[float]) -> None:
        buf = [s * h for s, h in zip(self._samples, _HANN)]
        mags: List[float] = []
        raw_max = 1e-6
        for b_idx, c in enumerate(coeffs):
            s1 = 0.0
            s2 = 0.0
            for x in buf:
                s0 = x + c * s1 - s2
                s2 = s1
                s1 = s0
            power = s1 * s1 + s2 * s2 - c * s1 * s2
            mag = math.sqrt(max(0.0, power)) / WINDOW_SIZE
            # Pink-noise compensation so mids/highs match bass visually
            mag *= (1.0 + (b_idx ** 1.45) * 0.42)
            mags.append(mag)
            if mag > raw_max:
                raw_max = mag

        if raw_max < 0.0012:
            with self._lock:
                self._bands = [0.0 if b < 0.03 else b * 0.50 for b in self._bands]
            return

        # Blend global AGC with per-band peak; keep punchy contrast even at high volume
        self._peak_agc = max(0.015, self._peak_agc * 0.985 + raw_max * 0.015, raw_max * 0.95)
        new_bands: List[float] = []
        with self._lock:
            for b_idx, (prev, mag) in enumerate(zip(self._bands, mags)):
                bp = max(0.002, self._band_peaks[b_idx] * 0.988 + mag * 0.012, mag * 0.95)
                self._band_peaks[b_idx] = bp
                ref = bp * 0.72 + self._peak_agc * 0.28
                norm = min(1.0, max(0.0, (mag / ref) ** 0.82))
                val = norm if norm > prev else prev * 0.62 + norm * 0.38
                new_bands.append(0.0 if val < 0.04 else val)
            self._bands = new_bands

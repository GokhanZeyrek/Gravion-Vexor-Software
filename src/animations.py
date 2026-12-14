"""Live software RGB animation engine for the Gravion Vexor 82.

Computes per-key (R, G, B) frames using physical key coordinates (x, y),
supports screen-sync (Ambilight), and key-heat tracking via ctypes Win32 APIs.
"""

from __future__ import annotations

import colorsys
import ctypes
from ctypes import wintypes
import math
import random
from typing import Dict, List, Tuple

from .audio_capture import AudioSpectrumAnalyzer
from .layout_82k import BOARD_HEIGHT, BOARD_WIDTH

RGB = Tuple[int, int, int]

SOFTWARE_ANIMATIONS = [
    ("dual_wave", "Çift Renk Akışı"),
    ("breathing_dual", "Çift Renkli Nefes"),
    ("ambilight", "Ekran (Ambilight)"),
    ("fire", "Şömine ve Köz"),
    ("matrix", "Matrix Yağmuru"),
    ("starlight", "Samanyolu Işıltısı"),
    ("meteor", "Meteor Yağmuru"),
    ("lightning", "Şimşek Fırtınası"),
    ("cyber_sweep", "Knight Rider Tarayıcı"),
    ("aurora", "Kuzey Işıkları"),
    ("vortex", "Neon Girdap"),
    ("equalizer", "Ritmik Ekolayzer"),
    ("radar", "Denizaltı Radarı"),
    ("key_heat", "Tuşa Bas: Isı Haritası"),
    ("warp_speed", "Hiperuzay (Warp)"),
    ("rgb_collider", "Parçacık Çarpıştırıcı"),
    ("dna_helix", "DNA Çift Sarmalı"),
    ("fireworks", "Havai Fişekler"),
    ("police_siren", "Polis Çakarı"),
    ("candle_storm", "Sıcak Mum Işığı"),
    ("spiral_galaxy", "Galaksi Sarmalı"),
    ("christmas", "Yılbaşı (Christmas)"),
    ("winter_snow", "Şenlik Işıkları (New Year)"),
]

# Tailored default (primary, secondary, speed, brightness) per animation
DEFAULT_ANIM_CONFIGS: Dict[str, dict] = {
    "dual_wave": {"primary": [0, 229, 255], "secondary": [255, 0, 128], "speed": 1.5, "brightness": 1.0},
    "breathing_dual": {"primary": [0, 119, 255], "secondary": [147, 51, 234], "speed": 1.2, "brightness": 1.0},
    "ambilight": {"primary": [255, 255, 255], "secondary": [0, 0, 0], "speed": 1.5, "brightness": 1.0},
    "fire": {"primary": [255, 65, 0], "secondary": [255, 195, 25], "speed": 1.5, "brightness": 1.0},
    "matrix": {"primary": [0, 230, 118], "secondary": [0, 45, 20], "speed": 1.5, "brightness": 1.0},
    "starlight": {"primary": [0, 229, 255], "secondary": [147, 51, 234], "speed": 1.4, "brightness": 1.0},
    "meteor": {"primary": [0, 229, 255], "secondary": [255, 255, 255], "speed": 1.6, "brightness": 1.0},
    "lightning": {"primary": [170, 225, 255], "secondary": [10, 18, 42], "speed": 1.5, "brightness": 1.0},
    "cyber_sweep": {"primary": [255, 30, 30], "secondary": [45, 0, 0], "speed": 1.6, "brightness": 1.0},
    "aurora": {"primary": [0, 255, 170], "secondary": [147, 51, 234], "speed": 1.3, "brightness": 1.0},
    "vortex": {"primary": [0, 229, 255], "secondary": [255, 0, 128], "speed": 1.5, "brightness": 1.0},
    "equalizer": {"primary": [0, 229, 255], "secondary": [255, 0, 128], "speed": 1.5, "brightness": 1.0},
    "radar": {"primary": [0, 230, 118], "secondary": [0, 40, 20], "speed": 1.4, "brightness": 1.0},
    "key_heat": {"primary": [255, 30, 30], "secondary": [0, 119, 255], "speed": 1.4, "brightness": 1.0},
    "warp_speed": {"primary": [0, 229, 255], "secondary": [255, 255, 255], "speed": 1.6, "brightness": 1.0},
    "rgb_collider": {"primary": [0, 229, 255], "secondary": [255, 0, 128], "speed": 1.5, "brightness": 1.0},
    "dna_helix": {"primary": [0, 229, 255], "secondary": [255, 107, 0], "speed": 1.5, "brightness": 1.0},
    "fireworks": {"primary": [255, 210, 0], "secondary": [255, 0, 128], "speed": 1.5, "brightness": 1.0},
    "police_siren": {"primary": [255, 20, 20], "secondary": [0, 110, 255], "speed": 1.5, "brightness": 1.0},
    "candle_storm": {"primary": [255, 118, 4], "secondary": [175, 42, 0], "speed": 1.2, "brightness": 1.0},
    "spiral_galaxy": {"primary": [0, 229, 255], "secondary": [147, 51, 234], "speed": 1.4, "brightness": 1.0},
    "christmas": {"primary": [255, 25, 25], "secondary": [0, 175, 70], "speed": 1.3, "brightness": 1.0},
    "winter_snow": {"primary": [255, 200, 55], "secondary": [165, 20, 45], "speed": 1.3, "brightness": 1.0},
}

# USB HID Usage ID -> Windows Virtual Key (VK) mapping
_HID_TO_VK: Dict[int, int] = {
    **{0x04 + i: 0x41 + i for i in range(26)},  # A-Z
    **{0x1E + i: 0x31 + i for i in range(9)},   # 1-9
    0x27: 0x30,  # 0
    0x28: 0x0D,  # Enter
    0x29: 0x1B,  # Esc
    0x2A: 0x08,  # Backspace
    0x2B: 0x09,  # Tab
    0x2C: 0x20,  # Space
    0x2D: 0xBD,  # -_
    0x2E: 0xBB,  # =+
    0x2F: 0xDB,  # [{
    0x30: 0xDD,  # ]}
    0x32: 0xDC,  # \|
    0x33: 0xBA,  # ;:
    0x34: 0xDE,  # '"
    0x35: 0xC0,  # `~
    0x36: 0xBC,  # ,<
    0x37: 0xBE,  # .>
    0x38: 0xBF,  # /?
    0x39: 0x14,  # CapsLock
    **{0x3A + i: 0x70 + i for i in range(12)},  # F1-F12
    0x49: 0x2D,  # Ins
    0x4B: 0x21,  # PgUp
    0x4C: 0x2E,  # Del
    0x4E: 0x22,  # PgDn
    0x4F: 0x27,  # Right
    0x50: 0x25,  # Left
    0x51: 0x28,  # Down
    0x52: 0x26,  # Up
    0x64: 0xE2,  # > <| (OEM_102)
    0xE0: 0xA2,  # LCtrl
    0xE1: 0xA0,  # LShift
    0xE2: 0xA4,  # LAlt
    0xE3: 0x5B,  # LWin
    0xE4: 0xA3,  # RCtrl
    0xE5: 0xA1,  # RShift
    0xE6: 0xA5,  # RAlt
}


def _clamp_rgb(r: float, g: float, b: float, brightness: float) -> RGB:
    s = max(0.0, min(1.0, brightness))
    return (
        max(0, min(255, int(r * s))),
        max(0, min(255, int(g * s))),
        max(0, min(255, int(b * s))),
    )


def _hsv_rgb(h: float, s: float, v: float) -> Tuple[float, float, float]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (r * 255.0, g * 255.0, b * 255.0)


def _lerp_rgb(c1: RGB, c2: RGB, t: float) -> Tuple[float, float, float]:
    t = max(0.0, min(1.0, t))
    return (
        c1[0] + (c2[0] - c1[0]) * t,
        c1[1] + (c2[1] - c1[1]) * t,
        c1[2] + (c2[2] - c1[2]) * t,
    )


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _ScreenSampler:
    """Lightweight Windows GDI screen-zone sampler for Ambilight mode."""

    def __init__(self, cols: int = 16, rows: int = 6) -> None:
        self.cols = cols
        self.rows = rows
        self._user32 = ctypes.windll.user32
        self._gdi32 = ctypes.windll.gdi32
        self._screen_w = self._user32.GetSystemMetrics(0) or 1920
        self._screen_h = self._user32.GetSystemMetrics(1) or 1080
        self._bmi = _BITMAPINFOHEADER()
        self._bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        self._bmi.biWidth = cols
        self._bmi.biHeight = -rows
        self._bmi.biPlanes = 1
        self._bmi.biBitCount = 32
        self._bmi.biCompression = 0

    def sample(self) -> List[RGB]:
        hdc_scr = self._user32.GetDC(0)
        if not hdc_scr:
            return [(0, 0, 0)] * (self.cols * self.rows)
        hdc_mem = self._gdi32.CreateCompatibleDC(hdc_scr)
        hbmp = self._gdi32.CreateCompatibleBitmap(hdc_scr, self.cols, self.rows)
        old = self._gdi32.SelectObject(hdc_mem, hbmp)
        try:
            self._gdi32.SetStretchBltMode(hdc_mem, 4)
            self._gdi32.StretchBlt(
                hdc_mem, 0, 0, self.cols, self.rows,
                hdc_scr, 0, 0, self._screen_w, self._screen_h,
                0x00CC0020,  # SRCCOPY
            )
            buf = (ctypes.c_ubyte * (self.cols * self.rows * 4))()
            self._gdi32.GetDIBits(hdc_mem, hbmp, 0, self.rows, buf, ctypes.byref(self._bmi), 0)
            out: List[RGB] = []
            for i in range(0, len(buf), 4):
                b, g, r = buf[i], buf[i + 1], buf[i + 2]
                out.append((r, g, b))
            return out
        finally:
            self._gdi32.SelectObject(hdc_mem, old)
            self._gdi32.DeleteObject(hbmp)
            self._gdi32.DeleteDC(hdc_mem)
            self._user32.ReleaseDC(0, hdc_scr)


class _KeyTracker:
    """Polls live Windows key presses for heatmap mode."""

    def __init__(self, keys: List[dict]) -> None:
        self._user32 = ctypes.windll.user32
        self._vk_map: List[Tuple[int, int]] = [
            (k["index"], _HID_TO_VK[k["code"]])
            for k in keys
            if k.get("code") in _HID_TO_VK
        ]
        self._prev_down: set[int] = set()

    def poll_new_presses(self) -> List[int]:
        newly_pressed: List[int] = []
        cur_down: set[int] = set()
        for idx, vk in self._vk_map:
            if self._user32.GetAsyncKeyState(vk) & 0x8000:
                cur_down.add(idx)
                if idx not in self._prev_down:
                    newly_pressed.append(idx)
        self._prev_down = cur_down
        return newly_pressed


class AnimationEngine:
    """Computes live per-key RGB frames for 23 curated software animations."""

    def __init__(self, keys: List[dict]) -> None:
        self.keys = keys
        self._tracker = _KeyTracker(keys)
        self._audio: AudioSpectrumAnalyzer | None = None
        self._stars: Dict[int, Tuple[float, float, RGB]] = {}
        self._drops: Dict[int, float] = {}
        self._meteors: List[Tuple[float, float, float, RGB]] = []
        self._fireworks: List[Tuple[float, float, float, float]] = []
        self._key_heat: Dict[int, float] = {}
        self._last_heat_t = 0.0
        self._lightning_t = 0.0
        self._lightning_x = 0.5
        self._sampler: _ScreenSampler | None = None

        for k in keys:
            col_bucket = int((k["x"] / BOARD_WIDTH) * 18)
            if col_bucket not in self._drops:
                self._drops[col_bucket] = random.uniform(-1.5, 0.0)

    def stop_audio(self) -> None:
        if self._audio is not None:
            self._audio.stop()

    def render(
        self,
        anim_id: str,
        t: float,
        primary: RGB,
        secondary: RGB,
        speed: float,
        brightness: float,
    ) -> Dict[int, RGB]:
        spd = 0.35 + speed * 0.45
        frame: Dict[int, RGB] = {}

        if anim_id == "equalizer":
            if self._audio is None:
                self._audio = AudioSpectrumAnalyzer()
            eq_bands = self._audio.get_bands(sensitivity=0.45 + speed * 0.40)
        else:
            eq_bands = None
            if self._audio is not None and self._audio._running:
                self._audio.stop()

        if anim_id == "ambilight":
            if self._sampler is None:
                self._sampler = _ScreenSampler(16, 6)
            grid = self._sampler.sample()
            for k in self.keys:
                nx = min(15, max(0, int((k["x"] + k["w"] * 0.5) / BOARD_WIDTH * 16)))
                ny = min(5, max(0, int((k["y"] + k["h"] * 0.5) / BOARD_HEIGHT * 6)))
                r, g, b = grid[ny * 16 + nx]
                frame[k["index"]] = _clamp_rgb(r, g, b, brightness)
            return frame

        if anim_id == "key_heat":
            for p_idx in self._tracker.poll_new_presses():
                self._key_heat[p_idx] = min(1.0, self._key_heat.get(p_idx, 0.0) + 0.38)
            dt_h = max(0.0, t - self._last_heat_t)
            self._last_heat_t = t
            for k_i in list(self._key_heat):
                self._key_heat[k_i] = max(0.0, self._key_heat[k_i] - dt_h * 0.14 * spd)

        if anim_id == "lightning" and t - self._lightning_t > random.uniform(0.8, 2.6) / max(0.5, spd):
            if random.random() < 0.25:
                self._lightning_t = t
                self._lightning_x = random.uniform(0.1, 0.9)

        if anim_id == "meteor" and len(self._meteors) < 5 and random.random() < 0.08 * spd:
            self._meteors.append((t, random.uniform(-0.2, 0.9), random.uniform(0.8, 1.4), random.choice([primary, secondary, (255, 255, 255)])))
        self._meteors = [m for m in self._meteors if t - m[0] < 1.8 / max(0.4, spd)]

        if anim_id == "fireworks" and len(self._fireworks) < 4 and random.random() < 0.05 * spd:
            self._fireworks.append((t, random.uniform(0.15, 0.85), random.uniform(0.2, 0.55), random.random()))
        self._fireworks = [fw for fw in self._fireworks if t - fw[0] < 2.2 / max(0.4, spd)]

        for k in self.keys:
            nx = (k["x"] + k["w"] * 0.5) / BOARD_WIDTH
            ny = (k["y"] + k["h"] * 0.5) / BOARD_HEIGHT
            idx = k["index"]

            if anim_id == "dual_wave":
                wave = 0.5 + 0.5 * math.sin((nx * 2.2 + ny * 0.6 - t * spd * 0.9) * math.pi)
                r, g, b = _lerp_rgb(primary, secondary, wave)

            elif anim_id == "breathing_dual":
                phase = (t * spd * 0.45) % 2.0
                cycle = int(phase)
                val = (0.5 - 0.5 * math.cos((phase % 1.0) * 2.0 * math.pi)) ** 1.6
                base = primary if cycle == 0 else secondary
                r, g, b = base[0] * val, base[1] * val, base[2] * val

            elif anim_id == "fire":
                flicker = (
                    math.sin(nx * 11.0 + t * spd * 3.1) * 0.35
                    + math.sin(nx * 23.0 - t * spd * 4.7 + ny * 5.0) * 0.35
                    + math.cos(ny * 9.0 + t * spd * 2.5) * 0.30
                )
                heat = max(0.0, min(1.0, (1.0 - ny * 0.65) * 0.75 + flicker * 0.35))
                if heat < 0.55:
                    u = heat / 0.55
                    r, g, b = primary[0] * u, primary[1] * u, primary[2] * u
                else:
                    u = (heat - 0.55) / 0.45
                    r, g, b = _lerp_rgb(primary, secondary, u)

            elif anim_id == "matrix":
                col = int(nx * 18)
                head = (t * spd * 0.65 + self._drops.get(col, 0.0)) % 1.6
                dist = head - ny
                if 0.0 <= dist < 0.14:
                    r, g, b = _lerp_rgb(primary, (255, 255, 255), 0.7)
                elif 0.14 <= dist < 0.75:
                    fade = max(0.0, 1.0 - (dist - 0.14) / 0.61) ** 1.7
                    r, g, b = primary[0] * fade, primary[1] * fade, primary[2] * fade
                else:
                    r, g, b = secondary[0] * 0.25, secondary[1] * 0.25, secondary[2] * 0.25

            elif anim_id == "starlight":
                star = self._stars.get(idx)
                if star is None or t > star[1]:
                    if random.random() < 0.025 * spd:
                        dur = random.uniform(0.6, 1.6) / max(0.4, spd * 0.5)
                        col_pick = random.choice([primary, secondary, (255, 255, 255)])
                        self._stars[idx] = (t, t + dur, col_pick)
                        r, g, b = col_pick
                    else:
                        r, g, b = primary[0] * 0.06, primary[1] * 0.06, primary[2] * 0.06
                else:
                    start_t, end_t, col_pick = star
                    u = (t - start_t) / max(0.01, end_t - start_t)
                    amp = math.sin(u * math.pi) ** 1.4
                    r, g, b = col_pick[0] * amp, col_pick[1] * amp, col_pick[2] * amp

            elif anim_id == "meteor":
                r, g, b = 4.0, 6.0, 14.0
                for mt0, mx0, mspd, mcol in self._meteors:
                    dt = (t - mt0) * spd * mspd * 0.65
                    proj = (nx - mx0) * 0.55 + ny
                    dist_line = abs((nx - mx0) - ny * 0.55)
                    if dist_line < 0.09 and 0.0 <= (dt * 1.15 - proj) < 0.45:
                        fade = (1.0 - (dt * 1.15 - proj) / 0.45) ** 1.6
                        r = max(r, mcol[0] * fade)
                        g = max(g, mcol[1] * fade)
                        b = max(b, mcol[2] * fade)

            elif anim_id == "lightning":
                dt = t - self._lightning_t
                flash = math.exp(-dt * 9.0) if 0.0 <= dt < 0.5 else 0.0
                dist = abs(nx - self._lightning_x)
                bolt = flash * max(0.0, 1.0 - dist * 1.8)
                r, g, b = _lerp_rgb(secondary, primary, bolt)

            elif anim_id == "cyber_sweep":
                pos = 0.5 + 0.5 * math.sin(t * spd * 1.6)
                glow = max(0.0, 1.0 - abs(nx - pos) / 0.22) ** 2.0
                r, g, b = _lerp_rgb(secondary, primary, glow)

            elif anim_id == "aurora":
                w1 = 0.5 + 0.5 * math.sin(nx * 4.2 + t * spd * 0.7 + math.cos(ny * 3.0))
                w2 = 0.5 + 0.5 * math.cos(nx * 3.1 - t * spd * 0.5 + ny * 2.5)
                mid = (int((primary[0] + secondary[0]) * 0.5), int((primary[1] + secondary[1]) * 0.5), 255)
                r1, g1, b1 = _lerp_rgb(primary, mid, w1)
                r, g, b = _lerp_rgb((int(r1), int(g1), int(b1)), secondary, w2 * 0.75)

            elif anim_id == "vortex":
                dx, dy = nx - 0.5, (ny - 0.5) * 0.6
                ang = (math.atan2(dy, dx) / (2.0 * math.pi) + t * spd * 0.35 + math.hypot(dx, dy) * 0.4) % 1.0
                r, g, b = _lerp_rgb(primary, secondary, 0.5 + 0.5 * math.sin(ang * 4.0 * math.pi))

            elif anim_id == "equalizer":
                band = min(11, max(0, int(nx * 12)))
                level = eq_bands[band] if eq_bands is not None else 0.0
                bar_y = 1.0 - ny
                if level > 0.04 and bar_y <= (0.06 + 0.94 * level):
                    r, g, b = _lerp_rgb(primary, secondary, bar_y)
                else:
                    r, g, b = 0.0, 0.0, 0.0

            elif anim_id == "radar":
                dx, dy = nx - 0.5, (ny - 0.5) * 0.55
                ang = (math.atan2(dy, dx) / (2.0 * math.pi)) % 1.0
                trail = ((t * spd * 0.45) % 1.0 - ang) % 1.0
                if trail < 0.06:
                    r, g, b = _lerp_rgb(primary, (255, 255, 255), 0.65)
                elif trail < 0.55:
                    fade = (1.0 - (trail - 0.06) / 0.49) ** 2.2
                    r, g, b = _lerp_rgb(secondary, primary, fade)
                    r, g, b = r * (0.25 + 0.75 * fade), g * (0.25 + 0.75 * fade), b * (0.25 + 0.75 * fade)
                else:
                    r, g, b = secondary[0] * 0.25, secondary[1] * 0.25, secondary[2] * 0.25

            elif anim_id == "key_heat":
                h = self._key_heat.get(idx, 0.0)
                if h < 0.45:
                    r, g, b = _lerp_rgb(secondary, (0, 225, 255), h / 0.45)
                else:
                    r, g, b = _lerp_rgb((0, 225, 255), primary, (h - 0.45) / 0.55)

            elif anim_id == "warp_speed":
                dx, dy = nx - 0.5, (ny - 0.5) * 0.5
                rad = math.hypot(dx, dy) + 0.001
                ang_bucket = int(((math.atan2(dy, dx) / (2.0 * math.pi)) % 1.0) * 18)
                streak = (rad * 2.4 - t * spd * 1.4 + (ang_bucket * 0.37)) % 1.0
                amp = (1.0 - streak) ** 3.2 if streak < 0.45 else 0.0
                c = _lerp_rgb(primary, (255, 255, 255), amp)
                r, g, b = c[0] * amp, c[1] * amp, c[2] * amp

            elif anim_id == "rgb_collider":
                cyc = (t * spd * 0.75) % 1.0
                if cyc < 0.5:
                    u = cyc * 2.0
                    d_l = abs(nx - u * 0.5)
                    d_r = abs(nx - (1.0 - u * 0.5))
                    gl = max(0.0, 1.0 - d_l / 0.14) ** 2.0
                    gr = max(0.0, 1.0 - d_r / 0.14) ** 2.0
                    r = min(255.0, primary[0] * gl + secondary[0] * gr)
                    g = min(255.0, primary[1] * gl + secondary[1] * gr)
                    b = min(255.0, primary[2] * gl + secondary[2] * gr)
                else:
                    u = (cyc - 0.5) * 2.0
                    ring = math.exp(-((abs(nx - 0.5) - u * 0.55) / 0.10) ** 2) * (1.0 - u * 0.8)
                    r, g, b = 255.0 * ring, 255.0 * ring, 255.0 * ring

            elif anim_id == "dna_helix":
                y1 = 0.5 + 0.36 * math.sin(nx * 6.5 - t * spd * 1.8)
                y2 = 0.5 - 0.36 * math.sin(nx * 6.5 - t * spd * 1.8)
                g1 = max(0.0, 1.0 - abs(ny - y1) / 0.26) ** 2.0
                g2 = max(0.0, 1.0 - abs(ny - y2) / 0.26) ** 2.0
                r = min(255.0, primary[0] * g1 + secondary[0] * g2)
                g = min(255.0, primary[1] * g1 + secondary[1] * g2)
                b = min(255.0, primary[2] * g1 + secondary[2] * g2)

            elif anim_id == "fireworks":
                r, g, b = 3.0, 4.0, 10.0
                for ft0, fx, fy, fhue in self._fireworks:
                    dt = (t - ft0) * spd * 0.85
                    if dt < 0.45:
                        ry_cur = 1.0 - (dt / 0.45) * (1.0 - fy)
                        if math.hypot(nx - fx, (ny - ry_cur) * 0.45) < 0.10:
                            r, g, b = 255.0, 220.0, 140.0
                    else:
                        u = (dt - 0.45) / 1.4
                        dist = math.hypot(nx - fx, (ny - fy) * 0.45)
                        spark = math.exp(-((dist - u * 0.45) / 0.07) ** 2) * max(0.0, 1.0 - u)
                        fr, fg, fb = _hsv_rgb(fhue, 0.95, 1.0)
                        r = min(255.0, r + fr * spark)
                        g = min(255.0, g + fg * spark)
                        b = min(255.0, b + fb * spark)

            elif anim_id == "police_siren":
                step = int((t * spd * 7.0) % 8)
                left_on = step in (0, 2)
                right_on = step in (4, 6)
                if nx < 0.48:
                    r, g, b = primary if left_on else (primary[0] * 0.07, primary[1] * 0.07, primary[2] * 0.07)
                elif nx > 0.52:
                    r, g, b = secondary if right_on else (secondary[0] * 0.07, secondary[1] * 0.07, secondary[2] * 0.07)
                else:
                    r, g, b = (255.0, 255.0, 255.0) if (left_on or right_on) else (12.0, 12.0, 18.0)

            elif anim_id == "candle_storm":
                # Philips Hue Candlelight style: customizable warm colors (pure orange default)
                w_slow = math.sin(t * spd * 0.75 + nx * 3.1 + ny * 2.3)
                w_mid = math.sin(t * spd * 1.45 - nx * 4.2 + ny * 3.7)
                w_soft = math.cos(t * spd * 2.35 + nx * 2.0 - ny * 4.5 + (idx % 5) * 0.4)
                level = max(0.0, min(1.0, 0.52 + 0.24 * w_slow + 0.16 * w_mid + 0.08 * w_soft))
                level = level ** 1.25
                base = 0.14 + 0.86 * level
                r, g, b = _lerp_rgb(secondary, primary, level)
                r, g, b = r * base, g * base, b * base

            elif anim_id == "spiral_galaxy":
                dx, dy = nx - 0.5, (ny - 0.5) * 0.55
                dist = math.hypot(dx, dy)
                ang = math.atan2(dy, dx) + dist * 6.0 - t * spd * 1.1
                arm = (0.5 + 0.5 * math.sin(ang * 2.0)) ** 1.8
                r1, g1, b1 = _lerp_rgb((12, 6, 42), secondary, arm)
                r, g, b = _lerp_rgb((int(r1), int(g1), int(b1)), primary, max(0.0, arm - 0.45) * 1.8)

            elif anim_id == "christmas":
                # Cozy pine base with twinkling red/gold/green fairy lights & soft drifting snow
                base_g = (secondary[0] * 0.16, secondary[1] * 0.22, secondary[2] * 0.16)
                slot = (idx * 7 + int(nx * 14)) % 6
                twinkle = (0.5 + 0.5 * math.sin(t * spd * 2.2 + idx * 1.7)) ** 1.8
                if slot in (0, 3):
                    bulb = primary
                elif slot in (1, 4):
                    bulb = (255, 185, 28)  # Warm Christmas gold
                else:
                    bulb = secondary
                r, g, b = _lerp_rgb((int(base_g[0]), int(base_g[1]), int(base_g[2])), bulb, twinkle)
                # Gentle drifting snowflakes
                snow = ((ny - t * spd * 0.28 + nx * 0.65 + (idx % 5) * 0.19) % 1.0)
                if snow < 0.085 and (idx % 3 == 0):
                    s_amp = 1.0 - snow / 0.085
                    r, g, b = _lerp_rgb((int(r), int(g), int(b)), (235, 248, 255), s_amp * 0.85)

            elif anim_id == "winter_snow":
                # Şenlik Işıkları (New Year): warm cozy festive fairy lights in gold, ruby, amber & warm cream
                base_bg = (secondary[0] * 0.22, secondary[1] * 0.16, secondary[2] * 0.18)
                slot = (idx * 5 + int(nx * 11)) % 5
                twinkle = (0.5 + 0.5 * math.sin(t * spd * 1.9 + idx * 1.9 + ny * 2.5)) ** 1.7
                if slot in (0, 2):
                    bulb = primary  # Warm Gold default
                elif slot == 1:
                    bulb = secondary  # Ruby Red default
                elif slot == 3:
                    bulb = (255, 115, 15)  # Warm Amber
                else:
                    bulb = (255, 230, 165)  # Warm Candle Cream
                r, g, b = _lerp_rgb((int(base_bg[0]), int(base_bg[1]), int(base_bg[2])), bulb, twinkle)
                # Gentle warm golden sparkle pulse passing across the lights
                spark = (0.5 + 0.5 * math.cos(t * spd * 1.2 - nx * 4.0 + ny * 3.0)) ** 3.2
                r, g, b = _lerp_rgb((int(r), int(g), int(b)), (255, 225, 120), spark * 0.35)

            else:
                r, g, b = primary

            frame[idx] = _clamp_rgb(r, g, b, brightness)

        return frame

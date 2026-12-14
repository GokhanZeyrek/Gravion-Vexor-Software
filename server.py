"""Local HTTP backend and native app-window launcher for Vexor 82 RGB Studio."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional
import urllib.request
import webbrowser
import winreg

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.animations import AnimationEngine, DEFAULT_ANIM_CONFIGS, SOFTWARE_ANIMATIONS
from src.hid_driver import HARDWARE_MODES, Vexor82HID
from src.layout_82k import KEYS
from src.tray import SystemTray
from src.window_watcher import apply_window_icon, focus_app_window, get_foreground_app, get_idle_seconds, list_open_apps

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "Vexor82RGBStudio"

UI_FILE = BASE_DIR / "ui" / "index.html"
UI_ASSETS_DIR = BASE_DIR / "ui" / "assets"
CONFIG_DIR = BASE_DIR / "config"
PRESETS_FILE = CONFIG_DIR / "user_presets.json"
SETTINGS_FILE = CONFIG_DIR / "studio_settings.json"
ACTIVE_PORT_FILE = Path(os.environ.get("LOCALAPPDATA", str(BASE_DIR))) / "Vexor82Studio" / "active_port.txt"


def _load_presets() -> Dict[str, dict]:
    configs = {
        k: {
            "primary": list(v["primary"]),
            "secondary": list(v["secondary"]),
            "speed": float(v["speed"]),
            "brightness": float(v["brightness"]),
        }
        for k, v in DEFAULT_ANIM_CONFIGS.items()
    }
    if PRESETS_FILE.exists():
        try:
            saved = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
            for aid, cfg in saved.items():
                if aid in configs and isinstance(cfg, dict):
                    configs[aid].update(cfg)
        except Exception:
            pass
    return configs


def _save_presets(configs: Dict[str, dict]) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        PRESETS_FILE.write_text(json.dumps(configs, indent=2), encoding="utf-8")
    except Exception:
        pass


def _load_settings() -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "auto_start_usb": True,
        "selected_anim": "dual_wave",
        "app_rules_enabled": False,
        "app_rules": [],
        "fallback_anim": "",
        "idle_auto_off": True,
        "idle_minutes": 5,
    }
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                defaults.update(saved)
        except Exception:
            pass
    return defaults


def _startup_command() -> str:
    py_exe = Path(sys.executable)
    pyw = py_exe.with_name("pythonw.exe")
    runner = pyw if pyw.exists() else py_exe
    script = BASE_DIR / "server.py"
    return f'"{runner}" "{script}" --no-browser'


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
            return bool(val)
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, _startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_REG_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def _save_settings(data: Dict[str, Any]) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


class StudioState:
    """Shared controller state for the HTTP server and animation loop."""

    def __init__(self) -> None:
        self.hid = Vexor82HID()
        self.hid.connect()
        self.keys = [dict(k) for k in KEYS]
        self.engine = AnimationEngine(self.keys)
        self.lock = threading.RLock()

        settings = _load_settings()
        self.auto_start_usb = bool(settings.get("auto_start_usb", True))
        self.app_rules_enabled = bool(settings.get("app_rules_enabled", False))
        raw_rules = settings.get("app_rules", [])
        self.app_rules: list[dict[str, str]] = [
            {"exe": str(r["exe"]).strip().lower(), "anim_id": str(r["anim_id"])}
            for r in raw_rules
            if isinstance(r, dict) and r.get("exe") and r.get("anim_id") in DEFAULT_ANIM_CONFIGS
        ]
        fb = str(settings.get("fallback_anim", ""))
        self.fallback_anim = fb if fb in DEFAULT_ANIM_CONFIGS else ""
        self._last_fg_exe: str = ""
        self._was_on_rule: bool = False
        self.idle_auto_off = bool(settings.get("idle_auto_off", True))
        try:
            self.idle_minutes = max(0, min(60, int(settings.get("idle_minutes", 5))))
        except (TypeError, ValueError):
            self.idle_minutes = 5
        self._session_locked = False
        self.idle_sleeping = False

        self.anim_configs = _load_presets()
        saved_anim = str(settings.get("selected_anim", "dual_wave"))
        self.anim_id = saved_anim if saved_anim in self.anim_configs else "dual_wave"
        cur = self.anim_configs[self.anim_id]
        self.primary = tuple(cur["primary"])  # type: ignore[assignment]
        self.secondary = tuple(cur["secondary"])  # type: ignore[assignment]
        self.speed = float(cur["speed"])
        self.brightness = float(cur["brightness"])

        self.live_running = False
        self._stop_anim = threading.Event()
        self._anim_thread: Optional[threading.Thread] = None
        self.latest_frame: Dict[int, tuple[int, int, int]] = {k["index"]: self.primary for k in self.keys}
        self.shutdown_event = threading.Event()
        self.on_open_ui: Optional[Callable[[], None]] = None

        if self.auto_start_usb and self.hid.responds_to_protocol:
            self.start_live()

        self._usb_thread = threading.Thread(target=self._usb_monitor_loop, daemon=True)
        self._usb_thread.start()
        self._app_thread = threading.Thread(target=self._app_monitor_loop, daemon=True)
        self._app_thread.start()

    def status_dict(self) -> Dict[str, Any]:
        return {
            "connected": self.hid.is_connected,
            "responds": self.hid.responds_to_protocol,
            "status_text": self.hid.status_text,
        }

    def start_live(self) -> None:
        with self.lock:
            if self.live_running:
                return
            self.live_running = True
            self._stop_anim.clear()
            if self.hid.responds_to_protocol:
                self.hid.set_live_mode(True)
            self._anim_thread = threading.Thread(target=self._anim_loop, daemon=True)
            self._anim_thread.start()

    def stop_live(self) -> None:
        with self.lock:
            if not self.live_running:
                return
            self.live_running = False
            self._stop_anim.set()
        if self._anim_thread:
            self._anim_thread.join(timeout=0.4)
        self.engine.stop_audio()
        if self.hid.responds_to_protocol:
            self.hid.set_live_mode(False)

    def _anim_loop(self) -> None:
        t0 = time.perf_counter()
        blank_frame = {k["index"]: (0, 0, 0) for k in self.keys}
        while not self._stop_anim.is_set():
            if self.idle_sleeping:
                self.latest_frame = blank_frame
                if self.hid.responds_to_protocol:
                    self.hid.stream_live_frame(blank_frame)
                self._stop_anim.wait(0.35)
                continue
            t = time.perf_counter() - t0
            with self.lock:
                anim_id = self.anim_id
                primary = self.primary
                secondary = self.secondary
                speed = self.speed
                brightness = self.brightness
            frame = self.engine.render(anim_id, t, primary, secondary, speed, brightness)
            self.latest_frame = frame
            if self.hid.responds_to_protocol:
                self.hid.stream_live_frame(frame)
            time.sleep(0.035)

    def _usb_monitor_loop(self) -> None:
        """Auto-detect USB-C plug/unplug events and auto-start animation when enabled."""
        while not self.shutdown_event.wait(1.5):
            try:
                wired_present = self.hid.has_wired_usb_present()
                if not self.hid.responds_to_protocol and wired_present:
                    self.hid.connect()
                    if self.hid.responds_to_protocol:
                        if self.live_running:
                            self.hid.set_live_mode(True)
                        elif self.auto_start_usb:
                            self.start_live()
                elif self.hid.responds_to_protocol and not wired_present:
                    self.hid.disconnect()
                    self.hid.connect()
            except Exception:
                pass

    def update_idle_state(self) -> None:
        if not self.idle_auto_off:
            self.idle_sleeping = False
        elif self._session_locked:
            self.idle_sleeping = True
        elif self.idle_minutes > 0:
            self.idle_sleeping = get_idle_seconds() >= (self.idle_minutes * 60)
        else:
            self.idle_sleeping = False

    def set_session_locked(self, locked: bool) -> None:
        self._session_locked = locked
        self.update_idle_state()

    def _app_monitor_loop(self) -> None:
        """Optionally switch active theme on app focus and manage lock/idle LED sleep."""
        while not self.shutdown_event.wait(1.0):
            try:
                self.update_idle_state()
                if not self.app_rules_enabled:
                    self._last_fg_exe = ""
                    self._was_on_rule = False
                    continue
                exe, title = get_foreground_app()
                if not exe or "Vexor 82 Studio" in title:
                    continue
                if exe == self._last_fg_exe:
                    continue
                self._last_fg_exe = exe

                matched = next((r for r in self.app_rules if r["exe"] == exe), None)
                if matched:
                    self._was_on_rule = True
                    self.select_animation(matched["anim_id"])
                elif self._was_on_rule:
                    self._was_on_rule = False
                    if self.fallback_anim:
                        self.select_animation(self.fallback_anim)
            except Exception:
                pass

    def save_settings(self) -> None:
        with self.lock:
            _save_settings({
                "auto_start_usb": self.auto_start_usb,
                "selected_anim": self.anim_id,
                "app_rules_enabled": self.app_rules_enabled,
                "app_rules": self.app_rules,
                "fallback_anim": self.fallback_anim,
                "idle_auto_off": self.idle_auto_off,
                "idle_minutes": self.idle_minutes,
            })

    def select_animation(self, aid: str) -> dict:
        with self.lock:
            self.anim_id = aid
            cfg = self.anim_configs.setdefault(aid, {
                "primary": list(self.primary),
                "secondary": list(self.secondary),
                "speed": self.speed,
                "brightness": self.brightness,
            })
            self.primary = tuple(cfg["primary"])  # type: ignore[assignment]
            self.secondary = tuple(cfg["secondary"])  # type: ignore[assignment]
            self.speed = float(cfg["speed"])
            self.brightness = float(cfg["brightness"])
            self.save_settings()
            return cfg

    def cleanup(self) -> None:
        self.shutdown_event.set()
        self.stop_live()
        self.hid.disconnect()


def make_handler(state: StudioState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, obj: Any, code: int = 200) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self) -> None:
            if self.path == "/" or self.path.startswith("/index.html"):
                html_bytes = UI_FILE.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
            elif self.path.split("?")[0] in (
                "/assets/keyboard_3d.png",
                "/assets/keyboard_legends_mask.png",
                "/assets/keyboard_underglow_mask.png",
                "/assets/app_icon.png",
                "/assets/app.ico",
                "/favicon.ico",
                "/keyboard_3d.png",
                "/keyboard_legends_mask.png",
                "/keyboard_underglow_mask.png",
            ):
                req_path = self.path.split("?")[0]
                fname = "app.ico" if req_path == "/favicon.ico" else Path(req_path).name
                img_file = UI_ASSETS_DIR / fname
                if not img_file.exists():
                    self.send_error(404)
                    return
                img_bytes = img_file.read_bytes()
                ctype = "image/x-icon" if fname.endswith(".ico") else "image/png"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(img_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(img_bytes)
            elif self.path == "/api/state":
                self._send_json({
                    "keys": state.keys,
                    "animations": SOFTWARE_ANIMATIONS,
                    "hw_modes": HARDWARE_MODES,
                    "anim_configs": state.anim_configs,
                    "selected_anim": state.anim_id,
                    "auto_start_usb": state.auto_start_usb,
                    "startup_enabled": is_startup_enabled(),
                    "idle_auto_off": state.idle_auto_off,
                    "idle_minutes": state.idle_minutes,
                    "idle_sleeping": state.idle_sleeping,
                    "app_rules_enabled": state.app_rules_enabled,
                    "app_rules": state.app_rules,
                    "fallback_anim": state.fallback_anim,
                    "status": state.status_dict(),
                    "live_running": state.live_running,
                })
            elif self.path == "/api/status":
                self._send_json({
                    "status": state.status_dict(),
                    "live_running": state.live_running,
                    "auto_start_usb": state.auto_start_usb,
                    "startup_enabled": is_startup_enabled(),
                    "idle_auto_off": state.idle_auto_off,
                    "idle_minutes": state.idle_minutes,
                    "idle_sleeping": state.idle_sleeping,
                    "app_rules_enabled": state.app_rules_enabled,
                    "selected_anim": state.anim_id,
                    "fg_exe": state._last_fg_exe,
                })
            elif self.path == "/api/windows":
                fg_exe, _ = get_foreground_app()
                self._send_json({"windows": list_open_apps(), "fg_exe": fg_exe})
            elif self.path == "/api/keytest":
                u32 = ctypes.windll.user32
                self._send_json({
                    "win_down": bool((u32.GetAsyncKeyState(0x5B) & 0x8000) or (u32.GetAsyncKeyState(0x5C) & 0x8000)),
                    "prtsc_down": bool(u32.GetAsyncKeyState(0x2C) & 0x8000),
                })
            elif self.path == "/api/live/frame":
                self._send_json({
                    "frame": {str(k): list(v) for k, v in state.latest_frame.items()},
                    "status": state.status_dict(),
                    "live_running": state.live_running,
                    "selected_anim": state.anim_id,
                })
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            body = self._read_json()
            if self.path == "/api/reconnect":
                state.hid.connect()
                self._send_json({"status": state.status_dict()})
            elif self.path == "/api/open_ui":
                if state.on_open_ui:
                    state.on_open_ui()
                self._send_json({"ok": True})
            elif self.path == "/api/settings":
                with state.lock:
                    if "auto_start_usb" in body:
                        state.auto_start_usb = bool(body["auto_start_usb"])
                    if "startup_enabled" in body:
                        set_startup_enabled(bool(body["startup_enabled"]))
                    if "idle_auto_off" in body:
                        state.idle_auto_off = bool(body["idle_auto_off"])
                    if "idle_minutes" in body:
                        try:
                            state.idle_minutes = max(0, min(60, int(body["idle_minutes"])))
                        except (TypeError, ValueError):
                            pass
                    state.update_idle_state()
                    state.save_settings()
                self._send_json({
                    "ok": True,
                    "auto_start_usb": state.auto_start_usb,
                    "startup_enabled": is_startup_enabled(),
                    "idle_auto_off": state.idle_auto_off,
                    "idle_minutes": state.idle_minutes,
                })
            elif self.path == "/api/profiles":
                with state.lock:
                    if "app_rules_enabled" in body:
                        state.app_rules_enabled = bool(body["app_rules_enabled"])
                        state._last_fg_exe = ""
                        state._was_on_rule = False
                    if "fallback_anim" in body:
                        fb = str(body["fallback_anim"])
                        state.fallback_anim = fb if fb in DEFAULT_ANIM_CONFIGS else ""
                    if "app_rules" in body and isinstance(body["app_rules"], list):
                        cleaned = []
                        seen_exe = set()
                        for r in body["app_rules"]:
                            if not isinstance(r, dict):
                                continue
                            exe = str(r.get("exe", "")).strip().lower()
                            aid = str(r.get("anim_id", ""))
                            if exe and aid in DEFAULT_ANIM_CONFIGS and exe not in seen_exe:
                                seen_exe.add(exe)
                                cleaned.append({"exe": exe, "anim_id": aid})
                        state.app_rules = cleaned
                    state.save_settings()
                self._send_json({
                    "ok": True,
                    "app_rules_enabled": state.app_rules_enabled,
                    "app_rules": state.app_rules,
                    "fallback_anim": state.fallback_anim,
                })
            elif self.path == "/api/live/config":
                with state.lock:
                    aid = str(body.get("anim_id", state.anim_id))
                    state.anim_id = aid
                    cfg = state.anim_configs.setdefault(aid, {
                        "primary": list(state.primary),
                        "secondary": list(state.secondary),
                        "speed": state.speed,
                        "brightness": state.brightness,
                    })
                    if "primary" in body:
                        cfg["primary"] = [int(c) for c in body["primary"][:3]]
                    if "secondary" in body:
                        cfg["secondary"] = [int(c) for c in body["secondary"][:3]]
                    if "speed" in body:
                        cfg["speed"] = float(body["speed"])
                    if "brightness" in body:
                        cfg["brightness"] = float(body["brightness"])
                    state.primary = tuple(cfg["primary"])  # type: ignore[assignment]
                    state.secondary = tuple(cfg["secondary"])  # type: ignore[assignment]
                    state.speed = float(cfg["speed"])
                    state.brightness = float(cfg["brightness"])
                    _save_presets(state.anim_configs)
                    state.save_settings()
                self._send_json({"ok": True, "config": cfg})
            elif self.path == "/api/live/reset_preset":
                with state.lock:
                    aid = str(body.get("anim_id", state.anim_id))
                    base = DEFAULT_ANIM_CONFIGS.get(aid, DEFAULT_ANIM_CONFIGS["dual_wave"])
                    cfg = {
                        "primary": list(base["primary"]),
                        "secondary": list(base["secondary"]),
                        "speed": float(base["speed"]),
                        "brightness": float(base["brightness"]),
                    }
                    state.anim_configs[aid] = cfg
                    if aid == state.anim_id:
                        state.primary = tuple(cfg["primary"])  # type: ignore[assignment]
                        state.secondary = tuple(cfg["secondary"])  # type: ignore[assignment]
                        state.speed = float(cfg["speed"])
                        state.brightness = float(cfg["brightness"])
                    _save_presets(state.anim_configs)
                self._send_json({"ok": True, "config": cfg})
            elif self.path == "/api/live/start":
                state.start_live()
                self._send_json({"ok": True, "responds": state.hid.responds_to_protocol})
            elif self.path == "/api/live/stop":
                state.stop_live()
                self._send_json({"ok": True})
            elif self.path == "/api/hardware/apply":
                state.stop_live()
                if not state.hid.responds_to_protocol:
                    self._send_json({"ok": False, "error": "Klavye USB-C ile bağlı değil veya yanıt vermiyor."})
                    return
                ok = state.hid.set_hardware_mode(
                    mode_id=int(body.get("mode_id", 0)),
                    color=tuple(int(c) for c in body.get("color", [56, 227, 237])[:3]),  # type: ignore[arg-type]
                    brightness=int(body.get("brightness", 255)),
                    speed=int(body.get("speed", 3)),
                    direction=int(body.get("direction", 0)),
                    colorful=bool(body.get("colorful", True)),
                )
                self._send_json({"ok": ok, "error": None if ok else "Komut gönderilemedi."})
            elif self.path == "/api/perkey/save":
                state.stop_live()
                if not state.hid.responds_to_protocol:
                    self._send_json({"ok": False, "error": "Klavye USB-C ile bağlı değil veya yanıt vermiyor."})
                    return
                raw_colors = body.get("colors", {})
                key_colors = {int(k): tuple(int(c) for c in v[:3]) for k, v in raw_colors.items()}
                ok1 = state.hid.set_custom_per_key(key_colors)  # type: ignore[arg-type]
                col = tuple(int(c) for c in body.get("color", [56, 227, 237])[:3])
                ok2 = state.hid.set_hardware_mode(mode_id=15, color=col, brightness=255, speed=3, colorful=False)  # type: ignore[arg-type]
                self._send_json({"ok": ok1 and ok2, "error": None if (ok1 and ok2) else "Kaydedilemedi."})
            elif self.path == "/api/shutdown":
                self._send_json({"ok": True})
                state.shutdown_event.set()
            else:
                self.send_error(404)

    return Handler


def _launch_app_window(url: str) -> Optional[subprocess.Popen[bytes]]:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    profile_dir = Path(os.environ.get("LOCALAPPDATA", str(BASE_DIR))) / "Vexor82Studio" / "WebProfile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    for exe in candidates:
        if os.path.exists(exe):
            return subprocess.Popen([
                exe,
                f"--app={url}",
                "--window-size=1220,860",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--disable-features=TranslateUI",
            ])
    webbrowser.open(url)
    return None


def _try_wake_existing_instance() -> bool:
    if not ACTIVE_PORT_FILE.exists():
        return False
    try:
        port = int(ACTIVE_PORT_FILE.read_text(encoding="utf-8").strip())
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/open_ui",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> None:
    no_browser = "--no-browser" in sys.argv
    no_tray = "--no-tray" in sys.argv
    if not no_browser and _try_wake_existing_instance():
        return

    state = StudioState()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", 18482), make_handler(state))
    except OSError:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}/"

    ACTIVE_PORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE_PORT_FILE.write_text(str(port), encoding="utf-8")

    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    ui_lock = threading.Lock()
    ui_proc: list[Optional[subprocess.Popen[bytes]]] = [None]
    last_open_ts = [0.0]
    ico_str = str(UI_ASSETS_DIR / "app.ico")

    def _attach_window_icon() -> None:
        hits = 0
        for _ in range(30):
            if state.shutdown_event.is_set():
                return
            if apply_window_icon(ico_str):
                hits += 1
                if hits >= 3:
                    return
            time.sleep(0.3)

    def open_ui() -> None:
        with ui_lock:
            if focus_app_window(ico_str):
                return
            now = time.monotonic()
            if now - last_open_ts[0] < 1.5:
                return
            last_open_ts[0] = now
            ui_proc[0] = _launch_app_window(url)
            threading.Thread(target=_attach_window_icon, daemon=True).start()

    state.on_open_ui = open_ui

    def toggle_live() -> None:
        if state.live_running:
            state.stop_live()
        else:
            state.start_live()

    def select_anim_from_tray(aid: str) -> None:
        state.select_animation(aid)
        if not state.live_running:
            state.start_live()

    def toggle_auto_usb() -> None:
        with state.lock:
            state.auto_start_usb = not state.auto_start_usb
            state.save_settings()

    def toggle_app_rules() -> None:
        with state.lock:
            state.app_rules_enabled = not state.app_rules_enabled
            state._last_fg_exe = ""
            state._was_on_rule = False
            state.save_settings()

    def toggle_idle_off() -> None:
        with state.lock:
            state.idle_auto_off = not state.idle_auto_off
            state.update_idle_state()
            state.save_settings()

    def toggle_startup() -> None:
        set_startup_enabled(not is_startup_enabled())

    tray: Optional[SystemTray] = None
    if not no_tray:
        tray = SystemTray(
            get_state=lambda: {
                "live_running": state.live_running,
                "auto_start_usb": state.auto_start_usb,
                "app_rules_enabled": state.app_rules_enabled,
                "idle_auto_off": state.idle_auto_off,
                "startup_enabled": is_startup_enabled(),
                "selected_anim": state.anim_id,
            },
            on_open_ui=open_ui,
            on_toggle_live=toggle_live,
            on_select_anim=select_anim_from_tray,
            on_toggle_auto_usb=toggle_auto_usb,
            on_toggle_app_rules=toggle_app_rules,
            on_toggle_idle_off=toggle_idle_off,
            on_toggle_startup=toggle_startup,
            on_session_lock=state.set_session_locked,
            on_exit=lambda: state.shutdown_event.set(),
            icon_path=UI_ASSETS_DIR / "app.ico",
        )
        tray.start()

    if not no_browser:
        open_ui()

    try:
        while not state.shutdown_event.is_set():
            # Keep running in background if tray is active; only exit on window close when --no-tray is set
            if no_tray and ui_proc[0] is not None and ui_proc[0].poll() is not None:
                break
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        if tray is not None:
            tray.stop()
        try:
            ACTIVE_PORT_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        state.cleanup()
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()

"""Windows HID driver for the Gravion Vexor 82 mechanical keyboard.

Uses native Windows APIs (setupapi.dll, hid.dll, kernel32.dll) via ctypes
so no external packages are required.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from typing import Dict, Optional, Tuple


# Supported USB VID/PID pairs: Wired USB-C and 2.4GHz Wireless Dongle
SUPPORTED_DEVICES = [
    (0x5566, 0x000A, "Kablolu (USB-C)"),
    (0x5566, 0x0008, "Kablolu (USB-C)"),
    (0xA8A6, 0x3353, "2.4GHz Kablosuz Dongle"),
]

# Hardware lighting modes (extracted from DeviceDriver.exe 0x4172b0 for Vexor 82)
HARDWARE_MODES = [
    (0, "Dalga (Wave)"),
    (1, "Dalga Işığı (Wave Light)"),
    (2, "Spektrum (Spectrum)"),
    (3, "Uçtan Uca (End-to-End)"),
    (4, "Mutant"),
    (5, "Nefes Alma (Breathe)"),
    (6, "Sabit (Fixed)"),
    (7, "Yayılma (Proliferate)"),
    (8, "Hücre (Cell)"),
    (9, "Parıltı (Shinning)"),
    (10, "Radyal Çizgi (Radial)"),
    (11, "Spiral"),
    (12, "Halka Koşusu (Ring)"),
    (13, "Koşucu Işık (Runners)"),
    (14, "Yakınsama (Converge)"),
    (15, "Özel (Custom)"),
]

REPORT_LEN = 65
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
DIGCF_PRESENT = 0x00000002
DIGCF_DEVICEINTERFACE = 0x00000010
HIDP_STATUS_SUCCESS = 0x00110000
ERROR_IO_PENDING = 997
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8),
    ]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


class _HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", ctypes.c_void_p),
    ]


def _setup_winapi():
    setupapi = ctypes.windll.setupapi
    hid = ctypes.windll.hid
    kernel32 = ctypes.windll.kernel32

    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CreateEventW.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    kernel32.GetOverlappedResult.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    kernel32.CancelIo.argtypes = [ctypes.c_void_p]
    kernel32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    kernel32.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]

    hid.HidD_GetHidGuid.argtypes = [ctypes.c_void_p]
    hid.HidD_FlushQueue.restype = wintypes.BOOL
    hid.HidD_FlushQueue.argtypes = [ctypes.c_void_p]
    hid.HidD_GetAttributes.restype = wintypes.BOOL
    hid.HidD_GetAttributes.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hid.HidD_GetPreparsedData.restype = wintypes.BOOL
    hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    hid.HidP_GetCaps.restype = wintypes.LONG
    hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

    return setupapi, hid, kernel32


class Vexor82HID:
    """Thread-safe HID controller for the Gravion Vexor 82 keyboard."""

    def __init__(self) -> None:
        self._setupapi, self._hid, self._kernel32 = _setup_winapi()
        self._lock = threading.RLock()
        self._handle: Optional[int] = None
        self._device_label: str = "Bağlı Değil"
        self._vid_pid: Optional[Tuple[int, int]] = None
        self._responds: bool = False
        self._write_failures: int = 0

    @property
    def is_connected(self) -> bool:
        return self._handle is not None

    @property
    def responds_to_protocol(self) -> bool:
        return self._responds

    @property
    def status_text(self) -> str:
        if not self._handle:
            return "Bağlı Değil (Önizleme Modu)"
        if self._responds:
            return f"Bağlı: {self._device_label}"
        return f"Algılandı: {self._device_label} (Yanıt Yok - USB-C önerilir)"

    def has_wired_usb_present(self) -> bool:
        """Lightweight check for whether a wired USB-C Vexor 82 HID device is currently present."""
        guid = _GUID()
        self._hid.HidD_GetHidGuid(ctypes.byref(guid))
        hdev = self._setupapi.SetupDiGetClassDevsW(
            ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
        )
        if not hdev or hdev == INVALID_HANDLE_VALUE:
            return False
        try:
            did = _SP_DEVICE_INTERFACE_DATA()
            did.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
            idx = 0
            cb_detail = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            while self._setupapi.SetupDiEnumDeviceInterfaces(
                hdev, None, ctypes.byref(guid), idx, ctypes.byref(did)
            ):
                idx += 1
                req = wintypes.DWORD(0)
                self._setupapi.SetupDiGetDeviceInterfaceDetailW(
                    hdev, ctypes.byref(did), None, 0, ctypes.byref(req), None
                )
                if req.value == 0:
                    continue
                buf = ctypes.create_string_buffer(req.value)
                ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = cb_detail
                if not self._setupapi.SetupDiGetDeviceInterfaceDetailW(
                    hdev, ctypes.byref(did), buf, req.value, None, None
                ):
                    continue
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                h = self._kernel32.CreateFileW(
                    path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
                )
                if not h or h == INVALID_HANDLE_VALUE:
                    continue
                try:
                    attr = _HIDD_ATTRIBUTES()
                    attr.Size = ctypes.sizeof(_HIDD_ATTRIBUTES)
                    if self._hid.HidD_GetAttributes(h, ctypes.byref(attr)) and attr.VendorID == 0x5566 and attr.ProductID in (0x000A, 0x0008):
                        return True
                finally:
                    self._kernel32.CloseHandle(h)
        finally:
            self._setupapi.SetupDiDestroyDeviceInfoList(hdev)
        return False

    def connect(self) -> bool:
        """Scan for wired or 2.4GHz Vexor 82 HID interfaces and open the control pipe."""
        with self._lock:
            self.disconnect()

            guid = _GUID()
            self._hid.HidD_GetHidGuid(ctypes.byref(guid))
            hdev = self._setupapi.SetupDiGetClassDevsW(
                ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
            )
            if not hdev or hdev == INVALID_HANDLE_VALUE:
                return False

            candidates = []
            try:
                did = _SP_DEVICE_INTERFACE_DATA()
                did.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
                idx = 0
                cb_detail = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
                while self._setupapi.SetupDiEnumDeviceInterfaces(
                    hdev, None, ctypes.byref(guid), idx, ctypes.byref(did)
                ):
                    idx += 1
                    req = wintypes.DWORD(0)
                    self._setupapi.SetupDiGetDeviceInterfaceDetailW(
                        hdev, ctypes.byref(did), None, 0, ctypes.byref(req), None
                    )
                    if req.value == 0:
                        continue
                    buf = ctypes.create_string_buffer(req.value)
                    ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = cb_detail
                    if not self._setupapi.SetupDiGetDeviceInterfaceDetailW(
                        hdev, ctypes.byref(did), buf, req.value, None, None
                    ):
                        continue

                    path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                    h = self._kernel32.CreateFileW(
                        path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
                    )
                    if not h or h == INVALID_HANDLE_VALUE:
                        continue

                    try:
                        attr = _HIDD_ATTRIBUTES()
                        attr.Size = ctypes.sizeof(_HIDD_ATTRIBUTES)
                        if not self._hid.HidD_GetAttributes(h, ctypes.byref(attr)):
                            continue

                        matched = next(
                            (d for d in SUPPORTED_DEVICES if d[0] == attr.VendorID and d[1] == attr.ProductID),
                            None,
                        )
                        if not matched:
                            continue

                        pp = ctypes.c_void_p()
                        if self._hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                            try:
                                caps = _HIDP_CAPS()
                                if self._hid.HidP_GetCaps(pp, ctypes.byref(caps)) == HIDP_STATUS_SUCCESS:
                                    if caps.InputReportByteLength >= REPORT_LEN and caps.OutputReportByteLength >= REPORT_LEN:
                                        priority = 0 if attr.VendorID == 0x5566 else 1
                                        candidates.append((priority, path, attr.VendorID, attr.ProductID, matched[2]))
                            finally:
                                self._hid.HidD_FreePreparsedData(pp)
                    finally:
                        self._kernel32.CloseHandle(h)
            finally:
                self._setupapi.SetupDiDestroyDeviceInfoList(hdev)

            candidates.sort(key=lambda item: item[0])
            for _, path, vid, pid, label in candidates:
                h = self._kernel32.CreateFileW(
                    path,
                    GENERIC_READ | GENERIC_WRITE,
                    FILE_SHARE_READ | FILE_SHARE_WRITE,
                    None,
                    OPEN_EXISTING,
                    FILE_FLAG_OVERLAPPED,
                    None,
                )
                if h and h != INVALID_HANDLE_VALUE:
                    self._handle = h
                    self._vid_pid = (vid, pid)
                    self._device_label = f"{label} ({vid:04X}:{pid:04X})"
                    self._write_failures = 0
                    self._responds = self._probe_protocol()
                    return True

            return False

    def disconnect(self) -> None:
        with self._lock:
            if self._handle is not None:
                self._kernel32.CloseHandle(self._handle)
                self._handle = None
                self._vid_pid = None
                self._device_label = "Bağlı Değil"
                self._responds = False

    @staticmethod
    def _build_packet(payload: bytes | list[int]) -> bytes:
        pkt = bytearray(REPORT_LEN)
        n = min(len(payload), REPORT_LEN)
        pkt[:n] = payload[:n]
        pkt[4] = sum(pkt[5:REPORT_LEN]) & 0xFF
        return bytes(pkt)

    def _write_only(self, pkt: bytes, timeout_ms: int = 120) -> bool:
        if not self._handle:
            return False
        ov = _OVERLAPPED()
        ov.hEvent = self._kernel32.CreateEventW(None, True, False, None)
        if not ov.hEvent:
            return False
        try:
            written = wintypes.DWORD(0)
            ok = self._kernel32.WriteFile(
                self._handle, pkt, REPORT_LEN, ctypes.byref(written), ctypes.byref(ov)
            )
            if not ok:
                err = self._kernel32.GetLastError()
                if err != ERROR_IO_PENDING:
                    return False
                res = self._kernel32.WaitForSingleObject(ov.hEvent, timeout_ms)
                if res != 0:
                    self._kernel32.CancelIo(self._handle)
                    return False
                self._kernel32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(written), False)
            return written.value == REPORT_LEN
        finally:
            self._kernel32.CloseHandle(ov.hEvent)

    def _read_only(self, timeout_ms: int = 250) -> Optional[bytes]:
        if not self._handle:
            return None
        ov = _OVERLAPPED()
        ov.hEvent = self._kernel32.CreateEventW(None, True, False, None)
        if not ov.hEvent:
            return None
        try:
            rbuf = ctypes.create_string_buffer(REPORT_LEN)
            read_cnt = wintypes.DWORD(0)
            ok = self._kernel32.ReadFile(
                self._handle, rbuf, REPORT_LEN, ctypes.byref(read_cnt), ctypes.byref(ov)
            )
            if not ok:
                err = self._kernel32.GetLastError()
                if err != ERROR_IO_PENDING:
                    return None
                res = self._kernel32.WaitForSingleObject(ov.hEvent, timeout_ms)
                if res != 0:
                    self._kernel32.CancelIo(self._handle)
                    return None
                self._kernel32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(read_cnt), False)
            return bytes(rbuf)[: read_cnt.value]
        finally:
            self._kernel32.CloseHandle(ov.hEvent)

    def _send_cmd(self, payload: bytes | list[int], timeout_ms: int = 250) -> Optional[bytes]:
        with self._lock:
            if not self._handle:
                return None
            self._hid.HidD_FlushQueue(self._handle)
            cmd = payload[2] if len(payload) > 2 else None
            pkt = self._build_packet(payload)
            if not self._write_only(pkt, timeout_ms=timeout_ms):
                return None
            for _ in range(5):
                resp = self._read_only(timeout_ms=timeout_ms)
                if not resp:
                    return None
                if cmd is None or (len(resp) > 2 and resp[2] == cmd):
                    return resp
            return None

    def _probe_protocol(self) -> bool:
        resp = self._send_cmd([0x00, 0x55, 0x01], timeout_ms=200)
        if resp and len(resp) > 1 and resp[1] == 0xAA:
            self._send_cmd([0x00, 0x55, 0x02], timeout_ms=150)
            return True
        return False

    def read_config(self) -> Optional[bytearray]:
        """Read current 65-byte device configuration block (0x55 0x05)."""
        with self._lock:
            if not self._handle:
                return None
            self._send_cmd([0x00, 0x55, 0x01], timeout_ms=200)
            resp = self._send_cmd([0x00, 0x55, 0x05, 0x00, 0x00, 0x20], timeout_ms=250)
            self._send_cmd([0x00, 0x55, 0x02], timeout_ms=200)
            if resp and len(resp) >= 20:
                return bytearray(resp)
            return None

    def set_hardware_mode(
        self,
        mode_id: int,
        color: Tuple[int, int, int] = (56, 227, 237),
        brightness: int = 255,
        speed: int = 3,
        direction: int = 0,
        colorful: bool = True,
        disable_win: bool = False,
        disable_alttab: bool = False,
        disable_altf4: bool = False,
    ) -> bool:
        """Apply a built-in hardware RGB lighting mode (0x55 0x06)."""
        with self._lock:
            if not self._handle:
                return False

            self._send_cmd([0x00, 0x55, 0x01], timeout_ms=200)
            pkt = bytearray(REPORT_LEN)

            r, g, b = color
            pkt[0] = 0x00
            pkt[1] = 0x55
            pkt[2] = 0x06
            pkt[5] = 0x20
            pkt[11] = mode_id & 0xFF
            pkt[12] = max(0, min(255, brightness))
            pkt[13] = max(0, min(4, 4 - speed))
            pkt[14] = direction & 0xFF
            pkt[15] = 1 if colorful else 0
            pkt[16] = 0
            pkt[17] = r & 0xFF
            pkt[18] = g & 0xFF
            pkt[19] = b & 0xFF
            flags = (1 if disable_win else 0) | (2 if disable_alttab else 0) | (4 if disable_altf4 else 0)
            pkt[26] = flags

            resp = self._send_cmd(pkt, timeout_ms=250)
            self._send_cmd([0x00, 0x55, 0x02], timeout_ms=200)
            if resp and len(resp) > 1:
                self._responds = resp[1] == 0xAA
                return self._responds
            return False

    def set_custom_per_key(self, key_colors: Dict[int, Tuple[int, int, int]]) -> bool:
        """Save custom per-key RGB colors to keyboard memory (0x55 0x0B)."""
        with self._lock:
            if not self._handle:
                return False

            # 7 packets * 56 bytes (last packet 48 bytes) = 384 bytes (128 RGB slots * 3 bytes)
            buf = bytearray(7 * 56)
            for idx, (r, g, b) in key_colors.items():
                if 0 <= idx < 128:
                    off = idx * 3
                    buf[off : off + 3] = bytes((r & 0xFF, g & 0xFF, b & 0xFF))

            self._send_cmd([0x00, 0x55, 0x01], timeout_ms=200)
            ok = True
            for i in range(7):
                chunk_len = 48 if i == 6 else 56
                offset = i * 56
                pkt = bytearray(REPORT_LEN)
                pkt[0] = 0x00
                pkt[1] = 0x55
                pkt[2] = 0x0B
                pkt[5] = chunk_len
                pkt[6] = offset & 0xFF
                pkt[7] = (offset >> 8) & 0xFF
                pkt[9 : 9 + chunk_len] = buf[offset : offset + chunk_len]
                resp = self._send_cmd(pkt, timeout_ms=150)
                if not resp or len(resp) < 2 or resp[1] != 0xAA:
                    ok = False
            self._send_cmd([0x00, 0x55, 0x02], timeout_ms=200)
            return ok

    def set_live_mode(self, enabled: bool) -> bool:
        """Enable or disable live RGB streaming mode (0x55 0xDC)."""
        with self._lock:
            if not self._handle:
                return False
            resp = self._send_cmd([0x00, 0x55, 0xDC, 0x01 if enabled else 0x00], timeout_ms=150)
            if not enabled:
                self._hid.HidD_FlushQueue(self._handle)
            return bool(resp and len(resp) > 1 and resp[1] == 0xAA)

    def stream_live_frame(self, key_colors: Dict[int, Tuple[int, int, int]]) -> bool:
        """Stream a live per-key RGB frame (0x55 0xDD, 8 packets)."""
        with self._lock:
            if not self._handle:
                return False
            buf = bytearray(8 * 56)
            for idx, (r, g, b) in key_colors.items():
                if 0 <= idx < 112:
                    off = idx * 4
                    buf[off : off + 4] = bytes((r & 0xFF, g & 0xFF, b & 0xFF, 0xFF))

            for i in range(8):
                chunk_len = 44 if i == 7 else 56
                offset = i * 56
                pkt = bytearray(REPORT_LEN)
                pkt[0] = 0x00
                pkt[1] = 0x55
                pkt[2] = 0xDD
                pkt[5] = chunk_len
                pkt[6] = offset & 0xFF
                pkt[7] = (offset >> 8) & 0xFF
                pkt[9 : 9 + chunk_len] = buf[offset : offset + chunk_len]
                built = self._build_packet(pkt)
                if not self._write_only(built, timeout_ms=40):
                    self._write_failures += 1
                    if self._write_failures >= 3:
                        self.disconnect()
                    return False
                self._read_only(timeout_ms=30)
            self._write_failures = 0
            return True

    def factory_reset(self) -> bool:
        """Send factory reset command (0x55 0xEE)."""
        with self._lock:
            if not self._handle:
                return False
            resp = self._send_cmd([0x00, 0x55, 0xEE], timeout_ms=300)
            return bool(resp and len(resp) > 1 and resp[1] == 0xAA)

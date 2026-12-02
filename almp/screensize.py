# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""How big the screen ALMP opens on really is, read BEFORE Qt starts (8.6.2).

Interface size "Automatic" makes the whole app bigger on a TV (over 32", not ultrawide: the same rule as
"TV size in fullscreen" since 8.6.1). Qt needs the size factor (QT_SCALE_FACTOR) before QApplication
exists, so the size is read here without Qt:
  * Windows: the primary monitor (where ALMP's window opens), GetDeviceCaps HORZSIZE / VERTSIZE (mm).
  * Linux: the EDID of the connected screen in /sys/class/drm (only when exactly one screen is connected).
Nothing is written, nothing leaves the PC. A missing or unbelievable size means "not a TV": normal size.
"""
import os
import sys

from .logic import TV_MONITOR_MAX_INCHES, is_shape_only_size, is_ultrawide, screen_diagonal_inches

TV_UI_SCALE = 1.5          # the whole app on a TV; fullscreen adds its own TV size on top (about 2x in all)

_cache = {}


def ui_scale_for_screen(width_mm, height_mm):
    """1.5 for a TV (over 32", 16:9-ish, or a screen that reports only its shape, as TVs and AV receivers
    do), 1.0 for a monitor, a laptop or an unknown size (0 or missing)."""
    if is_shape_only_size(width_mm, height_mm):
        return TV_UI_SCALE
    diag = screen_diagonal_inches(width_mm, height_mm)
    if diag is None or diag <= TV_MONITOR_MAX_INCHES or is_ultrawide(width_mm, height_mm):
        return 1.0
    return TV_UI_SCALE


def edid_size_mm(edid):
    """(width, height) in mm from an EDID block: the first detailed timing (mm) when it has a size,
    else the basic size in cm (bytes 21-22). None when the block is not EDID or has no size."""
    if not isinstance(edid, (bytes, bytearray)) or len(edid) < 128:
        return None
    if bytes(edid[:8]) != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return None
    dtd = edid[54:72]
    if dtd[0] or dtd[1]:                                  # a timing descriptor (not a text one)
        w = dtd[12] | ((dtd[14] & 0xF0) << 4)
        h = dtd[13] | ((dtd[14] & 0x0F) << 8)
        if w > 0 and h > 0:
            return w, h
    if edid[21] and edid[22]:
        return edid[21] * 10, edid[22] * 10
    return None


def linux_screen_mm(drm="/sys/class/drm"):
    """The size of the one connected screen, or None (no screen, several screens, no EDID)."""
    try:
        names = sorted(os.listdir(drm))
    except OSError:
        return None
    found = []
    for name in names:
        if "-" not in name:                               # card0 itself, not an output like card0-HDMI-A-1
            continue
        path = os.path.join(drm, name)
        try:
            with open(os.path.join(path, "status"), encoding="ascii", errors="replace") as f:
                if f.read().strip() != "connected":
                    continue
            with open(os.path.join(path, "edid"), "rb") as f:
                found.append(edid_size_mm(f.read(512)))
        except OSError:
            continue
    if len(found) != 1:
        return None                                       # which one ALMP opens on is not known
    return found[0]


def windows_screen_mm():
    """The primary monitor's size in mm (GetDeviceCaps HORZSIZE / VERTSIZE), or None."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32

        class MONITORINFOEXW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
        gdi32.CreateDCW.restype = wintypes.HDC
        gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
        gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        monitor = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)    # MONITOR_DEFAULTTOPRIMARY
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        hdc = gdi32.CreateDCW(info.szDevice, info.szDevice, None, None)
        if not hdc:
            return None
        try:
            return gdi32.GetDeviceCaps(hdc, 4), gdi32.GetDeviceCaps(hdc, 6)   # HORZSIZE, VERTSIZE
        finally:
            gdi32.DeleteDC(hdc)
    except Exception:          # noqa: BLE001 - never stop ALMP from starting
        return None


def screen_mm(platform=None):
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return windows_screen_mm()
    if platform.startswith("linux"):
        return linux_screen_mm()
    return None


def automatic_ui_scale():
    """The size "Automatic" means on this PC now (read once per run, so Settings shows what Qt got)."""
    if "scale" not in _cache:
        size = screen_mm()
        _cache["mm"] = size
        _cache["scale"] = ui_scale_for_screen(*size) if size else 1.0
    return _cache["scale"]


def resolve_ui_scale(value):
    """The interface size to use: a number the user chose, or the automatic one."""
    if value == "auto":
        return automatic_ui_scale()
    try:
        return float(value)
    except (TypeError, ValueError):
        return 1.0

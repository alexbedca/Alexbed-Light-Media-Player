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


# 8.6.2: AV receivers that show their own EDID (no size, their own name) instead of the TV's. Used ONLY when
# the size is unknown, so a monitor that reports its size is never made big by a name.
RECEIVER_MAKERS = {"YMH": "Yamaha", "DON": "Denon", "MJI": "Marantz", "ONK": "Onkyo", "PIO": "Pioneer"}
RECEIVER_NAME_WORDS = ("YAMAHA", "DENON", "MARANTZ", "ONKYO", "PIONEER", "INTEGRA", "HARMAN", "ARCAM", "ANTHEM",
                       "RECEIVER", "BDHT", "HTIB")
# Receiver model names (the EDID name has at most 13 characters). Alexander's Yamaha: "RX-V379".
RECEIVER_MODEL_PATTERNS = (
    r"^RX-[VA]\d",          # Yamaha RX-V379, RX-A2080
    r"^AVR",                # Denon AVR-X1700H, Harman Kardon AVR 151
    r"^(SR|NR)\d{4}",       # Marantz SR6015, NR1711
    r"^TX-(NR|SR|RZ|L)\d",  # Onkyo TX-NR686, TX-SR393
    r"^VSX-?\d",            # Pioneer VSX-934
    r"^STR-[A-Z]{1,2}\d",   # Sony STR-DH790, STR-AN1000
)


def edid_maker(edid):
    """The three-letter maker code in an EDID (SAM = Samsung, YMH = Yamaha), or ""."""
    try:
        if bytes(edid[:8]) != b"\x00\xff\xff\xff\xff\xff\xff\x00":
            return ""
        v = (edid[8] << 8) | edid[9]
        letters = [((v >> 10) & 31), ((v >> 5) & 31), (v & 31)]
        return "".join(chr(c + 64) for c in letters) if all(1 <= c <= 26 for c in letters) else ""
    except (TypeError, IndexError):
        return ""


def is_av_receiver(edid):
    """True when the EDID is an AV receiver's own (maker code or name), not the TV's behind it."""
    if not edid:
        return False
    if edid_maker(edid) in RECEIVER_MAKERS:
        return True
    name = edid_name(edid).upper()
    if any(word in name for word in RECEIVER_NAME_WORDS):
        return True
    import re
    return any(re.match(pattern, name) for pattern in RECEIVER_MODEL_PATTERNS)


def pick_edid(base, override):
    """Which EDID decides, in the order Alexander and Windows use (8.6.2):
    1. an AV receiver's EDID (base or override): a TV is behind it, whatever size it sends;
    2. an override (CRU's EDID_OVERRIDE) with a believable size: that is what Windows uses, set on purpose;
    3. the screen's own EDID;  then (in windows_screen_info) Windows' figure, unless it is made up.
    Returns (label, edid) or None."""
    for which, edid in (("EDID override", override), ("EDID", base)):
        if edid and is_av_receiver(edid):
            return which, edid
    if override:
        size = edid_size_mm(override)
        if size and (is_shape_only_size(*size) or screen_diagonal_inches(*size) is not None):
            return "EDID override", override
    if base:
        return "EDID", base
    if override:
        return "EDID override", override
    return None


def is_made_up_windows_size(size_mm, size_px, dpi=96.0):
    """True when Windows' size is only the resolution at 96 DPI (1920 px -> 508 mm), which it makes up when the
    EDID has no believable size. Within 2 mm."""
    try:
        (w, h), (pw, ph) = size_mm, size_px
        return abs(w - pw * 25.4 / dpi) <= 2 and abs(h - ph * 25.4 / dpi) <= 2
    except (TypeError, ValueError):
        return False


def ui_scale_for_edid(size, edid=None):
    """The Automatic size from what the screen reports. An AV receiver's EDID (maker code or name) means a TV
    is behind it, WHATEVER size it reports: a receiver has no screen, and the offline PC's Yamaha RX-V379 sends
    a made-up 480 x 270 mm (22"), even inside the TV's own registry entry (SAM03EA). Otherwise: by its size
    (ui_scale_for_screen); no believable size: 100%."""
    if is_av_receiver(edid):
        return TV_UI_SCALE
    if size and (is_shape_only_size(*size) or screen_diagonal_inches(*size) is not None):
        return ui_scale_for_screen(*size)
    return 1.0


def is_tv(size, edid=None):
    """True (a TV), False (a monitor) or None (nothing to go by) - for fullscreen's TV size."""
    if is_av_receiver(edid) or (size and is_shape_only_size(*size)):
        return True
    if size and screen_diagonal_inches(*size) is not None:
        return ui_scale_for_screen(*size) > 1.0
    return None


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


def linux_screen_info(drm="/sys/class/drm"):
    """(size in mm or None, where it came from, EDID bytes or None) for the one connected screen."""
    try:
        names = sorted(os.listdir(drm))
    except OSError:
        return None, "no screen list (/sys/class/drm)", None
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
                edid = f.read(512)
            found.append((edid_size_mm(edid), f"EDID of {name.split('-', 1)[1]}", edid_name(edid), edid))
        except OSError:
            continue
    if len(found) != 1:
        return None, f"{len(found)} screens connected: not known which one ALMP opens on", None
    size, source, name, edid = found[0]
    return size, source + (f' ("{name}")' if name else ""), edid


def linux_screen_mm(drm="/sys/class/drm"):
    """The size of the one connected screen, or None (no screen, several screens, no EDID)."""
    return linux_screen_info(drm)[0]


def edid_name(edid):
    """The screen's name from its EDID (descriptor 0xFC), or "" (for the About window only)."""
    try:
        for k in range(4):
            d = edid[54 + 18 * k:72 + 18 * k]
            if d[:3] == b"\x00\x00\x00" and d[3] == 0xFC:
                return bytes(d[5:18]).split(b"\n")[0].decode("ascii", "replace").strip()
    except (TypeError, IndexError):
        pass
    return ""


def _windows_registry_edid(device_id):
    """The EDID bytes Windows keeps for a monitor. The device interface name looks like
    "<prefix>#DISPLAY#SAM7094#5&52cce&0&UID4355#{guid}"; the EDID is in the registry under
    HKLM SYSTEM/CurrentControlSet/Enum/DISPLAY/SAM7094/5&52cce&0&UID4355/Device Parameters."""
    import winreg
    parts = device_id.split("#")
    if len(parts) < 3:
        return None
    key = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{parts[1]}\{parts[2]}\Device Parameters"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
        value, _kind = winreg.QueryValueEx(k, "EDID")
    return bytes(value)


def _windows_registry_edid_override(device_id):
    """An EDID override written by a tool such as CRU (Custom Resolution Utility): Device Parameters\\EDID_OVERRIDE,
    value "0" = the first block. Used only when the screen's own EDID has no size."""
    import winreg
    parts = device_id.split("#")
    if len(parts) < 3:
        return None
    key = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{parts[1]}\{parts[2]}\Device Parameters\EDID_OVERRIDE"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
        value, _kind = winreg.QueryValueEx(k, "0")
    return bytes(value)


def windows_screen_info():
    """(size in mm or None, where it came from, EDID bytes or None) for the primary monitor, where ALMP opens.
    8.6.2: the monitor's own EDID first (registry), as on Linux. Windows' GetDeviceCaps HORZSIZE / VERTSIZE
    is only the fallback: when the EDID has no believable size (a TV that reports only its shape),
    Windows makes one up from the resolution at 96 DPI (1920 px -> 508 mm, a "23-inch monitor")."""
    try:
        import ctypes
        from ctypes import wintypes
        # Own copies: argtypes set here must not change the shared ctypes.windll functions other code uses.
        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")

        class MONITORINFOEXW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

        class DISPLAY_DEVICEW(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                        ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                        ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
        user32.EnumDisplayDevicesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                               ctypes.POINTER(DISPLAY_DEVICEW), wintypes.DWORD]
        gdi32.CreateDCW.restype = wintypes.HDC
        gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
        gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        monitor = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)    # MONITOR_DEFAULTTOPRIMARY
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None, "main monitor not found", None
        # The monitor attached to that output NOW (a receiver and the TV behind it can take turns, e.g.
        # YMH31AD and SAM03EA): the one Windows marks active, else the first. Its device instance names the
        # registry key, so an old entry of another monitor is never read.
        device_id = ""
        for j in range(8):
            dev = DISPLAY_DEVICEW()
            dev.cb = ctypes.sizeof(dev)
            if not user32.EnumDisplayDevicesW(info.szDevice, j, ctypes.byref(dev), 1):   # EDD_GET_DEVICE_INTERFACE_NAME
                break
            if not device_id or dev.StateFlags & 1:                                    # DISPLAY_DEVICE_ACTIVE
                device_id, device_text = dev.DeviceID, dev.DeviceString
                if dev.StateFlags & 1:
                    break
        if device_id:
            try:
                base = _windows_registry_edid(device_id)
            except OSError:
                base = None
            try:
                override = _windows_registry_edid_override(device_id)
            except OSError:
                override = None
            model = device_id.split("#")[1] if device_id.count("#") >= 2 else ""
            choice = pick_edid(base, override)
            if choice:
                which, edid = choice
                label = f'{which} {model} ("{edid_name(edid) or device_text}")'
                return edid_size_mm(edid), label, edid
        hdc = gdi32.CreateDCW(info.szDevice, info.szDevice, None, None)
        if not hdc:
            return None, "no EDID, no size from Windows", None
        try:
            size = gdi32.GetDeviceCaps(hdc, 4), gdi32.GetDeviceCaps(hdc, 6)   # HORZSIZE, VERTSIZE
        finally:
            gdi32.DeleteDC(hdc)
        px = (info.rcMonitor.right - info.rcMonitor.left, info.rcMonitor.bottom - info.rcMonitor.top)
        if is_made_up_windows_size(size, px):
            return None, f"no EDID; Windows' {size[0]} x {size[1]} mm is only made up from the resolution", None
        return size, "Windows' size for the main monitor (no EDID found)", None
    except Exception as e:          # noqa: BLE001 - never stop ALMP from starting
        return None, f"could not read the screen size ({type(e).__name__})", None


def windows_screen_mm():
    return windows_screen_info()[0]


def screen_info(platform=None):
    """(size in mm or None, where it came from, EDID bytes or None)."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return windows_screen_info()
    if platform.startswith("linux"):
        return linux_screen_info()
    return None, "not read on this system", None


def screen_mm(platform=None):
    return screen_info(platform)[0]


def describe_screen(size, source, scale, edid=None, system_scale=1.0):
    """One plain line for About and the log: what ALMP saw and what "Automatic" decided."""
    if is_av_receiver(edid):
        name = edid_name(edid) or edid_maker(edid)
        what = ((f"{size[0]} x {size[1]} mm ignored" if size else "no size")
                + f' = an AV receiver ("{name}"), the TV is behind it -> TV')
    elif not size:
        what = "no size"
    else:
        w, h = size
        diag = screen_diagonal_inches(w, h)
        if is_shape_only_size(w, h):
            what = f"{w} x {h} mm = only the shape (TVs and AV receivers report this) -> TV"
        elif diag is None:
            what = f"{w} x {h} mm (not believable)"
        elif is_ultrawide(w, h):
            what = f'{w} x {h} mm = {diag:.0f}" ultrawide -> monitor'
        else:
            what = f'{w} x {h} mm = {diag:.0f}" -> ' + ("TV" if diag > TV_MONITOR_MAX_INCHES else "monitor")
    line = f"Screen: {what}; from {source}. Interface size Automatic = {round(scale * 100)}%"
    if system_scale > 1.01:
        added = extra_scale(scale, system_scale)
        line += (f" (Windows already scales this screen to {round(system_scale * 100)}%, ALMP adds "
                 f"{round(added * 100)}%)")
    return line + "."


def windows_display_scale():
    """Windows' own display scale for the main monitor (1.0, 1.25, 1.5 ...), or 1.0. Qt applies it by itself."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, shcore = ctypes.WinDLL("user32"), ctypes.WinDLL("shcore")
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        shcore.GetScaleFactorForMonitor.argtypes = [wintypes.HMONITOR, ctypes.POINTER(ctypes.c_int)]
        factor = ctypes.c_int(100)
        if shcore.GetScaleFactorForMonitor(user32.MonitorFromPoint(wintypes.POINT(0, 0), 1), ctypes.byref(factor)):
            return 1.0
        return max(1.0, factor.value / 100.0)
    except Exception:          # noqa: BLE001
        return 1.0


def system_display_scale(platform=None):
    platform = sys.platform if platform is None else platform
    return windows_display_scale() if platform == "win32" else 1.0


def extra_scale(wanted, system_scale):
    """What ALMP adds on top of the system's own scaling so the total is `wanted` (never below 100%).
    The offline PC: Windows already at 150% on the TV, so Automatic adds nothing (8.6.2 test build: 225%)."""
    try:
        return max(1.0, round(float(wanted) / max(1.0, float(system_scale)), 2))
    except (TypeError, ValueError, ZeroDivisionError):
        return 1.0


def automatic_ui_scale():
    """The size "Automatic" means on this PC now (read once per run, so Settings shows what Qt got)."""
    if "scale" not in _cache:
        size, source, edid = screen_info()
        wanted = ui_scale_for_edid(size, edid)
        system = system_display_scale()
        _cache["mm"] = size
        _cache["scale"] = extra_scale(wanted, system)
        _cache["is_tv"] = is_tv(size, edid)
        _cache["report"] = describe_screen(size, source, wanted, edid, system)
    return _cache["scale"]


def detected_tv():
    """The screen check's answer for the screen ALMP opens on: True, False or None (unknown)."""
    automatic_ui_scale()
    return _cache.get("is_tv")


def screen_report():
    """What the screen check saw and decided (About window, log)."""
    automatic_ui_scale()
    return _cache.get("report", "")


def resolve_ui_scale(value):
    """The interface size to use: a number the user chose, or the automatic one."""
    if value == "auto":
        return automatic_ui_scale()
    try:
        return float(value)
    except (TypeError, ValueError):
        return 1.0

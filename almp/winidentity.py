# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional Start-menu shortcut, so Windows shows ALMP's name in the media pop-up.

Without it, the Windows media pop-up (Quick Settings, volume keys) says "Unknown app" above the track:
ALMP is portable, so Windows has no Start-menu entry to take the name and icon from. A plain shortcut
"Alexbed Light Media Player" to ALMP.exe in the user's Start menu is enough (tested 2026-12-02 on
Windows 11: name and icon shown, still one taskbar button).

It deliberately sets NO AppUserModelID (8.2.8: an own ID split the window from a pin of ALMP.exe and
showed two taskbar buttons). Pins are never touched.

On by default (Alexander, 2026-12-02: installed players get the same entry from their installer). At
start ALMP adds it, except when ALMP runs from a USB stick or a CD (the entry would break when the
stick is pulled out). Unticking it in Settings > Windows removes it and saves "start_menu_entry": false,
so it is never added again; Remove-ALMP-Defaults.bat deletes it. When the ALMP folder moves, the next
start points the shortcut at the new ALMP.exe.

Plain ctypes (Windows' own ole32), no extra package. Layouts (method order of each COM interface) are
from the Windows SDK: shobjidl_core.h (IShellLinkW), objidl.h (IPersistFile).
"""
import os
import sys
import uuid

from .logsetup import log

DISPLAY_NAME = "Alexbed Light Media Player"
SHORTCUT_NAME = DISPLAY_NAME + ".lnk"

CLSID_SHELL_LINK = "00021401-0000-0000-C000-000000000046"
IID_ISHELL_LINK_W = "000214F9-0000-0000-C000-000000000046"
IID_IPERSIST_FILE = "0000010B-0000-0000-C000-000000000046"

VT_QI, VT_RELEASE = 0, 2
# IShellLinkW
VT_SL_GET_PATH, VT_SL_SET_DESCRIPTION, VT_SL_SET_WORKDIR, VT_SL_SET_ICON, VT_SL_SET_PATH = 3, 7, 9, 17, 20
# IPersistFile
VT_PF_LOAD, VT_PF_SAVE = 5, 6

STGM_READ = 0
CLSCTX_INPROC_SERVER = 1
COINIT_APARTMENTTHREADED = 2


def start_menu_dir(environ=None):
    environ = os.environ if environ is None else environ
    return os.path.join(environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")


def shortcut_path(environ=None):
    return os.path.join(start_menu_dir(environ), SHORTCUT_NAME)


def same_path(a, b):
    try:
        return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))
    except (TypeError, ValueError):
        return False


class _Shell:
    """IShellLinkW + IPersistFile with ctypes. Use inside `with _Shell() as sh:` (COM on this thread)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.c = ctypes
        self.w = wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                        ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

        self.GUID = GUID
        self.ole32 = ctypes.WinDLL("ole32.dll")
        self.ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.ole32.CoInitializeEx.restype = ctypes.c_long
        self.ole32.CoUninitialize.argtypes = []
        self.ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_uint32,
                                                ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        self.ole32.CoCreateInstance.restype = ctypes.c_long
        self._hr = -1

    def __enter__(self):
        self._hr = self.ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        return self

    def __exit__(self, *exc):
        if self._hr >= 0:              # S_OK or S_FALSE: this call added a reference, give it back
            self.ole32.CoUninitialize()
        return False

    def guid(self, text):
        return self.GUID.from_buffer_copy(uuid.UUID(text).bytes_le)

    def call(self, obj, index, argtypes, *args):
        c = self.c
        if not obj:
            raise OSError("null COM pointer")
        vtbl = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *argtypes)(vtbl[index])(obj, *args)

    def check(self, hr, what):
        if hr < 0:
            raise OSError(f"{what} failed: HRESULT {hr & 0xFFFFFFFF:#010x}")

    def release(self, obj):
        if obj:
            c = self.c
            vtbl = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
            c.WINFUNCTYPE(c.c_ulong, c.c_void_p)(vtbl[VT_RELEASE])(obj)

    def _link(self):
        c = self.c
        link, pf = c.c_void_p(), c.c_void_p()
        clsid, iid = self.guid(CLSID_SHELL_LINK), self.guid(IID_ISHELL_LINK_W)
        self.check(self.ole32.CoCreateInstance(c.byref(clsid), None, CLSCTX_INPROC_SERVER,
                                               c.byref(iid), c.byref(link)), "CoCreateInstance")
        g = self.guid(IID_IPERSIST_FILE)
        hr = self.call(link, VT_QI, [c.POINTER(self.GUID), c.POINTER(c.c_void_p)], c.byref(g), c.byref(pf))
        if hr < 0:
            self.release(link)
            self.check(hr, "QueryInterface(IPersistFile)")
        return link, pf

    def target(self, path):
        """Where a .lnk file points."""
        c = self.c
        link, pf = self._link()
        try:
            self.check(self.call(pf, VT_PF_LOAD, [self.w.LPCWSTR, c.c_uint32], path, STGM_READ), "Load")
            buf = c.create_unicode_buffer(32768)
            self.check(self.call(link, VT_SL_GET_PATH, [c.c_wchar_p, c.c_int, c.c_void_p, c.c_uint32],
                                 buf, 32768, None, 0), "GetPath")
            return buf.value
        finally:
            self.release(pf)
            self.release(link)

    def create(self, path, target):
        c = self.c
        link, pf = self._link()
        try:
            self.check(self.call(link, VT_SL_SET_PATH, [self.w.LPCWSTR], target), "SetPath")
            self.check(self.call(link, VT_SL_SET_WORKDIR, [self.w.LPCWSTR], os.path.dirname(target)),
                       "SetWorkingDirectory")
            self.check(self.call(link, VT_SL_SET_ICON, [self.w.LPCWSTR, c.c_int], target, 0), "SetIconLocation")
            self.check(self.call(link, VT_SL_SET_DESCRIPTION, [self.w.LPCWSTR], "Plays music and videos"),
                       "SetDescription")
            self.check(self.call(pf, VT_PF_SAVE, [self.w.LPCWSTR, c.c_int], path, 1), "Save")
        finally:
            self.release(pf)
            self.release(link)


DRIVE_REMOVABLE, DRIVE_CDROM = 2, 5          # GetDriveTypeW (USB sticks and SD cards are "removable")


def start_action(wanted, is_installed, drive_type):
    """What to do at start: "add", "repair" or None. Pure: checked in the tests."""
    if is_installed:
        return "repair"                      # keep it pointing at this ALMP.exe (also when unwanted:
                                             # the user may have made it with an older ALMP or by hand)
    if wanted and drive_type not in (DRIVE_REMOVABLE, DRIVE_CDROM):
        return "add"
    return None


def on_start(exe, wanted, environ=None):
    """Background thread at start: add the shortcut (default on) or repair it. Returns the action."""
    if sys.platform != "win32" or not exe:
        return None
    from .platform_win import get_drive_type
    action = start_action(wanted, installed(environ), get_drive_type(exe))
    if action == "add":
        ok, details = set_shortcut(exe, True, environ)
        log.info("Start-menu shortcut added: %s", details if ok else "FAILED " + details)
    elif action == "repair":
        repair(exe, environ)
    return action


def installed(environ=None):
    return sys.platform == "win32" and os.path.isfile(shortcut_path(environ))


def set_shortcut(exe, on, environ=None):
    """Settings > Windows: add or remove the Start-menu shortcut. Returns (ok, details)."""
    if sys.platform != "win32":
        return False, "Windows only"
    path = shortcut_path(environ)
    try:
        if not on:
            if os.path.isfile(path):
                os.remove(path)
            return True, "removed"
        if not exe or not os.path.isfile(exe):
            return False, "ALMP.exe was not found"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with _Shell() as sh:
            sh.create(path, exe)
        return True, path
    except Exception as e:          # noqa: BLE001
        log.warning("Start-menu shortcut could not be changed", exc_info=True)
        return False, str(e)


def repair(exe, environ=None):
    """At start (background thread): if the shortcut exists but points at an ALMP.exe that is GONE (the
    folder was moved), point it at this one. 8.7.0: a shortcut to another ALMP.exe that still exists
    (a second copy, a USB stick, an older version) is left alone. Returns True when it was changed."""
    from .platform_win import should_repoint
    path = shortcut_path(environ)
    if sys.platform != "win32" or not exe or not os.path.isfile(path):
        return False
    try:
        with _Shell() as sh:
            target = sh.target(path)
            if not should_repoint(target, exe):
                if not same_path(target, exe):
                    log.info("Start-menu shortcut left alone: it belongs to %s", target)
                return False
            sh.create(path, exe)
        log.info("Start-menu shortcut now points at %s", exe)
        return True
    except Exception:          # noqa: BLE001
        log.debug("Start-menu shortcut repair failed", exc_info=True)
        return False

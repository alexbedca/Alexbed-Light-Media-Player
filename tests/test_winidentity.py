# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""8.6.3: the optional Start-menu shortcut that makes Windows show ALMP's name in its media pop-up."""
import os
import pathlib
import sys

import pytest

from almp import player
from almp import winidentity as wi
from almp.settings import DEFAULTS, effective_settings


def test_mixer_name_is_almp():
    # mpv's default name in the Windows volume mixer and PipeWire is "mpv".
    assert player.mpv_options(1, platform="win32")["audio_client_name"] == "Alexbed Light Media Player"
    assert player.mpv_options(1, platform="win32")["title"] == "Alexbed Light Media Player"   # mixer name
    assert player.mpv_options(1, platform="linux", environ={}, proc_version="Linux")["audio_client_name"] \
        == "Alexbed Light Media Player"


def test_on_by_default_and_no_own_id():
    # On by default (like installed players get from their installer); unticking saves False.
    assert DEFAULTS["start_menu_entry"] is True
    assert effective_settings({})["start_menu_entry"] is True
    assert effective_settings({"start_menu_entry": False})["start_menu_entry"] is False
    src = pathlib.Path(wi.__file__).read_text(encoding="utf-8")
    assert "SetCurrentProcessExplicitAppUserModelID" not in src
    assert "User Pinned" not in src                                  # taskbar pins are never touched


def test_start_action():
    fixed, usb, cd, net = 3, wi.DRIVE_REMOVABLE, wi.DRIVE_CDROM, 4
    assert wi.start_action(True, False, fixed) == "add"
    assert wi.start_action(True, False, net) == "add"
    assert wi.start_action(True, False, usb) is None                 # would break when the stick is pulled
    assert wi.start_action(True, False, cd) is None
    assert wi.start_action(False, False, fixed) is None              # the user turned it off: never again
    assert wi.start_action(True, True, usb) == "repair"              # made on purpose: keep it pointing right
    assert wi.start_action(False, True, fixed) == "repair"


def test_remove_defaults_bat_deletes_it():
    bat = (pathlib.Path(wi.__file__).parent.parent / "Remove-ALMP-Defaults.bat").read_text(encoding="utf-8")
    assert "Start Menu\\Programs\\" + wi.SHORTCUT_NAME in bat


def test_not_windows(monkeypatch):
    monkeypatch.setattr(wi.sys, "platform", "linux")
    assert wi.installed() is False
    assert wi.set_shortcut("x", True)[0] is False
    assert wi.repair("x") is False
    assert wi.on_start("x", True) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shell links")
def test_on_off_and_repair(tmp_path):
    env = {"APPDATA": str(tmp_path)}
    exe = os.path.join(os.environ["WINDIR"], "notepad.exe")          # stands in for ALMP.exe
    moved = os.path.join(os.environ["WINDIR"], "regedit.exe")         # "the ALMP folder was moved"
    assert not wi.installed(env)
    assert wi.repair(exe, env) is False                               # off: nothing is created
    assert not wi.installed(env)
    ok, path = wi.set_shortcut(exe, True, env)
    assert ok and wi.installed(env) and path == wi.shortcut_path(env)
    with wi._Shell() as sh:
        assert wi.same_path(sh.target(path), exe)
    assert wi.repair(exe, env) is False                               # already right: left alone
    # 8.7.0: another ALMP.exe that still exists keeps its shortcut (a second copy, a USB stick)
    old_dir = tmp_path / "old ALMP"
    old_dir.mkdir()
    old_exe = old_dir / "ALMP.exe"
    old_exe.write_bytes(b"MZ")
    assert wi.set_shortcut(str(old_exe), True, env)[0]
    assert wi.repair(moved, env) is False
    with wi._Shell() as sh:
        assert wi.same_path(sh.target(path), str(old_exe))
    old_exe.unlink()                                                  # "the ALMP folder was moved"
    assert wi.repair(moved, env) is True
    with wi._Shell() as sh:
        assert wi.same_path(sh.target(path), moved)
    assert wi.set_shortcut(exe, False, env) == (True, "removed")
    assert not wi.installed(env)
    assert wi.set_shortcut(exe, False, env)[0] is True                # removing twice is fine
    assert wi.set_shortcut(os.path.join(str(tmp_path), "missing.exe"), True, env)[0] is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shell links")
def test_first_start_adds_it_and_off_stays_off(tmp_path):
    env = {"APPDATA": str(tmp_path)}
    exe = os.path.join(os.environ["WINDIR"], "notepad.exe")          # on the fixed system drive
    assert wi.on_start(exe, False, env) is None and not wi.installed(env)   # turned off: nothing added
    assert wi.on_start(exe, True, env) == "add" and wi.installed(env)       # default: added at start
    assert wi.on_start(exe, True, env) == "repair"                          # next start: only checked

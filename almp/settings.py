# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""settings.json in ALMP's Data folder (or %APPDATA%\\ALMP if that cannot be written): defaults, safe loading, migration from older versions, saving.

Rules that never change:
  * The loop mode is never saved (always Off at start).
  * The playlist is not saved (ALMP starts clean), unless the user turns on "restore_playlist" (8.5.0,
    off by default): then it is written to last-playlist.m3u8 next to this file on close.
  * Keys written by older versions keep working; unknown keys are kept as they are.
"""
import json
import os
from pathlib import Path

from .logsetup import log
from .paths import get_settings_dir

SETTINGS_DIR = get_settings_dir()
SETTINGS_PATH = SETTINGS_DIR / "settings.json"


def use_folder(folder):
    """Point settings.json and positions.json at `folder` (called once at start, after the Data
    folder was chosen)."""
    global SETTINGS_DIR, SETTINGS_PATH
    SETTINGS_DIR = Path(folder)
    SETTINGS_PATH = SETTINGS_DIR / "settings.json"
# Optional "continue long files" positions (only written when that setting is switched on).
POSITIONS_FILE_NAME = "positions.json"

# Older versions (v7) could save the last playlist and video positions here. ALMP now always
# starts clean, so these files are removed once at start-up: they only held file history.
LEGACY_HISTORY_FILES = ("resume.json", "last_playlist.json", "last_playlist.tmp")
# "loop_single" was saved by v7/v8.0.0. The loop choice is now temporary (always Off at start),
# so an old value is dropped from settings.json the next time settings are saved.
LEGACY_SETTINGS_KEYS = ("remember_playlist", "loop_single")

SETTINGS_VERSION = 2          # 1 = v8.0.x (no "settings_version" key), 2 = v8.1

SCALE_CHOICES = [("Automatic (bigger on a TV)", "auto"), ("Normal (100%)", 1.0), ("Large (125%)", 1.25), ("Extra large (150%)", 1.5), ("Huge (200%)", 2.0)]
VIDEO_SIZE_CHOICES = [("Fit (whole picture)", "fit"), ("Fill (cropped)", "fill"), ("Stretch", "stretch")]
LARGE_BUTTON_CHOICES = [("Automatic (big on a TV in fullscreen)", "auto"), ("Always big", "always"), ("Never", "never")]
SUBTITLE_SIZE_CHOICES = [("Small", 0.8), ("Normal", 1.0), ("Large", 1.3), ("Huge", 1.7)]
LOG_MODE_CHOICES = [("Clear it when ALMP closes (kept only after an error)", "clear"),
                    ("Keep the last run", "keep"),
                    ("Off (no log file)", "off")]
UPSCALING_CHOICES = [("Standard", "standard"), ("Sharp", "sharp"), ("High quality", "high")]
ENHANCE_CHOICES = [("Automatic (built-in FSRCNNX, low-quality videos only)", "auto"),
                   ("My own shaders (shaders folder), low-quality videos only", "own"),
                   ("Off", "off")]
REPLAYGAIN_CHOICES = [("Automatic (album or track volume)", "auto"), ("Track volume", "track"),
                      ("Album volume", "album"), ("Off", "off")]
SOUND_PRESET_CHOICES = [("Off (sound as it is)", "off"), ("More bass", "bass"),
                        ("Clearer voices", "voice"), ("Night (softer loud parts)", "night")]

DEFAULTS = {
    "volume": 100,
    "shuffle": True,
    "remove_played": False,        # v8.1: Off for new installs (a list that shrinks surprised people)
    "high_contrast": False,
    "ui_scale": "auto",            # 8.6.2: "auto" = 150% on a TV (over 32"), 100% elsewhere
    "video_size": "fit",
    "keep_speed": True,            # the chosen speed stays for the next tracks (until ALMP closes)
    "normalize_volume": False,     # "Even out loud and quiet parts"
    "volume_boost": False,         # allow the volume up to 150%
    "subtitle_scale": 1.0,
    "subtitle_background": False,  # dark box behind subtitles
    "media_controls": True,        # Windows media controls / media keys while ALMP is in the background
    "resume_long_files": False,    # optional, off by default; only files of 20 minutes or more
    "sleep_fade": True,            # fade out during the last minute of the sleep timer
    "large_buttons": "auto",       # v8.2: start screen size in fullscreen: auto / always / never
    "play_fullscreen": False,      # v8.2.3: every video starts in fullscreen
    "show_subtitles": False,       # v8.2.4: subtitles hidden until turned on (remembered)
    "log_mode": "clear",           # v8.2.4: clear / keep / off
    "gapless": False,              # v8.2.4: gapless playback (prefetch the next track)
    "audio_exclusive": False,      # v8.2.4: WASAPI exclusive mode (bit-perfect)
    "audio_exclusive_device": "",  # Linux: "" = through PipeWire (exclusive); "alsa/hdmi:..." = straight to it
    "upscaling": "standard",       # v8.2.4: standard / sharp / high
    "user_shaders": False,         # v8.2.5: load the user's own .glsl files (8.2.7: read only to migrate)
    "enhance": "auto",             # v8.2.7: picture sharpening for low-quality videos: auto / own / off
    "replaygain": "off",           # v8.2.7: ReplayGain tags: auto / track / album / off. Off by default:
                                   # with a partly tagged library it makes the tagged albums quieter
    "sound_preset": "off",         # v8.5.0: off / bass / voice / night (never with Exclusive audio)
    "restore_playlist": False,     # v8.5.0: opt-in: reload the last playlist after the window is up
    "follow_system_contrast": True,  # v8.5.0: Windows Contrast theme on -> ALMP's high contrast too
    "deband": False,               # v8.6.0: mpv deband (stripes in dark scenes); off by itself when frames drop
    "time_display": "elapsed",     # v8.6.0: click the time: elapsed / remaining (remembered)
    "start_menu_entry": True,      # v8.6.3: Start-menu shortcut (Windows shows ALMP's name in its media
                                   # pop-up); False once the user unticks it, then it is never added again
    "fs_playlist_open": False,     # v8.6.3: the fullscreen playlist opens again as the user last left it
}


def wanted_high_contrast(settings, system_on):
    """ALMP's own choice, or Windows' Contrast theme when "follow" is on (8.5.0). Only the user's own
    choice is ever saved, so turning the Windows theme off again brings ALMP back as it was."""
    return bool(settings.get("high_contrast")) or (bool(settings.get("follow_system_contrast", True))
                                                   and bool(system_on))


LAST_PLAYLIST_NAME = "last-playlist.m3u8"     # 8.5.0: only written when "Restore last playlist" is on


def last_playlist_path(folder=None):
    return (Path(folder) if folder is not None else SETTINGS_DIR) / LAST_PLAYLIST_NAME


def save_last_playlist(paths, folder=None):
    """Write the playlist for the next start (through a temporary file). Returns True when written."""
    target = last_playlist_path(folder)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("#EXTM3U\n")
            f.writelines(p + "\n" for p in paths)
        os.replace(tmp, target)
        return True
    except OSError:
        log.warning("Could not save the last playlist", exc_info=True)
        return False


def forget_last_playlist(folder=None):
    """Delete the saved playlist (when the option is turned off). Returns True when a file was removed."""
    try:
        last_playlist_path(folder).unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        log.warning("Could not remove the saved playlist", exc_info=True)
        return False


def remove_legacy_history_files(folder=None):
    """Delete only the exact old history files listed above (never anything else). Returns what was removed."""
    folder = Path(folder) if folder is not None else SETTINGS_DIR
    removed = []
    for name in LEGACY_HISTORY_FILES:
        p = folder / name
        try:
            if p.is_file() and not p.is_symlink():
                p.unlink()
                removed.append(name)
        except OSError:
            log.warning("Could not remove old history file %s", p)
    return removed


def load_settings():
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.warning("settings.json could not be read; using defaults", exc_info=True)
        return {}


def save_settings(data):
    """Write settings.json (through a temporary file, so a power cut cannot leave half a file)."""
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_PATH.with_name(SETTINGS_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_PATH)
        return True
    except OSError:
        log.warning("Could not save settings", exc_info=True)
        return False


def update_settings(**changes):
    """Read, change a few keys, write back. Used when a setting changes in the Settings window."""
    data = load_settings()
    data.update(changes)
    for key in LEGACY_SETTINGS_KEYS:
        data.pop(key, None)
    return save_settings(data)


def settings_to_save(old, volume, shuffle, remove_played):
    """The settings.json content to write on close. The loop mode is never saved."""
    data = dict(old) if isinstance(old, dict) else {}
    data.update({"volume": int(volume), "shuffle": bool(shuffle), "remove_played": bool(remove_played)})
    for key in LEGACY_SETTINGS_KEYS:
        data.pop(key, None)
    return data


def _as_bool(v, default):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    return default


def _as_float(v, default, lo, hi):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f or not (lo <= f <= hi):          # NaN or out of range
        return default
    return f


def effective_settings(raw):
    """Settings with every key present and every value sane. `raw` is what settings.json held
    (any version, possibly broken). The result is only used in memory; unknown keys are not copied.

    Migration notes:
      * v8.0.x files always contain "remove_played" (it was saved on every close), so people who
        updated keep exactly what they had. Only new installs get the new default (Off).
      * "loop_single" / "remember_playlist" are ignored.
    """
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    for key in ("shuffle", "remove_played", "high_contrast", "keep_speed", "normalize_volume",
                "volume_boost", "subtitle_background", "media_controls", "resume_long_files", "sleep_fade",
                "play_fullscreen", "show_subtitles", "gapless", "audio_exclusive", "user_shaders",
                "start_menu_entry", "fs_playlist_open"):
        out[key] = _as_bool(raw.get(key, DEFAULTS[key]), DEFAULTS[key])
    max_volume = 150 if out["volume_boost"] else 100
    try:
        vol = int(raw.get("volume", DEFAULTS["volume"]))
    except (TypeError, ValueError):
        vol = DEFAULTS["volume"]
    out["volume"] = max(0, min(max_volume, vol))
    # 8.6.2: only the Settings window writes ui_scale, so a number in the file is the user's own choice and
    # always wins (also 1.0). No value, "auto" or a broken one: Automatic (bigger on a TV).
    raw_scale = raw.get("ui_scale", "auto")
    out["ui_scale"] = "auto" if raw_scale == "auto" else _as_float(raw_scale, "auto", 0.75, 3.0)
    vs = raw.get("video_size", "fit")
    out["video_size"] = vs if vs in {v for _l, v in VIDEO_SIZE_CHOICES} else "fit"
    lb = raw.get("large_buttons", "auto")
    out["large_buttons"] = lb if lb in ("auto", "always", "never") else "auto"
    lm = raw.get("log_mode", "clear")
    out["log_mode"] = lm if lm in {v for _l, v in LOG_MODE_CHOICES} else "clear"
    up = raw.get("upscaling", "standard")
    out["upscaling"] = up if up in {v for _l, v in UPSCALING_CHOICES} else "standard"
    out["subtitle_scale"] = _as_float(raw.get("subtitle_scale", 1.0), 1.0, 0.5, 3.0)
    en = raw.get("enhance")
    if en not in {v for _l, v in ENHANCE_CHOICES}:
        en = "own" if out["user_shaders"] else "auto"     # 8.2.5 "Use my own shaders" carries over
    out["enhance"] = en
    dev = raw.get("audio_exclusive_device", "")
    out["audio_exclusive_device"] = dev if isinstance(dev, str) and dev.startswith("alsa/") else ""
    rg = raw.get("replaygain", "off")
    out["replaygain"] = rg if rg in {v for _l, v in REPLAYGAIN_CHOICES} else "off"
    sp = raw.get("sound_preset", "off")
    out["sound_preset"] = sp if sp in {v for _l, v in SOUND_PRESET_CHOICES} else "off"
    out["restore_playlist"] = _as_bool(raw.get("restore_playlist", False), False)
    out["follow_system_contrast"] = _as_bool(raw.get("follow_system_contrast", True), True)
    out["deband"] = _as_bool(raw.get("deband", False), False)
    td = raw.get("time_display", "elapsed")
    out["time_display"] = td if td in ("elapsed", "remaining") else "elapsed"
    return out


def migrate_settings_file():
    """Bring settings.json up to the current version once (drops old loop/playlist keys).
    Returns the effective settings. Safe to call on every start."""
    raw = load_settings()
    if raw and raw.get("settings_version") != SETTINGS_VERSION:
        data = dict(raw)
        for key in LEGACY_SETTINGS_KEYS:
            data.pop(key, None)
        data["settings_version"] = SETTINGS_VERSION
        save_settings(data)
        raw = data
    return effective_settings(raw)


# --- optional resume positions -------------------------------------------------

def positions_path(folder=None):
    return (Path(folder) if folder is not None else SETTINGS_DIR) / POSITIONS_FILE_NAME


def load_positions(folder=None):
    try:
        data = json.loads(positions_path(folder).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {}


def save_positions(table, folder=None):
    p = positions_path(folder)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(table), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        log.warning("Could not save positions", exc_info=True)
        return False


def forget_positions(folder=None):
    """Delete the positions file (when the option is off, or 'Forget' is pressed)."""
    p = positions_path(folder)
    try:
        if p.is_file() and not p.is_symlink():
            p.unlink()
            return True
    except OSError:
        log.warning("Could not delete %s", p)
    return False

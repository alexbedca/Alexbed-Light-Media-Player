# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""mpv (libmpv) settings and small helpers. The window code calls these; nothing here draws.

Offline and locked down on purpose: no web-video plug-in (ytdl), no Lua/JS scripts, no user
mpv.conf, no network protocols are ever used by ALMP itself (only local files are loaded).
"""
import os
import sys

from .logsetup import log


def bundled_libmpv(base=None, platform=None):
    """Linux portable build: libmpv in the mpv-libs folder next to ALMP (nothing to install), or None
    (run from source: the system's libmpv2 is used)."""
    platform = sys.platform if platform is None else platform
    if not platform.startswith("linux"):
        return None
    if base is None:
        from .paths import app_dir
        base = app_dir()
    path = os.path.join(str(base), "mpv-libs", "libmpv.so.2")
    return path if os.path.isfile(path) else None


def _import_mpv(path=None):
    """import mpv. python-mpv looks for libmpv with ctypes.util.find_library("mpv"), which only knows
    installed libraries, so point it at the bundled copy while it loads."""
    if path is None:
        import mpv as module
        return module
    import ctypes.util
    original = ctypes.util.find_library
    ctypes.util.find_library = lambda name: path if name == "mpv" else original(name)
    try:
        import mpv as module
    finally:
        ctypes.util.find_library = original
    return module


MPV_LIBRARY = bundled_libmpv() or "system"
try:
    mpv = _import_mpv(None if MPV_LIBRARY == "system" else MPV_LIBRARY)
    MPV_IMPORT_ERROR = None
except Exception as _mpv_exc:          # noqa: BLE001 - mpv-2.dll missing, blocked by antivirus, or wrong build
    mpv = None
    MPV_IMPORT_ERROR = _mpv_exc

# "Even out loud and quiet parts": FFmpeg's dynamic audio normaliser (gentle settings, ~0.5 s delay).
NORMALIZE_FILTER = "lavfi=[dynaudnorm=f=250:g=15:p=0.9:m=8]"
BOOST_MAX_VOLUME = 150
NORMAL_MAX_VOLUME = 100
VIDEO_SIZES = ("fit", "fill", "stretch")
VIDEO_SIZE_NAMES = {"fit": "Fit", "fill": "Fill (cropped)", "stretch": "Stretch"}

# Video upscaling (Settings > Playback). Only mpv's own built-in scalers: no shader files, no downloads.
# "standard" puts back whatever mpv used when ALMP started (read once, see _init_player).
SCALER_KEYS = ("scale", "cscale", "dscale", "correct-downscaling", "sigmoid-upscaling", "deband")
UPSCALING_PROPERTIES = {
    "standard": {},
    "sharp": {"scale": "spline36", "cscale": "spline36", "dscale": "mitchell"},
    # The three extras were measured on a GTX 960 (720p and 360p on a 1080p screen): 0 dropped frames,
    # no measurable extra GPU load on top of ewa_lanczossharp.
    "high": {"scale": "ewa_lanczossharp", "cscale": "ewa_lanczossharp", "dscale": "mitchell",
             "correct-downscaling": True, "sigmoid-upscaling": True, "deband": True},
}


def mpv_options(wid, boost=False, subtitle_scale=1.0, platform=None, environ=None, proc_version=None,
                show_subtitles=False, gapless=False, audio_exclusive=False, shader_cache_dir=None,
                audio_device=None):
    """The options ALMP starts mpv with. Pure: easy to check in tests.
    The volume normaliser and the subtitle box are switched on after start (set_audio_filter,
    subtitle_background_options), so an mpv build without them can never stop playback from starting."""
    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    opts = dict(
        wid=str(int(wid)),
        osc=False,
        input_default_bindings=False,
        input_vo_keyboard=False,
        keep_open="no",
        idle="yes",
        hwdec="auto",
        cursor_autohide="no",
        # Lean, offline-only engine: no web-video plugin, no Lua scripts, ignore any
        # user mpv.conf, and keep the read-ahead buffers small (less memory, faster start).
        ytdl="no",
        load_scripts="no",
        config="no",
        demuxer_max_bytes="48MiB",
        demuxer_max_back_bytes="8MiB",
        volume_max=str(BOOST_MAX_VOLUME if boost else NORMAL_MAX_VOLUME),
        sub_scale=str(float(subtitle_scale)),
        sub_auto="fuzzy",
        # The name in PipeWire/PulseAudio (mpv's default is "mpv").
        audio_client_name="Alexbed Light Media Player",
        # The name in the Windows volume mixer: mpv names its WASAPI session after its window title
        # ("clip.mp4 - mpv" by default; measured 2026-12-08). mpv draws into ALMP's window, so this
        # title is shown nowhere else.
        title="Alexbed Light Media Player",
        # Subtitles are loaded (so they can be switched on at any time) but only shown when wanted.
        sub_visibility="yes" if show_subtitles else "no",
    )
    opts.update(gapless_options(gapless))
    if shader_cache_dir:
        # Prepared shaders are kept here, so FSRCNNX takes ~3 s to prepare only the first time
        # (measured on a GTX 960: 3.2 s first run, 1.2 s after). In ALMP's own Data folder: portable.
        opts["gpu_shader_cache_dir"] = str(shader_cache_dir)
    if audio_exclusive and (platform == "win32" or platform.startswith("linux")):
        opts.update(exclusive_audio_options(True, audio_device, platform))
    if platform.startswith("linux"):
        # mpv's own X11 window inside ALMP's video area must not take the mouse: with pointer events
        # selected there, X sends every move/click to mpv and ALMP never sees them (found on the real
        # Mint PC: moving the mouse in fullscreen did not bring the controls back). ALMP handles the mouse.
        opts["input_cursor"] = "no"
        # 5.1/7.1 films: offer mpv the standard layouts (5.1 = front, centre, LFE, REAR). Without this mpv keeps
        # the file's "5.1(side)" layout, and PipeWire's usual 5.1 output (front, rear, centre, LFE) then spreads
        # the side channels over other speakers (found on the Media PC with an LG home theater, 8.5.0 test).
        # Stereo files stay stereo; the "Direct" (ALSA) route already followed the device's own layout.
        opts["audio_channels"] = "7.1,5.1,stereo"
        forced_vo = environ.get("ALMP_VO")
        if forced_vo:
            opts["vo"] = forced_vo
        else:
            if proc_version is None:
                try:
                    with open("/proc/version", encoding="utf-8") as f:
                        proc_version = f.read()
                except OSError:
                    proc_version = ""
            if "microsoft" in proc_version.lower():
                opts.update(vo="x11", hwdec="no", profile="fast", vd_lavc_fast=True)
            elif environ.get("WAYLAND_DISPLAY") and environ.get("QT_QPA_PLATFORM", "").startswith("xcb"):
                # Wayland desktop: ALMP's window is an X11 window (XWayland, see app.py), but mpv
                # would pick its Wayland output and open a second window of its own. Keep it on X11
                # so the video is drawn inside ALMP (found on GNOME Wayland, Debian 13).
                # One name only: mpv 0.37 (bundled) rejects lists like "x11egl," and Debian's mpv 0.40 has no
                # GLX "x11". If a build rejects it anyway, start_mpv starts without it.
                opts["gpu_context"] = "x11egl"
    return opts


def start_mpv(factory, opts):
    """mpv.MPV(**opts). If this mpv build does not know the X11 output named in gpu_context,
    start again without it: playback must never fail because of that hint."""
    try:
        return factory(**opts)
    except ValueError as e:
        if "gpu_context" not in opts or "gpu-context" not in repr(e.args):
            raise
        log.warning("mpv does not accept gpu-context=%s; starting without it", opts["gpu_context"])
        return factory(**{k: v for k, v in opts.items() if k != "gpu_context"})


# Linux: devices ALMP can send the sound to directly (no PipeWire/PulseAudio mixing), from mpv's
# audio-device-list. hdmi:/front:/hw:/iec958: are the card itself without ALSA's conversion plug-ins.
EXCLUSIVE_DEVICE_PREFIXES = ("alsa/hdmi:", "alsa/front:", "alsa/hw:", "alsa/iec958:")


def exclusive_devices(device_list):
    """[(name, description)] of the direct devices in mpv's audio-device-list."""
    out = []
    for d in device_list or []:
        name = str(d.get("name", ""))
        if name.startswith(EXCLUSIVE_DEVICE_PREFIXES):
            out.append((name, str(d.get("description") or name)))
    return out


def exclusive_audio_options(on, device, platform=None):
    """mpv options for "Exclusive audio". Windows: WASAPI exclusive. Linux: straight to a chosen ALSA
    device (bit-perfect, PipeWire bypassed), or with no device chosen PipeWire's exclusive mode (mpv's
    ao_pipewire marks ALMP's stream exclusive; checked with mpv 0.37: node.exclusive = true)."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return {"audio_exclusive": "yes" if on else "no"}
    if not on:
        return {"audio_exclusive": "no", "audio_device": "auto"}
    if device:
        opts = {"audio_exclusive": "no", "audio_device": device}
        if is_hdmi_device(device):
            opts["audio_format"] = "s32"
        return opts
    return {"audio_exclusive": "yes", "audio_device": "auto"}


def is_hdmi_device(device):
    """Direct HDMI devices get 32-bit frames (audio-format=s32): some HDMI ports refuse 16-bit stereo
    outright (found 2026-11-26 on an Intel Haswell HDMI codec, Linux 7.0: S16_LE 2ch failed with an I/O
    error at any buffer size and playback froze at 0:00, while S32_LE 2ch worked). 16/24-bit sound sits
    unchanged in the upper bits, so this stays bit-perfect. Only "s32" is ever sent: mpv 0.37 refuses
    "no"/"auto" for audio-format, so a later switch away keeps s32 until ALMP restarts (harmless: lossless,
    and ALSA/PipeWire take it or mpv picks the device's own format)."""
    return str(device or "").startswith("alsa/hdmi:")


# Linux: seconds the clock may stand still while playing before ALMP treats the sound output as stuck.
STALL_SECONDS = 4
# Linux: seconds a loaded file may stay at 00:00 (not paused) before ALMP treats the output as not working.
# Longer than STALL_SECONDS: a hard disk waking up can take a few seconds before the first picture.
START_STUCK_SECONDS = 15        # a normal film start took 6-7 s in a slow VM: keep well clear of that


class OutputWatch:
    """Linux safety net for Exclusive audio (8.5.0). Fed every 250 ms while ALMP should be playing; says when
    the sound output is not really working, in any of the three ways seen on real PCs and VMs:
      * "stuck"  - the clock stands still for STALL_SECONDS (stuck PipeWire output)
      * "no_ao"  - no sound output for NO_AO_SECONDS in a row, or for more than half of the last
                   NO_AO_WINDOW seconds (mpv keeps retrying it: the output flickers on and off)
      * "drift"  - the clock runs more than 25% too fast or too slow for DRIFT_SECONDS, or more than 3x off
                   for FAST_DRIFT_SECONDS (no device to keep time: seen at 0.45x, 1.6x, 2x and 9x while
                   another program played)
    Only ALMP's OWN seeks (mark_seek: arrow keys, seek bar, chapters) and jumps backwards (A-B repeat, Loop
    One) start the measuring again: a clock racing ahead looks like a forward jump on every look, so a jump
    alone must not count as a seek (found on Ubuntu, 9x)."""

    NO_AO_SECONDS = 2.0
    NO_AO_WINDOW = 4.0
    DRIFT_SECONDS = 4.0
    DRIFT_LIMIT = 0.25
    FAST_DRIFT_SECONDS = 1.5
    SEEK_GRACE = 1.5                 # a seek ALMP asked for can land up to this long after the request

    def __init__(self):
        self.reset()
        self._seek_at = None

    def reset(self):
        self._last = None            # (now, pos) of the previous look
        self._still_since = None
        self._no_ao_since = None
        self._base = None            # (now, pos) where the drift measuring started
        self._ao_log = []            # (now, ao_present) for the share-of-time check

    def mark_seek(self, now):
        """ALMP itself is about to seek: the next jump is the user's, not a racing clock."""
        self._seek_at = now
        self._base = self._still_since = None

    def feed(self, now, pos, speed=1.0, ao_present=True, has_audio=True):
        if speed != getattr(self, "_speed", speed):
            self._base = None                                  # speed changed: measure again
        self._speed = speed
        if self._last is not None:
            dp = pos - self._last[1]
            own_seek = self._seek_at is not None and now - self._seek_at <= self.SEEK_GRACE
            if dp < -0.05 or (own_seek and abs(dp) > 0.5):
                self._base = self._still_since = None          # a seek or a loop: measure again from here
        self._last = (now, pos)
        if has_audio:
            self._ao_log.append((now, bool(ao_present)))
            self._ao_log = [(t, a) for t, a in self._ao_log if now - t <= self.NO_AO_WINDOW]
            if (now - self._ao_log[0][0] >= self.NO_AO_WINDOW - 0.3
                    and sum(1 for _t, a in self._ao_log if not a) > len(self._ao_log) / 2):
                self.reset()
                return "no_ao"
        if has_audio and not ao_present:
            if self._no_ao_since is None:
                self._no_ao_since = now
            elif now - self._no_ao_since >= self.NO_AO_SECONDS:
                self.reset()
                return "no_ao"
        else:
            self._no_ao_since = None
        if self._still_since is None or abs(pos - self._still_pos) > 0.01:
            self._still_since, self._still_pos = now, pos
        elif now - self._still_since >= STALL_SECONDS:
            self.reset()
            return "stuck"
        if self._base is None:
            self._base = (now, pos)
            return None
        span = now - self._base[0]
        if span >= self.FAST_DRIFT_SECONDS:
            ratio = (pos - self._base[1]) / (span * max(speed, 0.1))
            far_off = ratio > 3.0                                  # racing: a 30 s track ends in seconds
            if far_off or span >= self.DRIFT_SECONDS:
                if span >= self.DRIFT_SECONDS:
                    self._base = (now, pos)
                if pos > 0.5 and (far_off or (abs(ratio - 1.0) > self.DRIFT_LIMIT and abs(ratio) > 0.01)):
                    self.reset()
                    return "drift"
        return None


def audio_fallback_step(stage, device):
    """Next step when Exclusive audio's output could not be opened (Linux). stage: 0 = as chosen,
    1 = PipeWire (exclusive), 2 = PipeWire shared (normal sound). Returns (new stage, mpv options, label
    for the status line), or None when even the normal output failed. A chosen Direct device first falls
    back to PipeWire (exclusive); that also fails while another program plays, so shared comes last."""
    if stage == 0 and device:
        return 1, exclusive_audio_options(True, "", "linux"), "the normal output (PipeWire, exclusive)"
    if stage < 2:
        return 2, exclusive_audio_options(False, "", "linux"), "the normal shared output (PipeWire)"
    return None


def audio_output_failed(player):
    """True when a file with sound plays but mpv has no audio output (e.g. the chosen device is busy)."""
    try:
        if getattr(player, "current_ao", None):
            return False
        tracks = getattr(player, "track_list", None) or []
        return any(t.get("type") == "audio" and t.get("selected") for t in tracks)
    except Exception:          # noqa: BLE001
        return False


def gapless_options(on):
    """mpv options for "Gapless playback": keep the sound device open between tracks of the same
    format, and read the start of the next track while this one plays."""
    if on:
        return {"gapless_audio": "yes", "prefetch_playlist": "yes"}
    return {"gapless_audio": "weak", "prefetch_playlist": "no"}


# Optional user shaders (Settings > Playback): mpv shader files (.glsl / .hook) the user puts in a
# "shaders" folder next to ALMP.exe, for example FSRCNNX or Anime4K. ALMP ships none and downloads
# none; it only hands the files it finds to mpv (glsl-shaders). Off by default.
SHADER_FOLDER = "shaders"
SHADER_EXTENSIONS = (".glsl", ".hook")
MAX_USER_SHADERS = 16


def find_user_shaders(folder):
    """Shader files in `folder` (not its subfolders), sorted by name, at most MAX_USER_SHADERS.
    A missing or unreadable folder gives an empty list."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    found = []
    for name in sorted(names, key=str.casefold):
        full = os.path.join(folder, name)
        if name.lower().endswith(SHADER_EXTENSIONS) and os.path.isfile(full):
            found.append(full)
    return found[:MAX_USER_SHADERS]


def apply_user_shaders(player, paths):
    """Make mpv use exactly these shader files (an empty list removes them). mpv itself skips a file
    it cannot compile, so a broken file never stops playback. Returns False if mpv refused."""
    if player is None:
        return False
    try:
        player.command("change-list", "glsl-shaders", "clr", "")
        for path in paths:
            player.command("change-list", "glsl-shaders", "append", path)
        return True
    except Exception:          # noqa: BLE001 - mpv raises its own error types
        log.warning("mpv did not accept the shader list %r", paths, exc_info=True)
        return False


# 8.2.7: picture sharpening for low-quality videos. ALMP includes ONE shader file, FSRCNNX x2 by igv
# (LGPL-3.0-or-later, see LICENSES/LGPL-3.0.txt and THIRD-PARTY-NOTICES.txt) in the "shaders-builtin"
# folder; nothing is downloaded. ALMP hands it to mpv only for videos of LOW_QUALITY_MAX_HEIGHT lines
# or fewer, and the shader itself only runs while mpv enlarges the picture 1.3x or more.
BUILTIN_SHADER_DIR = "shaders-builtin"
BUILTIN_SHADER = "FSRCNNX_x2_16-0-4-1.glsl"
LOW_QUALITY_MAX_HEIGHT = 720


def enhance_shaders(mode, height, builtin_path, own_paths):
    """The shader files to use for a video `height` lines high. auto: the built-in FSRCNNX;
    own: the user's files; off (or an HD video, or a height not known): none."""
    if mode not in ("auto", "own") or not height or height > LOW_QUALITY_MAX_HEIGHT:
        return []
    if mode == "auto":
        return [builtin_path] if builtin_path and os.path.isfile(builtin_path) else []
    return list(own_paths)


def too_many_dropped_frames(dropped, seconds, fps):
    """True when the graphics card cannot keep up: more than 5% of the frames (and at least 10)
    were dropped in `seconds` of playback."""
    fps = fps if isinstance(fps, (int, float)) and fps > 0 else 30.0
    return seconds > 0 and dropped > max(10, 0.05 * fps * seconds)


DROP_WATCH_WARMUP_S = 1.5    # mpv prepares a shader in the first moments: a one-off burst of drops
DROP_WATCH_SECONDS = 6.0     # then this many seconds of playback are measured


def drop_watch_step(watch, pos, drops, fps):
    """One look at the dropped-frame count while a picture extra (sharpening, deband) is on.

    `watch` is (position, dropped frames, armed) from the previous look. Returns (watch, result):
    result is None while still measuring, else (dropped, seconds, too_many) and the watch is None.
    The count starts after DROP_WATCH_WARMUP_S of playback; a seek (backwards, or more than 30 s
    forwards) starts the count again. Picture sharpening (8.2.7) and Deband (8.6.0) use this same rule."""
    pos0, drops0, armed = watch
    if pos < pos0 or pos - pos0 > 30:
        return (float(pos), int(drops), armed), None
    if not armed:
        if pos - pos0 >= DROP_WATCH_WARMUP_S:
            return (float(pos), int(drops), True), None
        return watch, None
    if pos - pos0 < DROP_WATCH_SECONDS:
        return watch, None
    dropped = int(drops) - drops0
    return None, (dropped, pos - pos0, too_many_dropped_frames(dropped, pos - pos0, fps))


def deband_value(setting_on, upscaling, blocked):
    """mpv's deband for the video that is playing (8.6.0). "High quality" upscaling has always included
    deband (measured: no drops on a GTX 960), so it stays on there; otherwise the Deband setting decides,
    unless ALMP turned it off for this file because frames were dropped."""
    if upscaling == "high":
        return True
    return bool(setting_on) and not blocked


def replaygain_mode(setting, path, neighbours, shuffle, exclusive):
    """mpv's replaygain value ("no" / "track" / "album") for `path`.
    auto: the album volume when tracks of one folder play in list order (a neighbour in the list is
    in the same folder and shuffle is off), the track volume otherwise, and none with exclusive
    (bit-perfect) audio, which must reach the DAC untouched."""
    if setting in ("track", "album"):
        return setting
    if setting != "auto" or exclusive:
        return "no"
    if not shuffle and path:
        folder = os.path.dirname(path)
        if any(n and n != path and os.path.dirname(n) == folder for n in neighbours):
            return "album"
    return "track"


def upscaling_properties(level, standard=None):
    """mpv properties for Standard / Sharp / High quality. `standard` = mpv's own values at start."""
    if level in ("sharp", "high"):
        return dict(UPSCALING_PROPERTIES[level])
    return dict(standard or {})


_SAMPLE_FORMAT_BITS = {"u8": 8, "s16": 16, "s24": 24, "s32": 32, "u8p": 8, "s16p": 16, "s32p": 32,
                       "float": "32-bit float", "floatp": "32-bit float", "double": "64-bit float",
                       "doublep": "64-bit float"}
_LOSSLESS_EXT = {".flac": "FLAC", ".wav": "WAV", ".aiff": "AIFF", ".aif": "AIFF", ".aifc": "AIFF",
                 ".ape": "APE", ".alac": "ALAC", ".wv": "WavPack", ".tta": "TTA", ".dsf": "DSD", ".dff": "DSD"}


def audio_format_text(ext, codec=None, samplerate=None, bits=None, sample_format=None):
    """'FLAC - 24-bit / 96 kHz' for the playing bar, from what is known about the playing track only.
    `bits` comes from the file's own header (exact); without it the decoder's sample format is used,
    except s32/float, which decoders also use for 24-bit or lossy audio (so they would mislead)."""
    ext = (ext or "").lower()
    name = _LOSSLESS_EXT.get(ext)
    if name is None:
        c = (codec or "").strip()
        name = c.upper() if c else ext.lstrip(".").upper()
    if (codec or "").lower() == "alac":
        name = "ALAC"                  # Apple Lossless inside an .m4a file
    parts = []
    depth = None
    if isinstance(bits, int) and bits > 0:
        depth = f"{bits}-bit"
    elif ext in _LOSSLESS_EXT and sample_format in ("s16", "s16p", "s24", "u8", "u8p"):
        depth = f"{_SAMPLE_FORMAT_BITS[sample_format]}-bit"
    if depth:
        parts.append(depth)
    try:
        rate = int(samplerate or 0)
    except (TypeError, ValueError):
        rate = 0
    if rate > 0:
        khz = rate / 1000
        parts.append(f"{khz:g} kHz" if khz != int(khz) else f"{int(khz)} kHz")
    if not name:
        return ""
    return f"{name} - {' / '.join(parts)}" if parts else name


def subtitle_background_options(on):
    """mpv properties for a dark box behind subtitles (easier to read on bright pictures)."""
    if on:
        return {"sub-border-style": "background-box", "sub-back-color": "#C0000000"}
    return {"sub-border-style": "outline-and-shadow", "sub-back-color": "#00000000"}


def video_size_properties(mode):
    """mpv properties for Fit / Fill (cropped) / Stretch."""
    if mode == "fill":
        return {"keepaspect": True, "panscan": 1.0}
    if mode == "stretch":
        return {"keepaspect": False, "panscan": 0.0}
    return {"keepaspect": True, "panscan": 0.0}


def next_video_size(mode):
    try:
        return VIDEO_SIZES[(VIDEO_SIZES.index(mode) + 1) % len(VIDEO_SIZES)]
    except ValueError:
        return "fit"


def get_mpv_end_reason(event):
    """'EOF', 'STOP', 'QUIT', 'ERROR', 'REDIRECT' or 'UNKNOWN' from a python-mpv end-file event
    (the shape of that event changed between python-mpv versions)."""
    try:
        data = getattr(event, "data", None)
        reason = None
        if isinstance(data, dict):
            reason = data.get("reason")
        elif data is not None:
            reason = getattr(data, "reason", None)
        if reason is None:
            reason = getattr(event, "reason", None)
        if reason is None:
            return "UNKNOWN"

        enum_name = getattr(reason, "name", None)
        if enum_name:
            return str(enum_name).upper()

        enum_value = getattr(reason, "value", reason)
        try:
            numeric_reason = int(enum_value)
            reason_map = {0: "EOF", 2: "STOP", 3: "QUIT", 4: "ERROR", 5: "REDIRECT"}
            return reason_map.get(numeric_reason, f"UNKNOWN_{numeric_reason}")
        except (TypeError, ValueError):
            pass

        reason_text = str(enum_value).upper()
        for word in ("EOF", "STOP", "QUIT", "ERROR", "REDIRECT"):
            if word in reason_text:
                return word
        return reason_text
    except Exception:          # noqa: BLE001 - must never break the event thread
        log.debug("Could not read the end-file reason", exc_info=True)
        return "UNKNOWN"


def set_prop(player, name, value):
    """Set an mpv property; returns False (and logs) instead of raising."""
    if player is None:
        return False
    try:
        player[name] = value
        return True
    except Exception:          # noqa: BLE001 - mpv raises its own error types
        log.debug("mpv property %s=%r was refused", name, value, exc_info=True)
        return False


# 8.5.0: simple sound presets for laptop speakers and headphones (FFmpeg filters inside mpv; nothing is
# downloaded). Each one lowers the level a little where it lifts something, so it does not clip.
SOUND_PRESET_FILTERS = {
    "off": "",
    "bass": "lavfi=[bass=g=5:f=110,volume=-3dB]",
    "voice": "lavfi=[highpass=f=100,equalizer=f=3000:t=q:w=1.2:g=4,volume=-2dB]",
    "night": "lavfi=[acompressor=threshold=0.125:ratio=4:attack=20:release=300:makeup=2]",
}


def audio_filter_chain(normalize, preset="off", exclusive=False):
    """mpv's audio filter list: the sound preset (never with Exclusive audio, which is bit-perfect), then
    the volume normaliser when it is on. "" = no filter."""
    parts = []
    if not exclusive and SOUND_PRESET_FILTERS.get(preset):
        parts.append(SOUND_PRESET_FILTERS[preset])
    if normalize:
        parts.append(NORMALIZE_FILTER)
    return ",".join(parts)


def set_audio_filter(player, normalize, preset="off", exclusive=False):
    """Set the volume normaliser and the sound preset while playing."""
    if player is None:
        return False
    try:
        player.command("af", "set", audio_filter_chain(normalize, preset, exclusive))
        return True
    except Exception:          # noqa: BLE001
        log.warning("Could not change the audio filter", exc_info=True)
        return False

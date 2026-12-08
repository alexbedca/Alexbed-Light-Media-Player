"""Picture: upscaling, deband, sharpening (FSRCNNX and user shaders) and the picture menu, part of the main window. 8.7.0: moved out of ui.py unchanged."""
import os

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices

from .logic import PICTURE_PROPERTIES, picture_step, picture_text
from .logsetup import log
from .media import is_audio_path
from .paths import app_dir, get_resource_path
from .player import (
    BUILTIN_SHADER,
    BUILTIN_SHADER_DIR,
    SHADER_FOLDER,
    apply_user_shaders,
    deband_value,
    drop_watch_step,
    enhance_shaders,
    find_user_shaders,
    set_prop,
    upscaling_properties,
)
from .settings import update_settings


class PictureMixin:
    """Part of MediaWindow (almp/ui.py); uses the window's own fields."""

    def set_upscaling(self, level):
        """Settings > Video upscaling: Standard / Sharp / High quality (mpv's built-in scalers only)."""
        level = level if level in ("standard", "sharp", "high") else "standard"
        self.settings["upscaling"] = level
        update_settings(upscaling=level)
        self._apply_upscaling(level)

    def _apply_upscaling(self, level):
        for k, v in upscaling_properties(level, self._scaler_defaults).items():
            set_prop(self.player, k, v)
        self._deband_for = None                  # the Deband setting is applied again on the next tick

    def set_deband(self, on):
        """Settings > Playback > Deband (8.6.0): smooths stripes in dark scenes and gradients. Off by default."""
        self.settings["deband"] = bool(on)
        update_settings(deband=bool(on))
        self._deband_blocked = False
        self._deband_for = None
        used = self._update_deband()
        if self.settings["upscaling"] == "high":
            self._status('Deband is always on with "High quality" upscaling.')
        else:
            self._status("Deband is on (turns itself off for a video when frames drop)." if on
                         else "Deband is off.")
        return used

    def _update_deband(self):
        """Set mpv's deband for the video that is playing, once per file, and start the dropped-frame watch
        when the Deband setting (not "High quality" upscaling) switched it on."""
        path = self.current_path
        if not self.player:
            return None
        value = deband_value(self.settings["deband"], self.settings["upscaling"], self._deband_blocked)
        set_prop(self.player, "deband", value)
        self._deband_for = path
        self._deband_watch = None
        if value and self.settings["upscaling"] != "high" and path and not is_audio_path(path):
            try:
                self._deband_watch = (float(self.player.time_pos or 0), int(self.player.frame_drop_count or 0),
                                      False)
            except Exception:          # noqa: BLE001
                self._deband_watch = None
        return value

    def _check_deband_speed(self):
        """Deband on and the graphics card drops frames: off for the rest of this file (the next file tries again)."""
        try:
            pos, drops, fps = self.player.time_pos, self.player.frame_drop_count, self.player.container_fps
        except Exception:          # noqa: BLE001
            return
        if pos is None or drops is None:
            return
        self._deband_watch, result = drop_watch_step(self._deband_watch, pos, drops, fps)
        if result and result[2]:
            dropped, secs = result[0], result[1]
            self._deband_blocked = True
            set_prop(self.player, "deband", False)
            log.warning("Deband turned off for this video: %d frames dropped in %.0f s", dropped, secs)
            self._status(f"Deband turned off for this video: the graphics card could not keep up ({dropped} "
                         "frames dropped).", announce=True)

    def user_shader_folder(self):
        """The "shaders" folder next to ALMP.exe (next to main.py when run from source)."""
        return os.path.join(app_dir(), SHADER_FOLDER)

    def builtin_shader_path(self):
        """FSRCNNX, included with ALMP (shaders-builtin next to ALMP.exe / main.py)."""
        return get_resource_path(os.path.join(BUILTIN_SHADER_DIR, BUILTIN_SHADER))

    def set_enhance(self, mode):
        """Settings > Playback > Picture sharpening: auto / own / off. Returns the files now in use
        (None while mpv does not know the video's size yet)."""
        mode = mode if mode in ("auto", "own", "off") else "auto"
        self.settings["enhance"] = mode
        update_settings(enhance=mode)
        self._enhance_paused = self._enhance_blocked = False
        self._enhance_for = None
        if mode == "off":
            self._set_shaders([])
            self._status("Picture sharpening is off.")
            return []
        return self._update_enhance(announce=True)

    def toggle_enhance(self):
        """E: picture sharpening off for now / on again, to compare (not saved)."""
        if self.settings["enhance"] == "off":
            self._status("Picture sharpening is off in Settings (Playback > Picture sharpening).", announce=True)
            return None
        # After ALMP turned it off itself (too many dropped frames), E means "try again".
        self._enhance_paused = False if self._enhance_blocked else not self._enhance_paused
        self._enhance_blocked = False
        self._enhance_for = None
        if self._enhance_paused:
            self._set_shaders([])
            self._enhance_watch = None
            self._status("Picture sharpening is off for now. Press E to turn it on again.", announce=True)
            return []
        used = self._update_enhance(announce=True)
        if used is None:
            self._status("Picture sharpening is on again (for low-quality videos).", announce=True)
        return used

    def _set_shaders(self, paths):
        """Tell mpv only when the list of shader files changes."""
        paths = list(paths)
        if paths != self._shaders_loaded and apply_user_shaders(self.player, paths):
            self._shaders_loaded = paths
            if paths:
                log.info("Shaders in use: %s", ", ".join(os.path.basename(p) for p in paths))

    def _update_enhance(self, announce=False):
        """Decide the sharpening once per video, as soon as mpv knows how many lines it has:
        720p or less gets the shader (built-in or the user's), HD videos get none."""
        path = self.current_path
        if not self.player or not path or is_audio_path(path):
            return []
        try:
            height = getattr(self.player, "height", None)
        except Exception:          # noqa: BLE001 - mpv between files
            height = None
        if not height:
            return None                         # not known yet: the next tick tries again
        mode = self.settings["enhance"]
        if self._enhance_paused or self._enhance_blocked:
            mode = "off"
        own = find_user_shaders(self.user_shader_folder()) if mode == "own" else []
        paths = enhance_shaders(mode, height, self.builtin_shader_path(), own)
        self._set_shaders(paths)
        self._enhance_for = path
        self._enhance_watch = None
        if paths:
            try:
                self._enhance_watch = (float(self.player.time_pos or 0), int(self.player.frame_drop_count or 0),
                                       False)
            except Exception:          # noqa: BLE001
                self._enhance_watch = None
        if announce and mode != "off":
            if paths:
                what = "FSRCNNX" if mode == "auto" else f"{len(paths)} shader file(s) of your own"
                self._status(f"Picture sharpening is on for this {height}p video ({what}). E turns it off.",
                             announce=True)
            elif height > 720:
                self._status(f"Picture sharpening is not needed: this video is {height}p (HD).", announce=True)
            elif mode == "own":
                self._status("No shader files (.glsl) in the shaders folder yet; nothing was loaded.")
            else:
                self._status("The built-in shader is missing from the ALMP folder; nothing was loaded.")
        return paths

    def _check_enhance_speed(self):
        """While a shader is in use: if the graphics card drops more than 5% of the frames in 6 seconds
        of playback, turn the sharpening off for the rest of this run. The count starts only after the
        first 1.5 s of playback: mpv prepares the shader then (about 3 s the first time, a one-off
        burst of dropped frames that is not a sign of a slow graphics card)."""
        try:
            pos = self.player.time_pos
            drops = self.player.frame_drop_count
            fps = self.player.container_fps
        except Exception:          # noqa: BLE001
            return
        if pos is None or drops is None:
            return
        self._enhance_watch, result = drop_watch_step(self._enhance_watch, pos, drops, fps)
        if result is None:
            return
        dropped, secs, too_many = result
        if too_many:
            self._enhance_blocked = True
            self._set_shaders([])
            log.warning("Picture sharpening turned off: %d frames dropped in %.0f s", dropped, secs)
            self._status(f"Picture sharpening turned off: the graphics card could not keep up ({dropped} "
                         "frames dropped). Press E to try again.", announce=True)

    def open_user_shader_folder(self):
        """Create the shaders folder if needed (only on this click) and open it in Explorer."""
        folder = self.user_shader_folder()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            log.warning("Could not create %s", folder, exc_info=True)
            self._status("The shaders folder cannot be created here (the ALMP folder is read-only).")
            return False
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        return True

    def _fill_picture_menu(self, menu):
        """8.6.0: brightness, contrast and gamma in small steps, with Reset. Only for this file."""
        names = {"brightness": ("Brighter", "Darker"), "contrast": ("More contrast", "Less contrast"),
                 "gamma": ("Gamma up (lighter midtones)", "Gamma down (darker midtones)")}
        for i, prop in enumerate(PICTURE_PROPERTIES):
            if i:
                menu.addSeparator()
            up, down = names[prop]
            value = self._picture.get(prop, 0)
            now = f"  (now {value:+d})" if value else ""
            menu.addAction(up + now, lambda checked=False, p=prop: self.step_picture(p, 1))
            menu.addAction(down, lambda checked=False, p=prop: self.step_picture(p, -1))
        menu.addSeparator()
        reset = menu.addAction("Reset picture", lambda: self._reset_picture())
        reset.setEnabled(any(self._picture.values()))

    def step_picture(self, prop, delta):
        """One small step of brightness / contrast / gamma for the video that is playing."""
        if prop not in self._picture:
            return None
        value = picture_step(self._picture[prop], delta)
        if set_prop(self.player, prop, value):
            self._picture[prop] = value
        self._status(picture_text(self._picture), announce=True)
        return self._picture[prop]

    def _reset_picture(self, announce=True):
        """Back to the picture as it is in the file (menu Reset, and every new file)."""
        changed = [p for p, v in self._picture.items() if v]
        for prop in changed:
            set_prop(self.player, prop, 0)
            self._picture[prop] = 0
        if announce:
            self._status(picture_text(self._picture), announce=True)

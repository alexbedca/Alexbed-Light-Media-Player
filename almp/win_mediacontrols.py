"""Windows media controls (SMTC) and the Linux desktop's media panel (MPRIS), part of the main window. 8.7.0: moved out of ui.py unchanged."""
import sys

from PyQt6.QtCore import QUrl

from .logsetup import log
from .media import display_title, is_audio_path, source_file
from .mpris import LinuxMediaControls
from .paths import get_app_icon_path
from .settings import update_settings
from .smtc import WindowsMediaControls, previous_start_crashed


class MediaControlsMixin:
    """Part of MediaWindow (almp/ui.py); uses the window's own fields."""

    def _start_media_controls(self):
        linux = sys.platform.startswith("linux")
        if self._closing or not (sys.platform == "win32" or linux):
            self._media_controls_note = "Media keys work while ALMP is the active window."
            return
        if not linux and previous_start_crashed():
            log.warning("The Windows media controls did not finish starting last time; switched off")
            self.settings["media_controls"] = False
            update_settings(media_controls=False)
            self._media_controls_note = ("Switched off because they did not start correctly last time. "
                                         "You can try switching them on again.")
        if not self.settings["media_controls"]:
            if not self._media_controls_note:
                self._media_controls_note = "Off: media keys work while ALMP is the active window."
            return
        if linux:
            mc = LinuxMediaControls(self, volume_get=self._mpris_volume, volume_set=self._set_mpris_volume,
                                    position_get=self._mpris_position)
            mc.raise_requested.connect(self._bring_to_front)
            on_note = "On: media keys and the desktop's media controls (MPRIS) control ALMP."
        else:
            mc = WindowsMediaControls(self)
            on_note = "On: media keys and the Windows volume pop-up control ALMP."
        if mc.start(int(self.winId())):
            mc.command.connect(lambda c: self.media_command(c, "smtc"))
            self.media_controls = mc
            self._media_controls_note = on_note
            self._update_media_controls()
            if self.current_path:
                mc.set_status("playing" if self._is_playing() else "paused")
        else:
            self._media_controls_note = ("Not available on this PC: media keys work while ALMP is the "
                                         "active window (details in almp.log).")

    def _mpris_volume(self):
        return self.volume_slider.value() / 100.0

    def _set_mpris_volume(self, value):
        self.volume_slider.setValue(round(min(value, self.volume_slider.maximum() / 100.0) * 100))

    def _mpris_position(self):
        return (getattr(self.player, "time_pos", 0) or 0) if self.player and self.current_path else 0

    def media_controls_status_text(self):
        return self._media_controls_note or "Media keys work while ALMP is the active window."

    def set_media_controls(self, on):
        self.settings["media_controls"] = bool(on)
        update_settings(media_controls=bool(on))
        if on and self.media_controls is None:
            self._media_controls_note = ""
            self._start_media_controls()
        elif not on and self.media_controls is not None:
            self.media_controls.stop()
            self.media_controls = None
            self._media_controls_note = "Off: media keys work while ALMP is the active window."
        self._status("Media keys in the background: " + ("on." if on and self.media_controls else "off."))

    def _update_media_controls(self):
        """Track name for the Windows media controls (Play/Pause state is set by _set_play_ui)."""
        mc = self.media_controls
        if mc is None:
            return
        path = self.current_path
        if not path or not self.player:
            mc.set_status("stopped")
            mc.clear_track()
            return
        audio = is_audio_path(path)
        if isinstance(mc, LinuxMediaControls):
            # Linux desktops also show artist and a picture (Cinnamon's sound applet, GNOME's panel).
            # The song's own title/artist/album tags when it has them (the file name otherwise).
            # 8.7.0: read on the worker thread; until it is there the file name and ALMP's icon are
            # shown, and _on_track_info sends the details again once they arrive.
            info = self.track_info.request(source_file(path), want_tags=True, want_cover_file=True) if audio else None
            tags = info.tags if info is not None else {}
            if info is not None and info.cover_file:
                art_url = QUrl.fromLocalFile(info.cover_file).toString()
            else:
                icon = get_app_icon_path()
                art_url = QUrl.fromLocalFile(icon).toString() if icon else None
            mc.set_track(tags.get("title") or display_title(path), video=not audio, artist=tags.get("artist"),
                         art_url=art_url, album=tags.get("album"))
        else:
            mc.set_track(display_title(path), video=not audio)

"""Sleep timer and its fade (part of the main window). 8.7.0: moved out of ui.py unchanged."""
from PyQt6.QtCore import QPoint

from .logic import SLEEP_CLOSE, SLEEP_PAUSE, extend_sleep_ms, sleep_fade_factor, sleep_minutes_left
from .logsetup import log
from .theme import accent, icon_color, make_icon
from .uiconst import ICON_PX


class SleepTimerMixin:
    """Part of MediaWindow (almp/ui.py); uses the window's own fields."""

    def _fill_sleep_menu(self, sleep_menu):
        left = self._sleep_minutes_left()
        if left:
            info = sleep_menu.addAction(f"Time left: {left} min")
            info.setEnabled(False)
            sleep_menu.addAction("+15 minutes", self.extend_sleep_timer)
            sleep_menu.addSeparator()
        elif self._sleep_end_of_track:
            info = sleep_menu.addAction("Stops at the end of this track")
            info.setEnabled(False)
            sleep_menu.addSeparator()
        off = sleep_menu.addAction("Off")
        off.setCheckable(True)
        off.setChecked(self._sleep_minutes == 0 and not self._sleep_end_of_track)
        off.triggered.connect(lambda checked=False: self.set_sleep_timer(0))
        eot = sleep_menu.addAction("At the end of this track")
        eot.setCheckable(True)
        eot.setChecked(self._sleep_end_of_track)
        eot.triggered.connect(lambda checked=False: self.set_sleep_end_of_track())
        for label, minutes in (("5 minutes", 5), ("15 minutes", 15), ("30 minutes", 30),
                               ("45 minutes", 45), ("1 hour", 60), ("1 hour 30 minutes", 90), ("2 hours", 120)):
            act = sleep_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(minutes == self._sleep_minutes)
            act.triggered.connect(lambda checked=False, m=minutes: self.set_sleep_timer(m))
        sleep_menu.addSeparator()
        for label, action in (("When time is up: Pause playback", SLEEP_PAUSE), ("When time is up: Close ALMP", SLEEP_CLOSE)):
            act = sleep_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._sleep_action == action)
            act.triggered.connect(lambda checked=False, a=action: self.set_sleep_action(a))
        fade = sleep_menu.addAction("Fade out during the last minute")
        fade.setCheckable(True)
        fade.setChecked(bool(self.settings["sleep_fade"]))
        fade.triggered.connect(lambda checked: self.set_simple_setting("sleep_fade", bool(checked)))

    def show_sleep_menu(self):
        if self._is_fullscreen:
            self._on_fs_activity()
        menu = self._new_menu()
        self._fill_sleep_menu(menu)
        b = self.sleep_button
        menu.popup(b.mapToGlobal(QPoint(0, b.height())))

    def _sleep_minutes_left(self):
        if self._sleep_minutes <= 0 or not self._sleep_timer.isActive():
            return 0
        return sleep_minutes_left(self._sleep_timer.remainingTime())

    def _update_sleep_button(self):
        on = self._sleep_minutes > 0 or self._sleep_end_of_track
        self.sleep_button.setIcon(make_icon("clock", accent(self._high_contrast) if on else icon_color(self._high_contrast), ICON_PX))
        if self._sleep_end_of_track:
            self.sleep_button.setToolTip("Sleep timer on: playback stops at the end of this track")
        elif on:
            what = "close ALMP" if self._sleep_action == SLEEP_CLOSE else "pause playback"
            self.sleep_button.setToolTip(f"Sleep timer on: will {what} in {self._sleep_minutes_left()} min")
        else:
            self.sleep_button.setToolTip("Sleep timer")
        self.sleep_button.setAccessibleName("Sleep timer, on" if on else "Sleep timer, off")

    def set_sleep_action(self, action):
        """Only changes WHAT happens; a running countdown keeps its time."""
        self._sleep_action = action
        self._update_sleep_button()
        what = "close." if action == SLEEP_CLOSE else "pause playback."
        left = self._sleep_minutes_left()
        if left:
            self._status(f"Sleep timer: in {left} min ALMP will {what}")
        else:
            self._status("When the sleep timer ends, ALMP will " + what)

    def set_sleep_timer(self, minutes):
        self._sleep_minutes = minutes
        self._sleep_end_of_track = False
        self._sleep_timer.stop()
        self._sleep_tip_timer.stop()
        self._stop_fade()
        if minutes > 0:
            self._sleep_timer.start(minutes * 60 * 1000)
            self._sleep_tip_timer.start()
            self._fade_timer.start()
            if self._sleep_action == SLEEP_CLOSE:
                self._status(f"Sleep timer set: ALMP will close in {minutes} minutes.", announce=True)
            else:
                self._status(f"Sleep timer set: playback will pause in {minutes} minutes.", announce=True)
        else:
            self._status("Sleep timer is off.", announce=True)
        self._update_sleep_button()

    def set_sleep_end_of_track(self):
        self.set_sleep_timer(0)
        self._sleep_end_of_track = True
        self._drop_prefetch()
        self._update_sleep_button()
        self._status("Sleep timer: playback stops at the end of this track.", announce=True)

    def extend_sleep_timer(self):
        if not self._sleep_timer.isActive():
            return
        new_ms = extend_sleep_ms(self._sleep_timer.remainingTime(), 15)
        self._sleep_timer.start(new_ms)
        self._sleep_minutes = max(1, new_ms // 60000)
        self._stop_fade()
        self._fade_timer.start()
        self._update_sleep_button()
        self._status(f"Sleep timer: {self._sleep_minutes_left()} min left.")

    def _apply_sleep_fade(self):
        if not self._sleep_timer.isActive() or not self.player:
            self._fade_timer.stop()
            return
        if not self.settings["sleep_fade"]:
            return
        factor = sleep_fade_factor(self._sleep_timer.remainingTime())
        if factor < 1.0:
            try:
                self.player.volume = self.volume_slider.value() * factor
            except Exception:          # noqa: BLE001
                log.debug("Fade step failed", exc_info=True)

    def _stop_fade(self):
        self._fade_timer.stop()
        self.change_volume()                    # back to the slider's volume

    def _sleep_timer_fired(self):
        self._sleep_minutes = 0
        self._sleep_tip_timer.stop()
        self._fade_timer.stop()
        self._update_sleep_button()
        if self._sleep_action == SLEEP_CLOSE:
            self.close()
            return
        self._set_mpv_pause(True)
        self._set_play_ui(False)
        self.change_volume()
        self._status("Sleep timer: playback paused.", announce=True)
        self._update_media_controls()

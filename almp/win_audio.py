"""Sound output: presets, normalizing, gapless, ReplayGain, volume boost and Exclusive audio with its fallback, part of the main window. 8.7.0: moved out of ui.py unchanged."""
import sys
import time

from PyQt6.QtCore import QTimer

from .logsetup import log
from .player import (
    BOOST_MAX_VOLUME,
    NORMAL_MAX_VOLUME,
    SOUND_PRESET_FILTERS,
    START_STUCK_SECONDS,
    audio_fallback_step,
    audio_output_failed,
    exclusive_audio_options,
    exclusive_devices,
    gapless_options,
    replaygain_mode,
    set_audio_filter,
    set_prop,
)
from .settings import update_settings
from .uiconst import EXCLUSIVE_AUDIO_SUPPORTED


class AudioOutputMixin:
    """Part of MediaWindow (almp/ui.py); uses the window's own fields."""

    def set_volume_boost(self, on):
        self.settings["volume_boost"] = bool(on)
        update_settings(volume_boost=bool(on))
        top = BOOST_MAX_VOLUME if on else NORMAL_MAX_VOLUME
        set_prop(self.player, "volume-max", top)
        self.volume_slider.setMaximum(top)
        self._status("Volume can now go up to 150%." if on else "Volume goes up to 100%.")

    def _apply_audio_filter(self):
        """Volume normaliser + sound preset (8.5.0). The preset is left out while Exclusive audio is on."""
        s = self.settings
        return set_audio_filter(self.player, s["normalize_volume"], s.get("sound_preset", "off"),
                                s["audio_exclusive"])

    def set_sound_preset(self, preset):
        """Settings > Sound preset: off / bass / voice / night (remembered)."""
        preset = preset if preset in SOUND_PRESET_FILTERS else "off"
        self.settings["sound_preset"] = preset
        update_settings(sound_preset=preset)
        ok = self._apply_audio_filter()
        if preset == "off":
            self._status("Sound preset: off (sound as it is).")
        elif self.settings["audio_exclusive"]:
            self._status("Sound preset saved; it works when Exclusive audio (bit-perfect) is off.")
        else:
            self._status("Sound preset is on." if ok else
                         "The sound preset could not be started (details in almp.log).")

    def set_normalize_volume(self, on):
        self.settings["normalize_volume"] = bool(on)
        update_settings(normalize_volume=bool(on))
        ok = self._apply_audio_filter()
        if on:
            self._status("Loud and quiet parts are evened out." if ok else
                         "The volume normaliser could not be started (details in almp.log).")
        else:
            self._status("Volume normaliser is off.")

    def set_gapless(self, on):
        """Settings > Gapless playback (default off)."""
        self.settings["gapless"] = bool(on)
        update_settings(gapless=bool(on))
        for k, v in gapless_options(on).items():
            set_prop(self.player, k.replace("_", "-"), v)
        if on and self.current_path and self.player and not self.player.idle_active:
            self._prefetch_next()
        elif not on:
            self._drop_prefetch()
        self._status("Gapless playback is on: the next track is read ahead." if on else "Gapless playback is off.")

    def set_audio_exclusive(self, on):
        """Settings > Exclusive audio (default off, remembered). Windows: WASAPI exclusive mode. Linux:
        straight to the chosen device, or PipeWire's exclusive mode when no device is chosen."""
        self.settings["audio_exclusive"] = bool(on)
        update_settings(audio_exclusive=bool(on))
        self._exclusive_fallback = False
        self._audio_fallback_stage = 0
        self._audio_fallback_confirm = False
        if self.settings.get("sound_preset", "off") != "off":
            self._apply_audio_filter()                  # bit-perfect: the preset is left out (8.5.0)
        if sys.platform == "win32":
            changed = set_prop(self.player, "audio-exclusive", bool(on))
        else:
            changed = self._apply_exclusive_options()
        if changed and self.player is not None:
            try:
                self.player.command("ao-reload")           # takes effect at once, not only at the next track
            except Exception:          # noqa: BLE001
                log.debug("ao-reload refused", exc_info=True)
        if self.current_path:
            self._apply_replaygain(self.current_path)       # Automatic ReplayGain is off when bit-perfect
        self._status("Exclusive audio is on: other programs are silent while ALMP plays." if on
                     else "Exclusive audio is off.")

    def _apply_exclusive_options(self):
        ok = True
        opts = exclusive_audio_options(self.settings["audio_exclusive"],
                                       self.settings.get("audio_exclusive_device", ""), sys.platform)
        for key, value in opts.items():
            ok = set_prop(self.player, key.replace("_", "-"), value) and ok
        return ok

    # Linux: which device "Exclusive audio" uses ("" = through PipeWire, exclusive)
    def exclusive_device_choices(self):
        """[(name, description)] of the direct devices mpv sees now (Settings > Exclusive audio > Output)."""
        try:
            return exclusive_devices(getattr(self.player, "audio_device_list", None) or [])
        except Exception:          # noqa: BLE001
            return []

    def set_exclusive_device(self, name):
        name = name if isinstance(name, str) and name.startswith("alsa/") else ""
        self.settings["audio_exclusive_device"] = name
        update_settings(audio_exclusive_device=name)
        self._exclusive_fallback = False
        self._audio_fallback_stage = 0
        self._audio_fallback_confirm = False
        if self.settings["audio_exclusive"] and self.player is not None and self._apply_exclusive_options():
            try:
                self.player.command("ao-reload")
            except Exception:          # noqa: BLE001
                log.debug("ao-reload refused", exc_info=True)

    def _mpv_log(self, level, component, message):
        """mpv's error messages (Linux; mpv thread). Only the "no sound device" one is acted on."""
        if "audio device" in str(message) and "no sound" in str(message):
            self._bridge.audio_device_failed.emit()

    def _check_exclusive_output(self, never_started=False):
        """Exclusive audio could not open its output (Linux). Step down one level and play the track again:
        Direct device -> PipeWire (exclusive) -> PipeWire shared (normal sound). Exclusive also fails when
        another program is already playing through PipeWire (found 2026-11-26: the fallback asked for
        exclusive again and the track sat at 0:00), so the last step is always the normal shared output.
        The "it works" message only appears once the clock really runs (_confirm_audio_fallback)."""
        if (not sys.platform.startswith("linux") or not self.settings["audio_exclusive"]
                or self.player is None):
            return
        stage = self._audio_fallback_stage
        if never_started and stage < 1:
            stage = 1              # a file stuck before its first picture: straight to normal shared sound
        step = audio_fallback_step(stage, self.settings.get("audio_exclusive_device", ""))
        if step is None:
            log.warning("Exclusive audio: no output could be opened, also not the normal one")
            self._status("ALMP could not open any sound output. Check the system sound settings, or turn "
                         "off Exclusive audio in Settings > Music.", announce=True)
            return
        self._audio_fallback_stage, options, label = step
        self._exclusive_fallback = True
        log.warning("Exclusive audio: output could not be opened; trying %s", label)
        for key, value in options.items():
            set_prop(self.player, key.replace("_", "-"), value)
        if never_started and self.current_path and 0 <= self.current_index < len(self.store):
            # Switching the output in place does not free a file that never started (Linux VM and Media PC,
            # 8.5.0 test: still at 00:00 afterwards). Open the same file again with the new output.
            QTimer.singleShot(0, lambda i=self.current_index: self.play_index(i))
        else:
            try:
                self.player.command("ao-reload")
                set_prop(self.player, "aid", "auto")          # a video went on without sound: give it back
            except Exception:          # noqa: BLE001
                log.debug("ao-reload refused", exc_info=True)
            # A music file ends at once without a sound device: play the same track again, do not skip it.
            self._audio_fallback_replay = self.current_path
        self._audio_fallback_label = label
        self._audio_fallback_confirm = True
        self._output_watch.reset()
        self._status(f"The chosen sound output is busy or cannot play this file: trying {label}…",
                     announce=True)

    def _confirm_audio_fallback(self, current_time):
        """Called from the position timer: say the fallback works only once the clock really moves."""
        if self._audio_fallback_confirm and current_time > 0.5:
            self._audio_fallback_confirm = False
            self._status(f"Sound now plays through {self._audio_fallback_label} (for this session). "
                         "Settings > Music > Exclusive audio sets it back.", announce=True)

    def _check_stall(self, current_time):
        """Linux safety net for Exclusive audio: the clock stands still, there is no sound output, or the
        clock runs at the wrong speed (see OutputWatch). Treat it like an output that could not be opened."""
        watch = self._output_watch
        if not sys.platform.startswith("linux") or not self.settings["audio_exclusive"] or not self.player:
            watch.reset()
            self._start_stuck_since = None
            return
        # A file that never STARTS (found on the Media PC, 8.5.0 test: another program played, mpv waited at
        # 00:00 before the first picture with "seeking"/loading set, so the check below never ran). Only
        # needs: not paused by the user, a file loaded, clock still at 0 for START_STUCK_SECONDS.
        try:
            waiting = not self.player.pause and not self.player.idle_active and (current_time or 0) < 0.05
        except Exception:          # noqa: BLE001
            waiting = False
        now = time.monotonic()
        if not waiting:
            self._start_stuck_since = None
        elif self._start_stuck_since is None:
            self._start_stuck_since = now
        elif now - self._start_stuck_since >= START_STUCK_SECONDS:
            self._start_stuck_since = None
            log.warning("Exclusive audio output not working (did not start) after %d s", START_STUCK_SECONDS)
            self._check_exclusive_output(never_started=True)
            return
        try:
            p = self.player
            moving_possible = not (p.pause or p.idle_active or p.seeking or p.paused_for_cache)
            speed = float(getattr(p, "speed", 1.0) or 1.0)
            ao = bool(getattr(p, "current_ao", None)) if moving_possible else True
            has_audio = True if ao else audio_output_failed(p)     # track list only read when needed
        except Exception:          # noqa: BLE001 - mpv between files
            moving_possible = False
        if not moving_possible:
            watch.reset()
            return
        reason = watch.feed(time.monotonic(), current_time, speed, ao, has_audio)
        if reason:
            log.warning("Exclusive audio output not working (%s) at %.1f s", reason, current_time)
            self._check_exclusive_output()

    def set_replaygain(self, mode):
        """Settings > Music > ReplayGain: auto / track / album / off."""
        mode = mode if mode in ("auto", "track", "album", "off") else "off"
        self.settings["replaygain"] = mode
        update_settings(replaygain=mode)
        used = self._apply_replaygain(self.current_path) if self.current_path else None
        texts = {"auto": "ReplayGain is automatic: album volume for an album in order, track volume otherwise.",
                 "track": "ReplayGain uses the track volume.", "album": "ReplayGain uses the album volume.",
                 "off": "ReplayGain is off."}
        self._status(texts[mode])
        return used

    def _apply_replaygain(self, path):
        """Set mpv's ReplayGain for `path` (from its place in the list); returns no / track / album."""
        paths = self.store.paths
        i = self.current_index
        neighbours = []
        if 0 <= i < len(paths) and paths[i] == path:
            neighbours = [paths[i - 1] if i > 0 else None, paths[i + 1] if i + 1 < len(paths) else None]
        mode = replaygain_mode(self.settings["replaygain"], path, neighbours, self.shuffle_enabled,
                               self.settings["audio_exclusive"] and EXCLUSIVE_AUDIO_SUPPORTED)
        set_prop(self.player, "replaygain", mode)
        return mode

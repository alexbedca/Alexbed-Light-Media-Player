"""ALMP 8.5.0: A-B repeat, chapters (keys and seek-bar marks)."""
import pytest
from test_v824_features import qapp, qt, win  # noqa: F401  (shared window fixtures)

from almp.logic import ab_loop_next, chapter_marks, chapter_target, chapter_times

# ------------------------------------------------------------------ pure logic

def test_ab_loop_sets_start_then_end_then_stops():
    a, b, msg = ab_loop_next(None, None, 10.0)
    assert (a, b) == (10.0, None) and "start set" in msg
    a, b, msg = ab_loop_next(a, b, 25.0)
    assert (a, b) == (10.0, 25.0) and "repeat on" in msg.lower()
    a, b, msg = ab_loop_next(a, b, 30.0)
    assert (a, b) == (None, None) and "off" in msg


def test_ab_loop_end_before_start_sets_the_start_again():
    a, b, msg = ab_loop_next(20.0, None, 5.0)
    assert (a, b) == (5.0, None) and "after the start" in msg


def test_chapter_times_and_targets():
    times = chapter_times([{"time": 600.0, "title": "B"}, {"time": 0.0}, {"title": "no time"}, {"time": "x"}])
    assert times == [0.0, 600.0]
    assert chapter_target(times, 10.0, 1) == 600.0
    assert chapter_target(times, 700.0, 1) is None                 # no next chapter
    assert chapter_target(times, 700.0, -1) == 600.0               # start of this chapter
    assert chapter_target(times, 601.0, -1) == 0.0                 # just started: the one before
    assert chapter_target(times, 1.0, -1) == 0.0                   # first chapter: its start
    assert chapter_target([], 5.0, 1) is None


def test_chapter_marks_leave_out_the_start():
    assert chapter_marks([0.0, 50.0, 150.0], 200.0) == [0.25, 0.75]
    assert chapter_marks([10.0], 0) == []


# ------------------------------------------------------------------ the window (real Qt, fake mpv)

def _playing(win, monkeypatch, pos=12.0, chapters=None):  # noqa: F811
    win.player.idle_active = False
    win.player.time_pos = pos
    win.player.duration = 200
    win.player.chapter_list = chapters or []
    seeks = []
    monkeypatch.setattr(win.player, "seek", lambda *a, **k: seeks.append((a, k)))
    monkeypatch.setattr(type(win), "current_path", property(lambda self: "/v/film.mkv"))
    return seeks


@qt
def test_key_b_sets_and_clears_the_repeat(win, monkeypatch):  # noqa: F811
    _playing(win, monkeypatch, pos=12.0)
    win._duration_for_marks = 200
    win.toggle_ab_loop()
    assert win.player.props["ab-loop-a"] == 12.0 and win.player.props["ab-loop-b"] == "no"
    win.player.time_pos = 40.0
    win.toggle_ab_loop()
    assert win.player.props["ab-loop-b"] == 40.0 and "repeat on" in win.status_label.text().lower()
    assert win.progress_slider._ab == (12.0 / 200, 40.0 / 200)       # amber marks on the seek bar
    win.toggle_ab_loop()
    assert win.player.props["ab-loop-a"] == "no" and win.progress_slider._ab == (None, None)


@qt
def test_chapters_keys_and_marks(win, monkeypatch):  # noqa: F811
    seeks = _playing(win, monkeypatch, pos=12.0, chapters=[{"time": 0.0}, {"time": 50.0}, {"time": 150.0}])
    win._update_chapters(200)
    assert win.progress_slider._marks == (0.25, 0.75)
    win.chapter_step(1)
    assert seeks[-1][0] == (50.0,) and "Chapter 2 of 3" in win.status_label.text()
    win.player.chapter_list = []
    win._update_chapters(200)
    win.chapter_step(1)
    assert "no chapters" in win.status_label.text() and win.progress_slider._marks == ()


@qt
def test_ctrl_arrows_go_to_chapters(win, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    steps = []
    monkeypatch.setattr(win, "chapter_step", lambda d: steps.append(d))
    win.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier))
    win.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier))
    assert steps == [1, -1]


@pytest.mark.parametrize("pos", [0.0, 199.0])
def test_marks_never_outside_the_bar(pos):
    assert all(0 < f < 1 for f in chapter_marks([0.0, pos, 200.0, 250.0], 200.0))


# ------------------------------------------------------------------ sound presets

def test_sound_preset_chain_and_exclusive():
    from almp.player import NORMALIZE_FILTER, SOUND_PRESET_FILTERS, audio_filter_chain
    assert audio_filter_chain(False, "off") == ""
    assert audio_filter_chain(False, "bass") == SOUND_PRESET_FILTERS["bass"]
    assert audio_filter_chain(True, "voice") == SOUND_PRESET_FILTERS["voice"] + "," + NORMALIZE_FILTER
    assert audio_filter_chain(False, "night", exclusive=True) == ""          # bit-perfect stays untouched
    assert audio_filter_chain(True, "night", exclusive=True) == NORMALIZE_FILTER
    assert audio_filter_chain(False, "unknown") == ""


def test_sound_preset_setting_is_checked():
    from almp.settings import DEFAULTS, effective_settings
    assert DEFAULTS["sound_preset"] == "off" and DEFAULTS["restore_playlist"] is False
    assert effective_settings({"sound_preset": "bass"})["sound_preset"] == "bass"
    assert effective_settings({"sound_preset": "loud!"})["sound_preset"] == "off"


@qt
def test_sound_preset_in_the_window(win, monkeypatch):  # noqa: F811
    from almp import ui
    monkeypatch.setattr(ui, "update_settings", lambda **k: True)
    win.settings["audio_exclusive"] = False
    win.set_sound_preset("bass")
    assert ("af", "set", "lavfi=[bass=g=5:f=110,volume=-3dB]") in win.player.commands
    win.settings["audio_exclusive"] = True
    win.set_sound_preset("night")
    assert win.player.commands[-1] == ("af", "set", "") and "Exclusive audio" in win.status_label.text()


# ------------------------------------------------------------------ restore last playlist (opt-in)

def test_last_playlist_save_and_forget(tmp_path):
    from almp.media import read_playlist_file
    from almp.settings import forget_last_playlist, last_playlist_path, save_last_playlist
    a, b = tmp_path / "a.mp3", tmp_path / "b é.flac"
    a.write_bytes(b"x")
    b.write_bytes(b"x")
    assert save_last_playlist([str(a), str(b)], tmp_path)
    assert read_playlist_file(str(last_playlist_path(tmp_path))) == [str(a), str(b)]   # same reader as .m3u
    assert forget_last_playlist(tmp_path) and not last_playlist_path(tmp_path).exists()
    assert forget_last_playlist(tmp_path) is False


@qt
def test_restore_is_opt_in_and_never_plays(win, monkeypatch, tmp_path):  # noqa: F811
    from almp import settings, ui
    monkeypatch.setattr(settings, "SETTINGS_DIR", tmp_path)
    f = tmp_path / "song.mp3"
    f.write_bytes(b"x")
    settings.save_last_playlist([str(f)], tmp_path)
    scans = []
    monkeypatch.setattr(win, "scan_targets", lambda t, external=False: scans.append((t, external)))
    win.settings["restore_playlist"] = False
    assert win.restore_last_playlist() is False and scans == []               # off: start clean
    win.settings["restore_playlist"] = True
    assert win.restore_last_playlist() is True
    assert scans == [([str(tmp_path / "last-playlist.m3u8")], False)]       # added, not played
    monkeypatch.setattr(ui, "update_settings", lambda **k: True)
    win.set_restore_playlist(False)                                         # off again: the file is deleted
    assert not (tmp_path / "last-playlist.m3u8").exists()


@qt
def test_close_saves_the_list_only_when_on(win, monkeypatch, tmp_path):  # noqa: F811
    from almp import settings
    monkeypatch.setattr(settings, "SETTINGS_DIR", tmp_path)
    monkeypatch.setattr(win, "store", type("S", (), {"paths": ["/m/a.mp3"], "__len__": lambda s: 1})())
    win.settings["restore_playlist"] = False
    win._save_last_playlist()
    assert not (tmp_path / "last-playlist.m3u8").exists()
    win.settings["restore_playlist"] = True
    win._save_last_playlist()
    assert (tmp_path / "last-playlist.m3u8").read_text(encoding="utf-8") == "#EXTM3U\n/m/a.mp3\n"


# ------------------------------------------------------------------ follow the Windows Contrast theme

def test_wanted_high_contrast():
    from almp.settings import DEFAULTS, wanted_high_contrast
    assert DEFAULTS["follow_system_contrast"] is True
    assert wanted_high_contrast({"high_contrast": False, "follow_system_contrast": True}, True) is True
    assert wanted_high_contrast({"high_contrast": False, "follow_system_contrast": False}, True) is False
    assert wanted_high_contrast({"high_contrast": True, "follow_system_contrast": False}, False) is True
    assert wanted_high_contrast({"high_contrast": False}, False) is False


def test_system_high_contrast_is_safe_everywhere():
    from almp import platform_win as pw
    assert pw.system_high_contrast() in (True, False)                         # real call on Windows


@qt
def test_follow_contrast_switch_is_never_saved_as_the_users_choice(win, monkeypatch):  # noqa: F811
    from almp import ui
    saved = {}
    monkeypatch.setattr(ui, "update_settings", lambda **k: saved.update(k) or True)
    monkeypatch.setattr(ui.pw, "system_high_contrast", lambda: True)
    win.settings["high_contrast"] = False
    win._high_contrast = False
    win.set_follow_system_contrast(True)
    assert win._high_contrast is True and saved["high_contrast"] is False and win.settings["high_contrast"] is False
    win.set_follow_system_contrast(False)
    assert win._high_contrast is False and saved["follow_system_contrast"] is False


# ------------------------------------------------------------------ TV-size fullscreen bar

def test_tv_bar_stylesheet_sizes():
    from almp.theme import tv_bar_stylesheet
    assert tv_bar_stylesheet(1.0) == ""
    qss = tv_bar_stylesheet(2.0)
    assert "#timeLabel, #volumeValue, #dimLabel { font-size: 26px; }" in qss        # 13 px -> 26 px
    assert "width: 32px; height: 32px; margin: -10px 0" in qss                      # slider handle


@qt
def test_fullscreen_bar_grows_and_shrinks_back(win, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QSize
    base_icon = win.play_button.iconSize()
    base_btn = win.fullscreen_button.size()
    win._apply_fs_scale(2.0)
    assert win.play_button.iconSize() == QSize(base_icon.width() * 2, base_icon.height() * 2)
    assert "26px" in win.control_panel_widget.styleSheet() and "26px" in win.right_panel.styleSheet()
    assert win.fullscreen_button.width() == base_btn.width() * 2
    win._apply_fs_scale(1.0)
    assert win.play_button.iconSize() == base_icon and win.control_panel_widget.styleSheet() == ""
    assert win.fullscreen_button.size() == base_btn


@qt
def test_tv_size_only_in_fullscreen(win, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(win, "_apply_fs_scale", lambda f: seen.append(f))
    win._is_fullscreen = False
    win.settings["large_buttons"] = "always"
    win._apply_tv_mode()
    win._is_fullscreen = True
    win.settings["large_buttons"] = "never"
    win._apply_tv_mode()
    assert seen == [1.0, 1.0]

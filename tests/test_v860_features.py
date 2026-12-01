"""ALMP 8.6.0: picture controls, deband, frame stepping, audio/subtitle sync, subtitle files, time label."""
from test_v824_features import qapp, qt, win  # noqa: F401  (shared window fixtures)

from almp.logic import PICTURE_PROPERTIES, picture_step, picture_text


def _video(win, monkeypatch, path="/v/film.mkv"):  # noqa: F811
    win.player.idle_active = False
    win.player.time_pos = 12.0
    win.player.duration = 200
    monkeypatch.setattr(type(win), "current_path", property(lambda self: path))


def _menu_texts(menu):
    out = []
    for act in menu.actions():
        out.append(act.text())
        if act.menu():
            out.extend("  " + t for t in _menu_texts(act.menu()))
    return out


# ------------------------------------------------------------------ 2. brightness / contrast / gamma

def test_picture_steps_are_small_and_stay_in_range():
    assert picture_step(0, 1) == 5
    assert picture_step(5, -1) == 0
    assert picture_step(98, 1) == 100
    assert picture_step(-100, -1) == -100
    assert picture_step(None, 1) == 5 and picture_step("x", -1) == -5


def test_picture_text():
    assert picture_text(dict.fromkeys(PICTURE_PROPERTIES, 0)) == "Picture: as the video is (reset)"
    assert picture_text({"brightness": 10, "contrast": 0, "gamma": -5}) == "Picture: brightness +10, gamma -5"


@qt
def test_picture_steps_reach_mpv_and_reset_for_the_next_file(win, monkeypatch):  # noqa: F811
    _video(win, monkeypatch)
    assert win.step_picture("brightness", 1) == 5
    win.step_picture("brightness", 1)
    win.step_picture("gamma", -1)
    assert win.player.props["brightness"] == 10 and win.player.props["gamma"] == -5
    assert "brightness +10" in win.status_label.text()
    from almp.store import make_entry
    win.model.append_entries([make_entry("/v/a.mkv"), make_entry("/v/b.mkv")])
    win.play_index(1)
    assert win.player.props["brightness"] == 0 and win.player.props["gamma"] == 0
    assert not any(win._picture.values())


@qt
def test_picture_reset_from_the_menu(win, monkeypatch):  # noqa: F811
    _video(win, monkeypatch)
    win.step_picture("contrast", -1)
    win._reset_picture()
    assert win.player.props["contrast"] == 0 and "reset" in win.status_label.text()
    assert win.step_picture("nonsense", 1) is None


@qt
def test_picture_menu_is_in_the_video_menu_for_videos_only(win, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *a: shown.append(self))
    _video(win, monkeypatch)
    win.step_picture("brightness", 1)
    win.show_video_menu(QPoint(5, 5))
    texts = _menu_texts(shown[-1])
    assert "Picture" in texts and "  Brighter  (now +5)" in texts and "  Reset picture" in texts
    _video(win, monkeypatch, "/m/song.flac")
    win.show_video_menu(QPoint(5, 5))
    assert "Picture" not in _menu_texts(shown[-1])


# ------------------------------------------------------------------ 3. deband

def test_deband_is_off_by_default_and_saved_as_a_bool():
    from almp.settings import DEFAULTS, effective_settings
    assert DEFAULTS["deband"] is False
    assert effective_settings({})["deband"] is False
    assert effective_settings({"deband": True})["deband"] is True
    assert effective_settings({"deband": "nonsense"})["deband"] is False


def test_deband_value():
    from almp.player import deband_value
    assert deband_value(False, "standard", False) is False
    assert deband_value(True, "sharp", False) is True
    assert deband_value(True, "standard", True) is False          # turned off for this file
    assert deband_value(False, "high", False) is True             # part of High quality since 8.2.4


def test_drop_watch_uses_the_sharpening_rule():
    from almp.player import drop_watch_step
    w, r = drop_watch_step((0.0, 0, False), 1.0, 40, 30)          # warm-up: the burst is ignored
    assert r is None and w == (0.0, 0, False)
    w, r = drop_watch_step(w, 1.6, 56, 30)
    assert r is None and w == (1.6, 56, True)
    w, r = drop_watch_step(w, 5.0, 60, 30)
    assert r is None and w == (1.6, 56, True)
    w, r = drop_watch_step(w, 7.7, 56 + 20, 30)                    # 20 dropped in 6.1 s at 30 fps: > 9.15
    assert w is None and r[0] == 20 and r[2] is True
    w, r = drop_watch_step((1.6, 56, True), 7.7, 56 + 5, 30)
    assert w is None and r[2] is False
    w, r = drop_watch_step((10.0, 5, True), 3.0, 9, 30)            # seek back: count again
    assert r is None and w == (3.0, 9, True)


@qt
def test_deband_setting_reaches_mpv_and_is_saved(win, monkeypatch):  # noqa: F811
    from almp import settings
    _video(win, monkeypatch)
    win.player.frame_drop_count = 0
    win.player.container_fps = 30
    assert win.set_deband(True) is True
    assert win.player.props["deband"] is True and settings.load_settings()["deband"] is True
    assert win._deband_watch == (12.0, 0, False)
    assert win.set_deband(False) is False and win.player.props["deband"] is False
    assert win._deband_watch is None and settings.load_settings()["deband"] is False


@qt
def test_deband_turns_itself_off_for_the_file_when_frames_drop(win, monkeypatch):  # noqa: F811
    _video(win, monkeypatch)
    win.player.frame_drop_count = 0
    win.player.container_fps = 30
    win.set_deband(True)
    for pos, drops in ((14.0, 3), (20.5, 40)):
        win.player.time_pos, win.player.frame_drop_count = pos, drops
        win._check_deband_speed()
    assert win._deband_blocked and win.player.props["deband"] is False
    assert "Deband turned off for this video" in win.status_label.text()
    from almp.store import make_entry
    win.model.append_entries([make_entry("/v/a.mkv"), make_entry("/v/b.mkv")])
    win.play_index(1)                                    # the next file tries again
    assert not win._deband_blocked and win._deband_for is None
    win._update_deband()
    assert win.player.props["deband"] is True


@qt
def test_deband_with_high_quality_upscaling_is_not_watched(win, monkeypatch):  # noqa: F811
    _video(win, monkeypatch)
    win.player.frame_drop_count = 0
    win.set_upscaling("high")
    win.set_deband(False)
    assert win.player.props["deband"] is True and win._deband_watch is None
    assert "High quality" in win.status_label.text()
    win.set_upscaling("standard")
    win._update_deband()
    assert win.player.props["deband"] is False


# ------------------------------------------------------------------ 4. frame by frame

@qt
def test_frame_step_keys_and_menu(win, monkeypatch, qapp):  # noqa: F811
    _video(win, monkeypatch)
    assert win.frame_step(1) is True and win.player.commands[-1] == ("frame-step",)
    assert win.frame_step(-1) is True and win.player.commands[-1] == ("frame-back-step",)
    assert "Previous frame (paused)" in win.status_label.text()
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    win.player.commands.clear()
    win.activateWindow()
    win.setFocus()
    QTest.keyClick(win, Qt.Key.Key_Period)
    QTest.keyClick(win, Qt.Key.Key_Comma)
    qapp.processEvents()
    assert win.player.commands == [("frame-step",), ("frame-back-step",)]
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *a: shown.append(self))
    win.show_video_menu(QPoint(5, 5))
    texts = _menu_texts(shown[-1])
    assert "  Next frame (.)" in texts and "  Previous frame (,)" in texts


@qt
def test_frame_step_does_nothing_for_music_or_when_idle(win, monkeypatch):  # noqa: F811
    _video(win, monkeypatch, "/m/song.flac")
    assert win.frame_step(1) is False
    win.player.idle_active = True
    assert win.frame_step(1) is False and not win.player.commands


@qt
def test_period_and_comma_still_type_in_the_search_box(win, monkeypatch, qapp):  # noqa: F811
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    _video(win, monkeypatch)
    win.activateWindow()
    win.search_edit.setFocus()
    qapp.processEvents()
    QTest.keyClicks(win.search_edit, "1.5,")
    qapp.processEvents()
    assert win.search_edit.text() == "1.5,"
    assert ("frame-step",) not in win.player.commands and ("frame-back-step",) not in win.player.commands
    QTest.keyClick(win.search_edit, Qt.Key.Key_Escape)


# ------------------------------------------------------------------ 5. audio and subtitle sync

def test_sync_steps_do_not_drift():
    from almp.logic import sync_step
    v = 0.0
    for _ in range(3):
        v = sync_step(v, 1)
    assert v == 0.3
    for _ in range(5):
        v = sync_step(v, -1)
    assert v == -0.2
    assert sync_step(-0.1, 1) == 0.0 and str(sync_step(-0.1, 1)) == "0.0"
    assert sync_step(60.0, 1) == 60.0 and sync_step("x", 1) == 0.1


def test_sync_text():
    from almp.logic import sync_text
    assert sync_text("audio", 0.3) == "Sound sync: +0.3 s (sound later)"
    assert sync_text("subtitle", -0.2) == "Subtitle sync: -0.2 s (subtitles earlier)"
    assert sync_text("audio", 0.0) == "Sound sync: 0.0 s (as in the file)"


@qt
def test_sync_reaches_mpv_shows_in_the_status_line_and_resets_per_file(win, monkeypatch):  # noqa: F811
    _video(win, monkeypatch)
    win.step_sync("audio", 1)
    win.step_sync("audio", 1)
    assert win.player.props["audio-delay"] == 0.2 and "Sound sync: +0.2 s" in win.status_label.text()
    win.step_sync("subtitle", -1)
    assert win.player.props["sub-delay"] == -0.1 and "Subtitle sync: -0.1 s" in win.status_label.text()
    win._reset_sync(kinds=("subtitle",))
    assert win.player.props["sub-delay"] == 0.0 and win.player.props["audio-delay"] == 0.2
    from almp.store import make_entry
    win.model.append_entries([make_entry("/v/a.mkv"), make_entry("/v/b.mkv")])
    win.play_index(0)
    assert win.player.props["audio-delay"] == 0.0 and win._sync == {"audio": 0.0, "subtitle": 0.0}
    assert win.step_sync("video", 1) is None


@qt
def test_sync_menu_in_the_video_menu(win, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *a: shown.append(self))
    _video(win, monkeypatch)
    win.step_sync("audio", -1)
    win.show_video_menu(QPoint(5, 5))
    texts = _menu_texts(shown[-1])
    assert "Audio and subtitle sync" in texts
    assert "  Sound later (+0.1 s)" in texts and "  Reset sound sync  (now -0.1 s)" in texts
    assert "  Subtitles earlier (-0.1 s)" in texts and "  Reset subtitle sync" in texts


# ------------------------------------------------------------------ 6. load subtitle file

def test_only_local_subtitle_files(tmp_path):
    from almp.logic import local_subtitle_file
    srt = tmp_path / "film.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nHi\n", encoding="utf-8")
    assert local_subtitle_file(str(srt))
    assert local_subtitle_file(r"\\nas\films\film.ass", isfile=lambda p: True)       # network drive: fine
    assert not local_subtitle_file("https://example.com/film.srt", isfile=lambda p: True)
    assert not local_subtitle_file("http:film.srt", isfile=lambda p: True)
    assert not local_subtitle_file("ytdl://x.vtt", isfile=lambda p: True)
    assert not local_subtitle_file(str(tmp_path / "missing.srt"))
    assert not local_subtitle_file(str(tmp_path / "notes.txt"), isfile=lambda p: True)
    assert not local_subtitle_file(None) and not local_subtitle_file("")


@qt
def test_load_subtitle_file_adds_it_and_refuses_addresses(win, monkeypatch, tmp_path):  # noqa: F811
    _video(win, monkeypatch)
    added = []
    monkeypatch.setattr(win.player, "sub_add", lambda f: added.append(f))
    srt = tmp_path / "film.vtt"
    srt.write_text("WEBVTT\n", encoding="utf-8")
    assert win.load_external_subtitle(str(srt)) is True and added == [str(srt)]
    assert "Subtitle loaded: film.vtt" in win.status_label.text()
    assert win.load_external_subtitle("https://example.com/a.srt") is False and len(added) == 1
    assert "Only subtitle files on this PC" in win.status_label.text()


@qt
def test_load_subtitle_is_in_the_video_menu(win, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *a: shown.append(self))
    _video(win, monkeypatch)
    win.show_video_menu(QPoint(5, 5))
    assert "  Load subtitle file..." in _menu_texts(shown[-1])


@qt
def test_load_subtitle_menu_item_opens_the_file_dialog(win, monkeypatch, tmp_path):  # noqa: F811
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QFileDialog, QMenu
    shown, asked, added = [], [], []
    monkeypatch.setattr(QMenu, "popup", lambda self, *a: shown.append(self))
    srt = tmp_path / "film.srt"
    srt.write_text("1\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (asked.append(a) or (str(srt), "")))
    _video(win, monkeypatch, "/v/film.mkv")
    monkeypatch.setattr(win.player, "sub_add", lambda f: added.append(f))
    win.show_video_menu(QPoint(5, 5))
    subs = [a for a in shown[-1].actions() if a.text() == "Subtitles"][0].menu()
    [a for a in subs.actions() if a.text() == "Load subtitle file..."][0].trigger()
    assert asked and asked[0][2].replace("\\", "/") == "/v" and added == [str(srt)]


# ------------------------------------------------------------------ 7. elapsed / remaining time

def test_time_text():
    from almp.logic import time_text
    assert time_text(65, 240) == "01:05 / 04:00"
    assert time_text(65, 240, "remaining") == "-02:55 / 04:00"
    assert time_text(250, 240, "remaining") == "-00:00 / 04:00"
    assert time_text(10, 7200, "remaining") == "-1:59:50 / 2:00:00"


def test_time_display_setting():
    from almp.settings import DEFAULTS, effective_settings
    assert DEFAULTS["time_display"] == "elapsed"
    assert effective_settings({})["time_display"] == "elapsed"
    assert effective_settings({"time_display": "remaining"})["time_display"] == "remaining"
    assert effective_settings({"time_display": "x"})["time_display"] == "elapsed"


@qt
def test_click_on_the_time_switches_and_is_remembered(win, monkeypatch, qapp):  # noqa: F811
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from almp import settings
    _video(win, monkeypatch)
    win.player.time_pos, win.player.duration = 65, 240
    win._poll_player_metrics()
    assert win.time_label.text() == "01:05 / 04:00"
    QTest.mouseClick(win.time_label, Qt.MouseButton.LeftButton)
    assert win.time_label.text() == "-02:55 / 04:00"
    assert settings.load_settings()["time_display"] == "remaining"
    win.player.time_pos = 70
    win._poll_player_metrics()
    assert win.time_label.text() == "-02:50 / 04:00"
    QTest.mouseClick(win.time_label, Qt.MouseButton.LeftButton)
    assert win.time_label.text() == "01:10 / 04:00" and settings.load_settings()["time_display"] == "elapsed"

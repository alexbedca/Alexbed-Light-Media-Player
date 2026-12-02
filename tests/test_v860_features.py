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


# ------------------------------------------------------------------ 8. .cue album sheets

CUE = ('PERFORMER "Band"\nTITLE "Album"\nFILE "{name}" WAVE\n  TRACK 01 AUDIO\n    TITLE "One"\n'
       '    INDEX 01 00:00:00\n  TRACK 02 AUDIO\n    TITLE "Two"\n    INDEX 01 03:10:00\n')


def _album(folder, audio="album.flac", cue="album.cue", text=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / audio).write_bytes(b"fLaC")
    (folder / cue).write_text(text if text is not None else CUE.format(name=audio), encoding="utf-8")


def test_cue_file_names():
    from almp.media import cue_file_names
    assert cue_file_names(CUE.format(name="a b.flac")) == ["a b.flac"]
    assert cue_file_names('FILE album.wav WAVE\nfile "C:\\Rips\\x.flac" WAVE') == ["album.wav", "x.flac"]
    assert cue_file_names("REM nothing") == []


def test_a_folder_with_album_flac_and_album_cue_lists_the_album_once(tmp_path):
    from almp.scanner import iter_folder
    _album(tmp_path / "Album")
    (tmp_path / "Album" / "cover.jpg").write_bytes(b"x")
    (tmp_path / "Album" / "bonus.mp3").write_bytes(b"x")
    found = [p.replace("\\", "/").rsplit("/", 1)[-1] for p in iter_folder(str(tmp_path))]
    assert found == ["album.cue", "bonus.mp3"]


def test_cue_sheets_that_do_not_fit_are_ignored(tmp_path):
    from almp.scanner import iter_folder

    def names(folder):
        return sorted(p.replace("\\", "/").rsplit("/", 1)[-1] for p in iter_folder(str(folder)))

    _album(tmp_path / "missing", text=CUE.format(name="other.flac"))          # names a file that is not there
    assert names(tmp_path / "missing") == ["album.flac"]
    two = CUE.format(name="cd1.flac") + 'FILE "cd2.flac" WAVE\n  TRACK 03 AUDIO\n    INDEX 01 00:00:00\n'
    _album(tmp_path / "multi", audio="cd1.flac", text=two)                     # several files: left alone
    (tmp_path / "multi" / "cd2.flac").write_bytes(b"x")
    assert names(tmp_path / "multi") == ["cd1.flac", "cd2.flac"]
    _album(tmp_path / "notmusic", audio="album.flac", text=CUE.format(name="album.bin"))
    (tmp_path / "notmusic" / "album.bin").write_bytes(b"x")                     # a CD image, not music
    assert names(tmp_path / "notmusic") == ["album.flac"]
    (tmp_path / "lonely").mkdir()
    (tmp_path / "lonely" / "lonely.cue").write_text("REM", encoding="utf-8")   # a cue alone: nothing listed
    assert names(tmp_path / "lonely") == []


def test_two_cue_sheets_for_one_file_list_it_once_and_case_does_not_matter(tmp_path):
    from almp.scanner import iter_folder
    _album(tmp_path, audio="Album.FLAC", cue="a.cue", text=CUE.format(name="album.flac"))
    (tmp_path / "b.cue").write_text(CUE.format(name="ALBUM.flac"), encoding="cp1252")
    found = [p.replace("\\", "/").rsplit("/", 1)[-1] for p in iter_folder(str(tmp_path))]
    assert found == ["a.cue"]


def test_a_cue_sheet_in_cp1252_is_read(tmp_path):
    from almp.media import cue_audio_file
    _album(tmp_path, audio="Caf\u00e9.flac", text="")
    (tmp_path / "album.cue").write_bytes(CUE.format(name="Caf\u00e9.flac").encode("cp1252"))
    assert cue_audio_file(str(tmp_path / "album.cue")).endswith("Caf\u00e9.flac")


def test_a_cue_opened_by_itself_is_added_and_counts_as_music(tmp_path):
    from almp.media import is_audio_path, source_file
    from almp.scanner import iter_targets
    from almp.store import KIND_AUDIO, kind_of
    _album(tmp_path)
    cue = str(tmp_path / "album.cue")
    assert list(iter_targets([cue])) == [cue]
    assert is_audio_path(cue) and kind_of(cue) == KIND_AUDIO
    assert source_file(cue) == str(tmp_path / "album.flac") and source_file("x.mp3") == "x.mp3"
    (tmp_path / "bad.cue").write_text("REM", encoding="utf-8")
    assert list(iter_targets([str(tmp_path / "bad.cue")])) == []


def test_a_cue_naming_album_wav_finds_album_flac(tmp_path):
    # Real rips: the sheet says "album.wav" (as ripped), the folder holds the FLAC. mpv opens it the same way.
    from almp.media import cue_audio_file
    _album(tmp_path, audio="album.flac", text=CUE.format(name="album.wav"))
    assert cue_audio_file(str(tmp_path / "album.cue")).endswith("album.flac")
    (tmp_path / "album.mp3").write_bytes(b"x")                   # two could fit: none is used
    assert cue_audio_file(str(tmp_path / "album.cue")) is None


# ------------------------------------------------------------------ 8.6.1: leaving fullscreen in one step

@qt
def test_leaving_fullscreen_shows_the_normal_layout_at_once(win, monkeypatch, qapp):  # noqa: F811
    # Before 8.6.1 the normal window first showed the TV-size bar (2x) across the whole width and the
    # playlist pushed aside, and only fixed that a moment later: a visible jump on a TV with a long list.
    from almp import ui
    monkeypatch.setattr(ui, "layout_first_fullscreen", lambda platform=None: True)   # the Windows order
    _video(win, monkeypatch)
    win.settings["large_buttons"] = "always"
    win.set_playlist_panel(True)
    qapp.processEvents()
    normal_play_width = win.play_button.width()
    win._toggle_fullscreen()
    qapp.processEvents()
    assert win._fs_scale > 1.0
    win._toggle_fullscreen()                     # no processEvents: this is what the first paint shows
    assert win._fs_scale == 1.0 and not win._is_fullscreen
    assert win.control_panel_widget.parent() is not win            # back in the window, not the overlay
    assert win.play_button.minimumWidth() <= normal_play_width
    assert win.play_button.width() == normal_play_width
    assert win.right_panel.isVisibleTo(win)


# ------------------------------------------------------------------ 8.6.1: TV size by the screen's real size

def test_screen_diagonal_from_the_reported_size():
    from almp.logic import screen_diagonal_inches
    assert round(screen_diagonal_inches(527, 296), 1) == 23.8           # Alexander's 24" monitors
    assert round(screen_diagonal_inches(1210, 680)) == 55                # a 55" TV
    assert screen_diagonal_inches(0, 0) is None                          # not reported
    assert screen_diagonal_inches(160, 90) is None                       # only the shape (EDID 16:9)
    assert screen_diagonal_inches(16, 9) is None
    assert screen_diagonal_inches(5000, 3000) is None                    # not believable
    assert screen_diagonal_inches("x", None) is None


def test_automatic_tv_size_keeps_desk_monitors_normal():
    from almp.logic import tv_scale
    assert tv_scale("auto", True, 1080, 23.8) == 1.0                     # 24" monitor: normal size
    assert tv_scale("auto", True, 1080, 31.5) == 1.0                     # a 32" monitor (reports ~31.5-32.2")
    assert tv_scale("auto", True, 1080, 32.2) == 1.0
    assert tv_scale("auto", True, 1080, 32.6) == 2.0                     # bigger: a TV, as in 8.5.0
    assert 1.4 < tv_scale("auto", True, 768, 40.0) < 1.5                 # the pixel rule decides how big
    assert tv_scale("auto", True, 1080, 43.0) == 2.0
    assert tv_scale("auto", True, 1080, 55.0) == 2.0
    assert tv_scale("auto", True, 1080, None) == 2.0                     # size unknown: as in 8.5.0
    assert tv_scale("auto", False, 1080, 55.0) == 1.0                    # never in a normal window
    assert tv_scale("always", True, 1080, 23.8) == 2.0                   # "Always big" still means it
    assert tv_scale("never", True, 1080, 55.0) == 1.0


def test_ultrawide_monitors_are_not_tvs():
    from almp.logic import is_ultrawide, tv_scale
    assert is_ultrawide(800, 335)            # 34" 21:9
    assert is_ultrawide(1200, 335)           # 49" 32:9
    assert not is_ultrawide(1210, 680)       # 55" 16:9 TV
    assert not is_ultrawide(527, 296) and not is_ultrawide(0, 0) and not is_ultrawide(None, 1)
    assert tv_scale("auto", True, 1440, 34.0, ultrawide=True) == 1.0
    assert tv_scale("auto", True, 1080, 55.0, ultrawide=False) == 2.0


@qt
def test_fullscreen_on_a_24_inch_monitor_keeps_normal_controls(win, monkeypatch, qapp):  # noqa: F811
    from PyQt6.QtCore import QSize
    _video(win, monkeypatch)
    screen = win.screen()
    monkeypatch.setattr(type(screen), "physicalSize", lambda self: QSize(527, 296))
    monkeypatch.setattr(type(screen), "geometry", lambda self: __import__("PyQt6.QtCore", fromlist=["QRect"]).QRect(0, 0, 1920, 1080))
    win.settings["large_buttons"] = "auto"
    win._is_fullscreen = True
    win._apply_tv_mode()
    assert win._fs_scale == 1.0
    monkeypatch.setattr(type(screen), "physicalSize", lambda self: QSize(1210, 680))    # a 55" TV
    win._apply_tv_mode()
    assert win._fs_scale == 2.0
    win._is_fullscreen = False
    win._apply_tv_mode()


# ------------------------------------------------------------------ 8.6.1: the playlist keeps its width

def test_playlist_split():
    from almp.ui import playlist_split
    assert playlist_split(1200) == [900, 300]


@qt
def test_fullscreen_round_trip_keeps_the_playlist_width_and_bar_form(win, monkeypatch, qapp):  # noqa: F811
    _video(win, monkeypatch)
    win.set_playlist_panel(True)
    win.splitter.setSizes([700, 400])                 # the user dragged it wider
    qapp.processEvents()
    before, mode = win.splitter.sizes(), win._bar_mode
    win._toggle_fullscreen()
    qapp.processEvents()
    win._toggle_fullscreen()
    qapp.processEvents()
    assert win.splitter.sizes() == before
    assert win._bar_mode == mode

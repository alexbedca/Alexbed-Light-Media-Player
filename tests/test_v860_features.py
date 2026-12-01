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

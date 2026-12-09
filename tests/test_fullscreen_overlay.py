"""Fullscreen control bar and playlist drawer (almp/fullscreen.py). 8.7.0: tests gathered here by area."""
import types

import pytest  # noqa: F401
from test_qt_window import (  # noqa: F401 - shared window fixtures and helpers
    FakeMPV,
    _select_rows,
    make_library,
    pump,
    qapp,
    window,
)


def _overlays_in_place(w):
    bar, dr, W, H = w.control_panel_widget, w.right_panel, w.width(), w.height()
    b, d = bar.geometry(), dr.geometry()
    return (bar.isVisible() and dr.isVisible() and b.bottom() + 1 == H and b.height() > 0
            and d.right() + 1 == W and d.width() >= dr.minimumWidth() and b.width() == W - d.width())


def test_fullscreen_panels_always_come_back_on_mouse_move(qapp, window):  # noqa: F811
    # 8.6.3 (reported on a TV PC): with the playlist drawer open in fullscreen, moving the mouse sometimes
    # brought back only one of the two panels. Whatever happens while they are hidden, a mouse move must
    # bring back both, inside the screen (the drawer was wider than its room and stuck out at TV size).
    w = window
    w.show()
    w._toggle_fullscreen()
    try:
        w._toggle_fs_playlist()
        for _ in range(5):
            qapp.processEvents()
        w._on_fs_activity()                        # the window size settles after going fullscreen
        assert _overlays_in_place(w)
        for disturb in (lambda: w._apply_bar_mode("narrow"), lambda: w._apply_bar_mode("wide"),
                        lambda: w.resize(w.width() - 20, w.height()),
                        lambda: w.control_panel_widget.setGeometry(0, 0, 10, 10),     # out of place
                        lambda: w.right_panel.setGeometry(0, 0, 10, 10)):
            w._fs_key_time = 0
            w.control_panel_widget.hide()
            w.right_panel.hide()
            disturb()
            for _ in range(3):
                qapp.processEvents()
            w._on_fs_activity()
            qapp.processEvents()
            assert _overlays_in_place(w)
        # Out of place while still shown: the next mouse move puts them back.
        w.control_panel_widget.setGeometry(0, 0, 10, 10)
        w._on_fs_activity()
        assert _overlays_in_place(w)
        # Put back into the window layout by mistake while in fullscreen: repaired on the next mouse move.
        w.left_layout.addWidget(w.control_panel_widget)
        w._on_fs_activity()
        qapp.processEvents()
        assert w.control_panel_widget.parent() is w and _overlays_in_place(w)
        assert w._fs_drawer_wanted                 # only the user closes the drawer (P, button, Back)
        # The TV/receiver re-syncs the picture (display change): controls are rebuilt and hidden, then
        # come back fresh, with the drawer still open.
        w._after_display_change()
        assert w.control_panel_widget.parent() is w and w._fs_drawer_wanted
        assert w.control_panel_widget.isHidden() and w.right_panel.isHidden()
        w._on_fs_activity()
        qapp.processEvents()
        assert _overlays_in_place(w) and w._fs_drawer_wanted
        # Qt thinks all is fine but the drawer's own window is elsewhere: the next mouse move rebuilds it.
        ov = w.fs_overlay                          # 8.7.0: the overlay object owns the repairs
        calls = []
        real = ov.native_misplaced
        ov.native_misplaced = lambda x: (calls.append(x) or (x is w.right_panel and len(calls) <= 2))
        ov.place_checked_at = 0
        rebuilt = []
        real_rebuild = ov.rebuild
        ov.rebuild = lambda: (rebuilt.append(1), real_rebuild())
        before = ov.repairs["misplaced"]
        w._on_fs_activity()
        qapp.processEvents()
        ov.native_misplaced = real
        ov.rebuild = real_rebuild
        assert rebuilt and ov.repairs["misplaced"] == before + 1
        assert _overlays_in_place(w) and w._fs_drawer_wanted and ov.state == "shown"
        # the repair counter is written to the log once at close
        assert ov.repairs["display_change"] >= 1 and ov.repairs["not_in_place"] >= 1
        assert "rebuilt after a display change" in ov.summary()
    finally:
        w._toggle_fullscreen()


def test_backspace_in_fullscreen_playlist_keeps_it_open(qapp, window):  # noqa: F811
    # 8.6.3 (TV PC): removing songs in the fullscreen playlist, Backspace closed the drawer (Back action).
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    w = window
    w.show()
    w._toggle_fullscreen()
    try:
        w._toggle_fs_playlist()
        qapp.processEvents()
        w.playlist.setFocus()
        qapp.processEvents()
        w.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier))
        assert w._fs_drawer_wanted                  # still open
        w.video.setFocus()
        qapp.processEvents()
        w.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Back, Qt.KeyboardModifier.NoModifier))
        assert not w._fs_drawer_wanted              # a remote's Back still closes it
    finally:
        w._toggle_fullscreen()


def test_paused_fullscreen_keeps_the_screen_on(qapp, window, monkeypatch):  # noqa: F811
    # 8.6.3: paused in fullscreen the TV went off (mpv keeps the screen on only while playing).
    from almp import platform_win as pw
    calls = []
    monkeypatch.setattr(pw, "keep_display_on", lambda: calls.append(1) or True)
    w = window
    w.player = types.SimpleNamespace(pause=True, idle_active=False)
    try:
        assert not w._keep_screen_on_if_paused()          # normal window: Windows may turn the screen off
        w._is_fullscreen = True
        assert w._keep_screen_on_if_paused() and calls == [1]
        w.player.pause = False                            # playing: mpv already keeps it on
        assert not w._keep_screen_on_if_paused() and calls == [1]
    finally:
        w._is_fullscreen = False
        w.player = None


def test_fullscreen_playlist_remembered(qapp, window):  # noqa: F811
    # 8.6.3 (TV PC): F, F closed the fullscreen playlist the user had open; it is now remembered.
    from almp.settings import load_settings
    w = window
    w._toggle_fullscreen()
    assert not w._fs_drawer_wanted                     # first time: closed
    w._toggle_fs_playlist()
    w._toggle_fullscreen()
    w._toggle_fullscreen()
    try:
        assert w._fs_drawer_wanted                     # still open after leaving and entering again
        assert load_settings().get("fs_playlist_open") is True     # and after a restart
        w._toggle_fs_playlist()
        w._toggle_fullscreen()
        w._toggle_fullscreen()
        assert not w._fs_drawer_wanted
    finally:
        w._toggle_fullscreen()


def test_fullscreen_overlay_state_is_declared(qapp, window):  # noqa: F811
    # 8.7.0: one declared state for the fullscreen bar and drawer: off -> hidden -> shown -> hidden -> off
    w = window
    ov = w.fs_overlay
    assert ov.state == "off" and ov.summary() == ""           # never in fullscreen: no log line at close
    w.show()
    w._toggle_fullscreen()
    try:
        qapp.processEvents()
        assert ov.state in ("hidden", "shown") and ov.used
        w._on_fs_activity()
        assert ov.state == "shown" and w.control_panel_widget.isVisible()
        ov.hide()              # what _hide_fullscreen_overlays does once the mouse rests off the controls
        assert ov.state == "hidden" and w.control_panel_widget.isHidden()
        assert ov.summary().startswith("Fullscreen overlay repairs this run: ")
    finally:
        w._toggle_fullscreen()
    qapp.processEvents()
    assert ov.state == "off" and w.control_panel_widget.parent() is not w


def test_fullscreen_window_fits_screen_after_scale_change(qapp, window, monkeypatch):  # noqa: F811
    # 8.7.1 (TV PC, 2026-12-09): the AV receiver re-synced the picture and Windows changed the TV's size and
    # scale (1600x900 <-> 683x512) under the fullscreen window, which kept its old size: the drawer showed only
    # a thin strip at the right edge and the control bar lay below the screen. The window must cover the
    # screen again (small screen, then back to full size) and the controls must sit inside it.
    from PyQt6.QtCore import QRect, QSizeF

    from almp import fullscreen
    monkeypatch.setattr(fullscreen, "FIT_TO_SCREEN", True)
    w = window
    w.show()
    w._toggle_fullscreen()
    try:
        if not w._fs_drawer_wanted:
            w._toggle_fs_playlist()
        for _ in range(5):
            qapp.processEvents()
        real_screen = w.screen()

        class Screen:                      # the TV as Windows reports it after a re-sync
            rect = QRect(0, 0, 1600, 900)

            def geometry(self):
                return self.rect

            def physicalSize(self):
                return QSizeF(1210, 680)

            def __getattr__(self, name):
                return getattr(real_screen, name)

        tv = Screen()
        monkeypatch.setattr(w, "screen", lambda: tv)

        def inside_screen():
            r = tv.rect
            bar, dr = w.control_panel_widget.geometry(), w.right_panel.geometry()
            return (w.geometry() == r and bar.bottom() + 1 == r.height() and dr.right() + 1 == r.width()
                    and bar.width() + dr.width() == r.width())

        before = w.fs_overlay.repairs["refit"]
        # His steps (8-9 Dec): paused in fullscreen, TV and receiver switched off -> the small mode overnight
        # (a mouse move there too), then switched on: six quick re-syncs ending at full size (log 16:51).
        sizes = ((683, 512), (1600, 900), (683, 512), (1600, 900), (683, 512), (1600, 900), (853, 640), (1600, 900))
        for n, size in enumerate(sizes):
            tv.rect = QRect(0, 0, *size)   # the window still has the size of the previous screen
            w._after_display_change()
            if n == 0:                     # overnight in the small mode: the mouse moved once
                w._fs_key_time = 0
                w._on_fs_activity()
            for _ in range(3):
                qapp.processEvents()
            w._fs_key_time = 0
            w._on_fs_activity()
            qapp.processEvents()
            assert w.size().width() == size[0] and w.size().height() == size[1], size
            # At 683 px the TV-size drawer (its button row) needs more room than there is, so it is only
            # checked at full size; the receiver shows the small picture for a second or two.
            assert size[0] < 1280 or (_overlays_in_place(w) and inside_screen()), size
        assert w.fs_overlay.repairs["refit"] == before + len(sizes)
        # Windows changed the scale after the display check ran: the next mouse move fits it too.
        tv.rect = QRect(0, 0, 1280, 720)
        w._fs_key_time = 0
        w._on_fs_activity()
        qapp.processEvents()
        assert _overlays_in_place(w) and inside_screen()
        assert w.fs_overlay.repairs["refit"] == before + len(sizes) + 1
        assert f"fitted to the screen again {before + len(sizes) + 1}" in w.fs_overlay.summary()
        # Nothing to repair when the window already covers the screen.
        w._on_fs_activity()
        assert w.fs_overlay.repairs["refit"] == before + len(sizes) + 1
    finally:
        monkeypatch.undo()
        w._toggle_fullscreen()
    qapp.processEvents()
    assert not w._is_fullscreen

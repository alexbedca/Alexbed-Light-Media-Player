"""8.7.0: the fullscreen control bar and playlist drawer, in one object with one declared state.

In fullscreen the control bar and the drawer leave the window layout, become native windows of their
own and lie over mpv's video window. On TVs behind AV receivers Windows sometimes hid them or left them
off their place after an HDMI re-sync (8.6.3, TV PC). The repairs for that live here, each one counted;
`summary()` gives one log line when fullscreen ends and when ALMP closes, so a TV PC's almp.log shows
whether the repairs are still needed.

State (`state`):
- "off": not in fullscreen; bar and drawer are in the window layout.
- "hidden": in fullscreen, bar and drawer hidden (mouse resting, or just entered).
- "shown": in fullscreen, bar shown (and the drawer when `drawer_wanted`).
`drawer_wanted` is the user's choice (P, the playlist button, a remote's Back); only the user changes it.

The behaviour is the 8.6.3 behaviour Alexander tested on the TV PC, moved here unchanged: a rebuild after
every display change, the "not in place" / "hidden by Windows" / "off their place" repairs, re-raising at
most twice a second, the drawer remembered across fullscreen (the window saves it).
"""
from __future__ import annotations

import logging
import sys
import time
from collections import Counter

from PyQt6.QtCore import Qt, QTimer

from . import platform_win as pw

log = logging.getLogger("almp")

OFF, HIDDEN, SHOWN = "off", "hidden", "shown"
CHECK_EVERY_S = 0.5          # native place check and re-raise: at most twice a second while the mouse moves
# 8.7.1: Windows keeps a fullscreen window at its old size when the screen's size or scale changes under it
# (TV PC, 2026-12-09); ALMP then makes it fill the screen again. Window managers on Linux do that themselves.
FIT_TO_SCREEN = sys.platform == "win32"

REPAIR_NAMES = (
    ("not_in_place", "not in place"),
    ("hidden_by_windows", "hidden by Windows"),
    ("misplaced", "off their place"),
    ("display_change", "rebuilt after a display change"),
    ("relaid", "laid out again"),
    ("did_not_appear", "did not appear"),
    ("refit", "fitted to the screen again"),
)


class FullscreenOverlay:
    """Owns the fullscreen placement of `window.control_panel_widget` (bar) and `window.right_panel`
    (drawer). The window keeps its old method names as thin forwarders."""

    def __init__(self, window):
        self.w = window
        self.state = OFF
        self.drawer_wanted = False
        self.repairs = Counter()
        self.used = False                   # fullscreen was used this run (summary only then)
        self.rebuilding = False
        self.raised_at = 0.0
        self.place_checked_at = 0.0

    # ------------------------------------------------------------------ helpers
    @property
    def bar(self):
        return self.w.control_panel_widget

    @property
    def drawer(self):
        return self.w.right_panel

    def detached(self):
        """True when the bar is out of the window layout (fullscreen placement)."""
        return self.bar.parent() is self.w

    def _name(self, widget):
        return "bar" if widget is self.bar else "playlist"

    def summary(self):
        """One line: how often each repair was needed this run ('' when fullscreen was never used)."""
        if not self.used:
            return ""
        return "Fullscreen overlay repairs this run: " + ", ".join(
            f"{label} {self.repairs[key]}" for key, label in REPAIR_NAMES)

    # ------------------------------------------------------------------ enter / leave
    def enter_ui(self):
        w, bar = self.w, self.bar
        if bar.parent() is w:
            return
        sizes = w.splitter.sizes()
        w._pre_fs_split = sizes if len(sizes) == 2 and sizes[1] > 0 else None
        w.left_layout.removeWidget(bar)
        bar.setParent(w)
        bar.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        bar.hide()
        self.drawer.setParent(w)
        self.drawer.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.drawer.hide()
        self.state = HIDDEN
        self.used = True
        w.playlist_toggle_button.show()
        w.fs_close_button.show()
        w._update_fs_button()
        if w._bar_mode:
            w._apply_bar_mode(w._bar_mode)       # room for the three fullscreen buttons

    def exit_ui(self):
        w, bar = self.w, self.bar
        if bar.parent() is not w:
            return
        w.left_layout.addWidget(bar)
        bar.show()
        w.splitter.addWidget(self.drawer)
        self.drawer.setVisible(w._panel_wanted)
        if w._panel_wanted and w._pre_fs_split:
            # 8.6.1: the playlist gets back the width it had (Qt gave it a new one: the control bar then
            # changed between two rows and one row after a fullscreen round trip).
            w.splitter.setSizes(w._pre_fs_split)
        self.state = OFF
        w.fs_close_button.hide()
        w._update_fs_button()
        if w._bar_mode:
            w._apply_bar_mode(w._bar_mode)

    # ------------------------------------------------------------------ geometry
    def layout(self):
        w, bar = self.w, self.bar
        if bar.parent() is not w:
            return
        W, H = w.width(), w.height()
        dw = w._drawer_width()
        h = bar.sizeHint().height()
        bar.setGeometry(0, max(0, H - h), max(300, W - dw), h)
        if dw:
            self.drawer.setGeometry(W - dw, 0, dw, H)
            self.drawer.raise_()
        bar.raise_()

    def geometry_ok(self):
        """True when the bar sits on the bottom edge and the drawer (if shown) on the right edge."""
        w, bar = self.w, self.bar
        W, H = w.width(), w.height()
        g = bar.geometry()
        dw = w._drawer_width()
        if g.height() <= 0 or g.bottom() + 1 != H or g.width() != max(300, W - dw):
            return False
        if dw:
            d = self.drawer.geometry()
            if d.width() != dw or d.right() + 1 != W or d.height() != H:
                return False
        return True

    def native_misplaced(self, widget):
        """Windows: True when the widget's own window is not where Qt has it (seen after a display change)."""
        w = self.w
        if not widget.isVisible() or not w.isVisible():
            return False
        try:
            got = pw.window_offset_in(int(widget.winId()), int(w.winId()))
        except (RuntimeError, TypeError):
            return False
        if got is None:
            return False
        dpr = w.devicePixelRatioF()
        g = widget.geometry()
        want = (g.x() * dpr, g.y() * dpr, g.width() * dpr, g.height() * dpr)
        return any(abs(a - b) > 2 + dpr for a, b in zip(want, got, strict=True))

    @staticmethod
    def native_hidden(widget):
        """Windows: True when Qt thinks the widget is shown but its own window is hidden by Windows."""
        if not widget.isVisible():
            return False
        try:
            return pw.window_hidden(int(widget.winId()))
        except (RuntimeError, TypeError):
            return False

    def rebuild(self):
        """Put the bar and the drawer back as leaving and entering fullscreen does, keeping the drawer open
        or closed as the user left it. Their geometry is set to a dummy first, so the next layout really
        moves their own windows (Qt skips a move to the place it thinks they already are)."""
        w = self.w
        if not w._is_fullscreen or self.bar.parent() is not w:
            return
        wanted = self.drawer_wanted
        w.setUpdatesEnabled(False)
        try:
            self.exit_ui()
            self.enter_ui()
            for widget in (self.bar, self.drawer):
                g = widget.geometry()
                widget.setGeometry(g.x() - 1, g.y() - 1, g.width() + 1, g.height() + 1)
        finally:
            w.setUpdatesEnabled(True)
        self.drawer_wanted = wanted

    def after_display_change(self):
        w = self.w
        if not w._is_fullscreen or self.bar.parent() is not w:
            return
        screen = w.screen()
        sg = screen.geometry() if screen is not None else None
        log.info("Display changed while in fullscreen (%dx%d, screen %s, scale %.2f); controls are shown fresh "
                 "on the next mouse move", w.width(), w.height(),
                 f"{sg.width()}x{sg.height()}" if sg is not None else "?", w.devicePixelRatioF())
        # 8.6.3 (TV PC log, 2026-12-04): after the receiver re-synced the picture (1600x900 -> 853x640 and
        # back), the drawer's own window stayed off its place while Qt thought all was fine; leaving and
        # entering fullscreen fixed it. Do that rebuild here.
        self.repairs["display_change"] += 1
        self.fit_to_screen()
        self.rebuild()
        self.bar.hide()
        self.drawer.hide()
        self.state = HIDDEN
        w.fullscreen_title_label.hide()
        self.layout()

    def fit_to_screen(self):
        """8.7.1: make the fullscreen window cover its screen again. True when it had to be changed.

        TV PC (2026-12-09): the receiver re-synced the picture and Windows changed the TV's scale (window
        1600x900 at 120% <-> 683x512 at 150%), but the fullscreen window kept its old size in the new scale:
        it was bigger than the screen, so the playlist drawer showed only a thin strip at the right edge and
        the control bar lay below the bottom edge, out of sight."""
        w = self.w
        if not FIT_TO_SCREEN or not w._is_fullscreen:
            return False
        try:
            screen = w.screen()
            want = screen.geometry() if screen is not None else None
        except RuntimeError:
            return False
        if want is None or not want.isValid() or w.geometry() == want:
            return False
        log.warning("Fullscreen window was %dx%d at %d,%d on a %dx%d screen (scale %.2f); fitted it to the screen",
                    w.width(), w.height(), w.x(), w.y(), want.width(), want.height(), w.devicePixelRatioF())
        self.repairs["refit"] += 1
        w.setGeometry(want)
        w._apply_tv_mode()            # TV size of the bar and drawer follows the screen's new size
        return True

    # ------------------------------------------------------------------ show / hide
    def show(self):
        """Show the bar (and the drawer when wanted) and repair whatever is out of place."""
        w, bar = self.w, self.bar
        if w._is_fullscreen and (bar.parent() is not w or self.drawer.parent() is not w):
            # 8.6.3: something put the bar or the drawer back into the window layout while in fullscreen:
            # they could then never be shown again until fullscreen was left (seen on a TV PC).
            log.warning("Fullscreen controls were not in place (bar %s, drawer %s); repaired",
                        bar.parent() is w, self.drawer.parent() is w)
            self.repairs["not_in_place"] += 1
            if bar.parent() is not w:
                self.enter_ui()
            else:
                self.drawer.setParent(w)
                self.drawer.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        if bar.parent() is not w:
            return
        refit = self.fit_to_screen()   # 8.7.1: also when Windows changed the size after the display check ran
        wanted = self.drawer_wanted
        newly = (not bar.isVisible()) or (wanted != self.drawer.isVisible())
        if wanted:
            self.drawer.show()
        else:
            self.drawer.hide()
        bar.show()
        self.state = SHOWN
        stale = [x for x in (bar, self.drawer) if self.native_hidden(x)]
        if stale:
            log.warning("Fullscreen controls were hidden by Windows (%s); shown again",
                        ", ".join(self._name(x) for x in stale))
            self.repairs["hidden_by_windows"] += 1
            for x in stale:
                x.hide()
                x.show()
        now = time.monotonic()
        if not newly and not self.rebuilding and now - self.place_checked_at > CHECK_EVERY_S:
            # 8.6.3: rebuild them when their own windows are not where Qt has them (at most twice a second).
            self.place_checked_at = now
            off = [x for x in (bar, self.drawer) if self.native_misplaced(x)]
            if off:
                log.warning("Fullscreen controls were off their place on screen (%s); rebuilt",
                            ", ".join(self._name(x) for x in off))
                self.repairs["misplaced"] += 1
                self.rebuilding = True
                try:
                    self.rebuild()
                    self.show()
                finally:
                    self.rebuilding = False
                return
        if newly or stale or refit or not self.geometry_ok():
            if not newly:
                log.info("Fullscreen controls were out of place; laid out again")
                self.repairs["relaid"] += 1
            self.layout()             # also raises both above the video
            QTimer.singleShot(0, w._layout_fs_title)
            self.raised_at = time.monotonic()
        elif time.monotonic() - self.raised_at > CHECK_EVERY_S:
            # 8.6.3: keep both on top of the video picture (at most twice a second while the mouse moves).
            if self.drawer.isVisible():
                self.drawer.raise_()
            bar.raise_()
            self.raised_at = time.monotonic()
        if not bar.isVisible() or (wanted and not self.drawer.isVisible()):
            log.warning("Fullscreen controls did not appear (bar %s, drawer %s, drawer wanted %s)",
                        bar.isVisible(), self.drawer.isVisible(), wanted)
            self.repairs["did_not_appear"] += 1

    def hide(self):
        """Hide the bar and the drawer (the mouse rested); the next mouse move shows them again."""
        if self.bar.parent() is self.w:
            self.bar.hide()
            self.drawer.hide()
            self.state = HIDDEN

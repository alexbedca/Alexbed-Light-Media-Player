"""Clear, remove from the list and delete files (Recycle Bin / Trash, or permanent on drives without one), part of the main window. 8.7.0: moved out of ui.py unchanged."""
import bisect
import os
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QEventLoop, Qt, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from . import platform_win as pw
from .logsetup import log
from .media import screen_text
from .uiconst import BIN
from .widgets import CustomConfirmDialog


class DeletingMixin:
    """Part of MediaWindow (almp/ui.py); uses the window's own fields."""

    def clear_playlist(self):
        self._remember_position()
        self.cancel_scan(quiet=True)
        self._scan_queue.clear()
        self._pending.clear()
        self._chunk_running = False
        self._autoplay_pending = True
        self._ext_play_key = None
        self._removed_played_count = 0
        self.track_timer.stop()
        self.search_edit.clear()        # an old search must not hide the files added next
        self.model.clear()
        self.queue.clear()
        self._played_paths.clear()
        self._history.clear()
        self.progress_slider.setValue(0)
        self.progress_slider.setMaximum(0)
        self._set_play_ui(False)
        self.audio_art_label.hide()
        self._status("Playlist cleared. Drag & drop files to start again.", announce=True)
        self._update_playlist_count()
        self.welcome_widget.show()
        self.welcome_widget.raise_()
        if self.player:
            try:
                self.player.stop()
            except Exception:          # noqa: BLE001
                log.debug("stop failed", exc_info=True)
        self._update_media_controls()

    def _selected_source_row(self):
        ix = self.playlist.currentIndex()
        if not ix.isValid():
            sel = self.playlist.selectionModel().selectedIndexes() if self.playlist.selectionModel() else []
            if not sel:
                return -1
            ix = sel[0]
        return self.model.source_row(ix.row())

    def _after_current_removed(self, row=-1):
        """The track that was playing left the list (it was at `row`): stop it and go on with the
        track that took its place (or a random one with Shuffle, or the "Play next" one)."""
        if self.player:
            try:
                self.player.stop()
            except Exception:          # noqa: BLE001
                log.debug("stop failed", exc_info=True)
        self.audio_art_label.hide()
        self._set_play_ui(False)
        self.progress_slider.setValue(0)
        self.progress_slider.setMaximum(1)
        self.track_timer.stop()
        self._end_event_pending = False
        if self.store:
            if self._play_queued():
                return
            if self.shuffle_enabled or row < 0:
                self.next_track()
            else:
                self.play_index(row if row < len(self.store) else 0)
        else:
            self.welcome_widget.show()
            self.welcome_widget.raise_()
            self._update_media_controls()

    def _selected_source_rows(self):
        """Source rows of every selected item, in list order (the current item if none is selected)."""
        sm = self.playlist.selectionModel()
        rows = sorted({self.model.source_row(ix.row()) for ix in sm.selectedRows()}) if sm else []
        rows = [r for r in rows if r >= 0]
        if not rows:
            r = self._selected_source_row()
            rows = [r] if r >= 0 else []
        return rows

    def _copy_selected_paths(self):
        paths = [self.store.paths[r] for r in self._selected_source_rows()]
        QGuiApplication.clipboard().setText("\r\n".join(paths))
        self._status(f"Copied {len(paths)} file paths")

    def _remove_rows(self, rows, announce=True):
        """Remove several items at once (the files are kept). Returns their paths."""
        rows = sorted(set(rows))
        cur = self.current_index
        i = bisect.bisect_left(rows, cur)
        was_current = cur >= 0 and i < len(rows) and rows[i] == cur
        next_src = cur - i                    # the track that moves up into the playing one's place
        first_view = self.model.view_row(rows[0]) if rows else -1
        paths = self.model.remove_sources(rows)
        if paths and self.queue:
            gone = set(paths)
            self.queue[:] = [p for p in self.queue if p not in gone]
        self._update_playlist_count()
        if announce:
            self._status(f"Removed {len(paths)} items from the list (the files are kept)", announce=True)
        n = self.model.rowCount()
        if n:
            self.playlist.setCurrentIndex(self.model.index(min(max(first_view, 0), n - 1)))
        if was_current:
            self._after_current_removed(next_src)
        return paths

    def _delete_key_rows(self):
        """Rows the Delete key acts on: the selected items; if none are selected, the one playing now."""
        sm = self.playlist.selectionModel()
        rows = sorted({self.model.source_row(ix.row()) for ix in sm.selectedRows()}) if sm else []
        rows = [r for r in rows if r >= 0]
        if not rows and 0 <= self.current_index < len(self.store):
            rows = [self.current_index]
        return rows

    def delete_key(self, permanent=False):
        """Delete (remove from the list) / Shift+Delete (delete the file, asks first), from anywhere."""
        if self._dialog_active:
            return
        rows = self._delete_key_rows()
        if not rows:
            self._status("Nothing selected or playing to " + ("delete" if permanent else "remove"))
            return
        if permanent:
            self.delete_selected_file(rows=rows)
        else:
            self.remove_from_playlist(rows=rows)

    def remove_from_playlist(self, *, rows=None):
        rows = self._selected_source_rows() if rows is None else list(rows)
        if not rows:
            with self._modal():
                QMessageBox.warning(self, "Remove from List", "Please select a file to remove.")
            return
        if len(rows) > 1:
            self._remove_rows(rows)
            return
        src = rows[0]
        view_row = self.model.view_row(src)
        was_current = src == self.current_index
        path = self.model.remove_source(src)
        if path in self.queue:
            self.queue.remove(path)
        self._update_playlist_count()
        self._status(f"Removed from list: {Path(path).name}")
        # keep the selection on the next item so pressing Delete again removes the next one
        n = self.model.rowCount()
        if n:
            self.playlist.setCurrentIndex(self.model.index(min(view_row, n - 1)))
        if was_current:
            self._after_current_removed(src)

    def _set_mpv_pause(self, value):
        if not self.player:
            return
        try:
            if sys.platform != "win32":
                self.player.command_async("set", "pause", "yes" if value else "no")
            else:
                self.player.pause = value
        except Exception:          # noqa: BLE001
            try:
                self.player.pause = value
            except Exception:          # noqa: BLE001
                log.debug("pause failed", exc_info=True)

    def _wait_until_idle(self, timeout_ms=1000):
        """After stop(), mpv closes the file a moment later. Wait for that (up to 1 s) so Windows does
        not refuse the delete with "file in use". The window keeps painting meanwhile; clicks and
        keys wait until this is done (no time.sleep on the window thread)."""
        if not self.player:
            return
        deadline = time.monotonic() + timeout_ms / 1000.0

        def idle():
            try:
                return bool(self.player.idle_active)
            except Exception:          # noqa: BLE001
                return True

        if idle():
            return
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(30)
        timer.timeout.connect(lambda: loop.quit() if (idle() or time.monotonic() >= deadline) else None)
        timer.start()
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        timer.stop()

    def delete_selected_file(self, *, rows=None):
        rows = self._selected_source_rows() if rows is None else list(rows)
        if not rows:
            with self._modal():
                QMessageBox.warning(self, "Delete File", "Please select a file in the playlist to delete.")
            return
        if len(rows) > 1:
            self._delete_files(rows)
            return
        src = rows[0]
        path = self.store.paths[src]
        if not path or not os.path.exists(path):
            self._status("File no longer exists.")
            return
        was_fullscreen = self._is_fullscreen
        was_playing = False
        if self.player:
            try:
                was_playing = not bool(self.player.pause) and not self.player.idle_active
                if was_playing:
                    self._set_mpv_pause(True)
            except Exception:          # noqa: BLE001
                log.exception("Could not pause before delete")
        self.video.setMouseTracking(True)

        has_bin = pw.recycle_bin_available(path)
        name = screen_text(Path(path).name)
        if has_bin:
            title = "Delete File"
            message = f"Send this file to the {BIN}?\n\n{name}\n\nYou can restore it from the {BIN} later."
        else:
            title = "Delete File Permanently?"
            message = (
                f"This drive has no {BIN} (for example a USB stick, memory card or network drive).\n\n"
                f"The file will be deleted PERMANENTLY and cannot be restored:\n\n{name}\n\n"
                "Delete it anyway?"
            )
        with self._modal():
            # Stay in fullscreen: the dialog is always-on-top, and the controls and cursor stay visible.
            dialog = CustomConfirmDialog(self, title, message,
                                         yes_text="Yes, delete" if not has_bin else f"Yes, to {BIN}")
            dialog.setModal(True)
            reply = dialog.exec()
            dialog.deleteLater()
        if was_fullscreen:
            self.video.setFocus()
        if reply != QDialog.DialogCode.Accepted:
            if was_playing and self.player:
                self._set_mpv_pause(False)
                self._set_play_ui(True)
            return
        src = self.store.index_of(path, hint=src)
        if src < 0:
            self._status("The selected file is no longer in the playlist.")
            return
        is_currently_playing = (src == self.current_index)
        resume_at = None
        if is_currently_playing and self.player:
            try:
                resume_at = self.player.time_pos
                self.player.stop()
            except Exception:          # noqa: BLE001
                log.exception("Could not stop playback before delete")
            self._wait_until_idle()

        self._status("Deleting...")
        hwnd = 0
        try:
            hwnd = int(self.winId())
        except (RuntimeError, TypeError):
            pass
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = pw.send_to_recycle_bin(path, permanent=not has_bin, hwnd=hwnd)
        finally:
            QApplication.restoreOverrideCursor()
        if result != pw.DELETE_OK:
            if result == pw.DELETE_CANCELLED:
                self._status(f"Not deleted: {name}")
            else:
                self._status(f"Could not delete: {name}")
                with self._modal():
                    QMessageBox.critical(self, "Delete Error",
                                         f"Could not delete this file. It was not changed:\n{path}")
            if is_currently_playing:
                if was_playing or resume_at:
                    self.play_index(src, start=resume_at)        # carry on where it was
                    if not was_playing:
                        self._set_mpv_pause(True)
                        self._set_play_ui(False)
            elif was_playing and self.player:
                self._set_mpv_pause(False)
                self._set_play_ui(True)
            return

        self.model.remove_source(src)
        if path in self.queue:
            self.queue.remove(path)
        self._update_playlist_count()
        self._status(f"File sent to {BIN}: {name}" if has_bin else f"File deleted permanently: {name}", announce=True)
        if is_currently_playing:
            self._after_current_removed(src)
        elif was_playing and self.player:
            self._set_mpv_pause(False)
            self._set_play_ui(True)

    def _pause_for_question(self):
        """Pause while a question is shown. Returns True if it was playing."""
        if not self.player:
            return False
        try:
            playing = not bool(self.player.pause) and not self.player.idle_active
            if playing:
                self._set_mpv_pause(True)
            return playing
        except Exception:          # noqa: BLE001
            log.exception("Could not pause before delete")
            return False

    def _delete_files(self, rows):
        """Delete several selected files: one question, then each file to the Recycle Bin (or
        permanently on drives without one, which the question says plainly)."""
        paths = [self.store.paths[r] for r in rows]
        paths = [p for p in paths if p and os.path.exists(p)]
        if not paths:
            self._status("These files no longer exist.")
            return
        was_fullscreen = self._is_fullscreen
        was_playing = self._pause_for_question()
        self.video.setMouseTracking(True)

        n = len(paths)
        no_bin = {p for p in paths if not pw.recycle_bin_available(p)}
        names = screen_text("\n".join(Path(p).name for p in paths[:5]))
        if n > 5:
            names += f"\n... and {n - 5} more"
        if not no_bin:
            title = f"Delete {n} Files"
            message = (f"Send these {n} files to the {BIN}?\n\n{names}\n\n"
                       f"You can restore them from the {BIN} later.")
            yes_text = f"Yes, to {BIN}"
        else:
            if len(no_bin) == n:
                title = f"Delete {n} Files Permanently?"
                which = f"These {n} files are"
                rest = ""
            else:
                title = f"Delete {n} Files?"
                which = f"{len(no_bin)} of these {n} files are"
                rest = f" The others go to the {BIN}."
            message = (f"{which} on a drive with no {BIN} (for example a USB stick, memory card or "
                       f"network drive). They will be deleted PERMANENTLY and cannot be restored.{rest}"
                       f"\n\n{names}\n\nDelete them anyway?")
            yes_text = "Yes, delete"
        with self._modal():
            dialog = CustomConfirmDialog(self, title, message, yes_text=yes_text)
            dialog.setModal(True)
            reply = dialog.exec()
            dialog.deleteLater()
        if was_fullscreen:
            self.video.setFocus()
        if reply != QDialog.DialogCode.Accepted:
            if was_playing and self.player:
                self._set_mpv_pause(False)
                self._set_play_ui(True)
            return

        playing_path = self.current_path
        playing_hit = playing_path in set(paths)
        resume_at = None
        if playing_hit and self.player:
            try:
                resume_at = self.player.time_pos
                self.player.stop()
            except Exception:          # noqa: BLE001
                log.exception("Could not stop playback before delete")
            self._wait_until_idle()

        self._status(f"Deleting {n} files...")
        hwnd = 0
        try:
            hwnd = int(self.winId())
        except (RuntimeError, TypeError):
            pass
        deleted, failed, cancelled = [], [], False
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for p in paths:
                result = pw.send_to_recycle_bin(p, permanent=p in no_bin, hwnd=hwnd)
                if result == pw.DELETE_OK:
                    deleted.append(p)
                elif result == pw.DELETE_CANCELLED:
                    cancelled = True
                    break
                else:
                    failed.append(p)
        finally:
            QApplication.restoreOverrideCursor()

        rows_gone = [r for r in (self.store.index_of(p) for p in deleted) if r >= 0]
        if rows_gone:
            self._remove_rows(rows_gone, announce=False)     # plays the next track if the playing one went
        if playing_hit and playing_path not in deleted:
            src = self.store.index_of(playing_path)
            if src >= 0 and (was_playing or resume_at):
                self.play_index(src, start=resume_at)            # it was not deleted: carry on
                if not was_playing:
                    self._set_mpv_pause(True)
                    self._set_play_ui(False)
        elif not playing_hit and was_playing and self.player:
            self._set_mpv_pause(False)
            self._set_play_ui(True)

        recycled = sum(1 for p in deleted if p not in no_bin)
        parts = []
        if recycled:
            parts.append(f"{recycled} sent to the {BIN}")
        if len(deleted) - recycled:
            parts.append(f"{len(deleted) - recycled} deleted permanently")
        if cancelled:
            parts.append(f"{n - len(deleted) - len(failed)} not deleted (cancelled)")
        if failed:
            parts.append(f"{len(failed)} could not be deleted")
        self._status("Files: " + ", ".join(parts or ["none deleted"]), announce=True)
        if failed:
            shown = "\n".join(failed[:5]) + (f"\n... and {len(failed) - 5} more" if len(failed) > 5 else "")
            with self._modal():
                QMessageBox.critical(self, "Delete Error",
                                     f"Could not delete {len(failed)} of the files. They were not changed:\n\n{shown}")

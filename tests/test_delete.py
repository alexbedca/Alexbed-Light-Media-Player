"""Delete safety: the Recycle Bin is only promised where Windows really has one, and a failed
Recycle Bin call never turns into a silent permanent delete. Windows calls are mocked."""
import ctypes
import os
import types

import pytest
from test_qt_window import (  # noqa: F401 - 8.7.0: the window fixtures, for the window's delete tests below
    FakeMPV,
    _select_rows,
    make_library,
    pump,
    qapp,
    window,
)

import main
from almp import platform_win


@pytest.mark.parametrize("path,root", [
    ("C:\\Music\\song.mp3", "C:\\"),
    ("e:/Videos/x.mp4", "e:\\"),
    ("\\\\server\\share\\a\\b.mp3", "\\\\server\\share\\"),
    ("relative\\file.mp3", None),
])
def test_drive_root(path, root):
    assert main.drive_root(path) == root


@pytest.mark.parametrize("drive_type,expected", [
    (main.DRIVE_FIXED, True),
    (main.DRIVE_REMOVABLE, False),     # USB stick, SD card
    (main.DRIVE_REMOTE, False),        # network drive
    (main.DRIVE_CDROM, False),
    (main.DRIVE_RAMDISK, False),
    (main.DRIVE_UNKNOWN, False),
    (main.DRIVE_NO_ROOT_DIR, False),
])
def test_recycle_bin_decision(drive_type, expected):
    assert main.recycle_bin_available("X:\\f.mp3", platform="win32",
                                      drive_type_func=lambda p: drive_type) is expected


def test_never_promise_recycle_bin_off_windows():
    assert main.recycle_bin_available("/home/a.mp3", platform="linux",
                                      drive_type_func=lambda p: main.DRIVE_FIXED) is False
    assert main.recycle_bin_available("/Users/a.mp3", platform="darwin",
                                      drive_type_func=lambda p: main.DRIVE_FIXED) is False


def test_flags():
    soft = main.recycle_flags(permanent=False)
    assert soft & main.FOF_ALLOWUNDO and soft & main.FOF_WANTNUKEWARNING
    hard = main.recycle_flags(permanent=True)
    assert not hard & main.FOF_ALLOWUNDO


@pytest.fixture
def fake_windows(monkeypatch):
    """Pretend to be Windows, with GetDriveTypeW and SHFileOperationW replaced."""
    calls = {"drive": [], "shfileop": []}
    behaviour = {"drive_type": main.DRIVE_FIXED, "shfileop": None}

    def GetDriveTypeW(root):
        calls["drive"].append(root.value)
        return behaviour["drive_type"]

    def SHFileOperationW(byref_op):
        op = byref_op._obj
        calls["shfileop"].append(op.fFlags)
        return behaviour["shfileop"](op)

    fake_ctypes = types.SimpleNamespace(
        Structure=ctypes.Structure, c_uint16=ctypes.c_uint16, c_void_p=ctypes.c_void_p,
        c_wchar_p=ctypes.c_wchar_p, byref=ctypes.byref,
        windll=types.SimpleNamespace(kernel32=types.SimpleNamespace(GetDriveTypeW=GetDriveTypeW),
                                     shell32=types.SimpleNamespace(SHFileOperationW=SHFileOperationW)))
    import ctypes.wintypes as wintypes
    # The Windows calls live in almp/platform_win.py (main.py re-exports the functions).
    monkeypatch.setattr(platform_win, "ctypes", fake_ctypes, raising=False)
    monkeypatch.setattr(platform_win, "wintypes", wintypes, raising=False)
    monkeypatch.setattr(main.sys, "platform", "win32")
    monkeypatch.setattr(main.os.path, "abspath", lambda p: p)
    return calls, behaviour


def test_get_drive_type_uses_the_drive_root(fake_windows):
    calls, behaviour = fake_windows
    behaviour["drive_type"] = main.DRIVE_REMOVABLE
    assert main.get_drive_type("F:\\Holiday\\video.mp4") == main.DRIVE_REMOVABLE
    assert calls["drive"] == ["F:\\"]
    assert main.recycle_bin_available("F:\\Holiday\\video.mp4") is False


def test_unc_paths_count_as_network_without_asking_windows(fake_windows):
    calls, _ = fake_windows
    assert main.get_drive_type("\\\\nas\\music\\a.mp3") == main.DRIVE_REMOTE
    assert calls["drive"] == []


def test_failed_recycle_call_leaves_the_file_alone(fake_windows, tmp_path):
    calls, behaviour = fake_windows
    f = tmp_path / "keep.mp3"
    f.write_bytes(b"x")

    def boom(op):
        raise OSError("shell32 not available")

    behaviour["shfileop"] = boom
    assert main.send_to_recycle_bin(str(f)) == main.DELETE_FAILED
    assert f.exists()                         # the old code would have used os.remove() here


def test_recycle_reports_failure_when_windows_returns_an_error(fake_windows, tmp_path):
    _, behaviour = fake_windows
    f = tmp_path / "keep.mp3"
    f.write_bytes(b"x")
    behaviour["shfileop"] = lambda op: 0x78
    assert main.send_to_recycle_bin(str(f)) == main.DELETE_FAILED
    assert f.exists()


def test_recycle_cancelled_by_user(fake_windows, tmp_path):
    _, behaviour = fake_windows
    f = tmp_path / "keep.mp3"
    f.write_bytes(b"x")

    def user_said_no(op):
        op.fAnyOperationsAborted = True
        return 0

    behaviour["shfileop"] = user_said_no
    assert main.send_to_recycle_bin(str(f)) == main.DELETE_CANCELLED
    assert f.exists()


def test_recycle_ok_uses_safe_flags(fake_windows, tmp_path):
    calls, behaviour = fake_windows
    f = tmp_path / "gone.mp3"
    f.write_bytes(b"x")

    def recycle(op):
        os.remove(op.pFrom.rstrip("\0"))
        return 0

    behaviour["shfileop"] = recycle
    assert main.send_to_recycle_bin(str(f), hwnd=1234) == main.DELETE_OK
    assert calls["shfileop"] == [main.recycle_flags(False)]


def test_non_windows_never_deletes_without_permanent_consent(monkeypatch, tmp_path):
    # A system with no Recycle Bin/Trash support (macOS here; Linux has the Trash, see test_linux_port.py)
    monkeypatch.setattr(main.sys, "platform", "darwin")
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x")
    assert main.send_to_recycle_bin(str(f)) == main.DELETE_FAILED
    assert f.exists()
    assert main.send_to_recycle_bin(str(f), permanent=True) == main.DELETE_OK
    assert not f.exists()


# ------------------------------------------------------------------ the window: remove and delete (almp/win_delete.py)
# 8.7.0: moved here from test_qt_window.py
def test_remove_move_and_delete_key_paths(window, qapp, tmp_path):  # noqa: F811
    lib = make_library(tmp_path / "lib", 1, 5)
    window.shuffle_checkbox.setChecked(False)
    window.scan_targets([str(lib)])
    assert pump(qapp, lambda: not window._scan_active and len(window.store) == 5)
    playing = window.current_path
    window.playlist.setCurrentIndex(window.model.index(3))
    window._move_selected(-1)
    assert window.playlist.currentIndex().row() == 2
    assert window.current_path == playing                  # moving does not change what plays
    window.playlist.setCurrentIndex(window.model.index(0))
    window.remove_from_playlist()                           # removes the playing track
    assert len(window.store) == 4
    assert window.current_path is not None and window.current_path != playing


def test_remove_several_selected_items(window, qapp, tmp_path):  # noqa: F811
    lib = make_library(tmp_path / "lib", 1, 6)
    window.shuffle_checkbox.setChecked(False)
    window.scan_targets([str(lib)])
    assert pump(qapp, lambda: not window._scan_active and len(window.store) == 6)
    playing = window.current_path
    names = list(window.store.paths)
    _select_rows(window, [1, 3, 4])
    assert window._selected_source_rows() == [1, 3, 4]
    window.remove_from_playlist()
    assert window.store.paths == [names[0], names[2], names[5]]
    assert window.current_path == playing                        # untouched: it was not selected
    assert window._selected_source_rows() == [1]                 # selection moves to the next item
    # the playing track among the selected: the next remaining track plays
    window.queue[:] = [names[5]]
    _select_rows(window, [0, 2])
    window.remove_from_playlist()
    assert window.store.paths == [names[2]]
    assert window.queue == []
    assert window.current_path == names[2]


def test_delete_several_selected_files(window, qapp, tmp_path, monkeypatch):  # noqa: F811
    from almp import platform_win as pw
    from almp import win_delete as ui  # 8.7.0: the delete part of the window
    lib = make_library(tmp_path / "lib", 1, 5)
    window.shuffle_checkbox.setChecked(False)
    window.scan_targets([str(lib)])
    assert pump(qapp, lambda: not window._scan_active and len(window.store) == 5)
    names = list(window.store.paths)
    asked = []

    class Yes:
        def __init__(self, parent, title, message, yes_text=""):
            asked.append((title, message, yes_text))

        def setModal(self, _):
            pass

        def exec(self):
            return ui.QDialog.DialogCode.Accepted

        def deleteLater(self):
            pass

    sent = []

    def fake_bin(path, permanent=False, hwnd=0):
        sent.append((path, permanent))
        return pw.DELETE_FAILED if path == names[3] else pw.DELETE_OK

    monkeypatch.setattr(ui, "CustomConfirmDialog", Yes)
    monkeypatch.setattr(pw, "recycle_bin_available", lambda p: True)
    monkeypatch.setattr(pw, "send_to_recycle_bin", fake_bin)
    errors = []
    monkeypatch.setattr(ui.QMessageBox, "critical", lambda *a, **k: errors.append(a))
    _select_rows(window, [0, 2, 3])                              # 0 is playing; 3 will fail
    window.delete_selected_file()
    assert len(asked) == 1 and asked[0][0] == "Delete 3 Files" and ui.BIN in asked[0][1]
    assert [p for p, _ in sent] == [names[0], names[2], names[3]]
    assert not any(perm for _, perm in sent)                     # all to the Recycle Bin
    assert window.store.paths == [names[1], names[3], names[4]]  # the failed one stays
    assert len(errors) == 1
    assert window.current_path == names[1]                       # playback went on with the next


def test_delete_several_warns_when_no_recycle_bin(window, qapp, tmp_path, monkeypatch):  # noqa: F811
    from almp import platform_win as pw
    from almp import win_delete as ui  # 8.7.0: the delete part of the window
    lib = make_library(tmp_path / "lib", 1, 4)
    window.scan_targets([str(lib)])
    assert pump(qapp, lambda: not window._scan_active and len(window.store) == 4)
    asked = []

    class No:
        def __init__(self, parent, title, message, yes_text=""):
            asked.append((title, message, yes_text))

        def setModal(self, _):
            pass

        def exec(self):
            return ui.QDialog.DialogCode.Rejected

        def deleteLater(self):
            pass

    sent = []
    monkeypatch.setattr(ui, "CustomConfirmDialog", No)
    monkeypatch.setattr(pw, "recycle_bin_available", lambda p: False)
    monkeypatch.setattr(pw, "send_to_recycle_bin", lambda *a, **k: sent.append(a))
    _select_rows(window, [1, 2])
    window.delete_selected_file()
    assert asked[0][0] == "Delete 2 Files Permanently?" and "PERMANENTLY" in asked[0][1]
    assert sent == [] and len(window.store) == 4                 # "No" deletes nothing


def test_delete_keys_work_from_anywhere_in_the_window(qapp, window, tmp_path, monkeypatch):  # noqa: F811
    # 8.6.3: Delete / Shift+Delete also work when the playlist has no focus (fullscreen over the video):
    # the selected items first, else the one playing now. The Search box keeps Delete for its text.
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from almp import platform_win as pw
    from almp import win_delete as ui  # 8.7.0: the delete part of the window
    lib = make_library(tmp_path / "lib", 1, 5)
    window.shuffle_checkbox.setChecked(False)
    window.scan_targets([str(lib)])
    assert pump(qapp, lambda: not window._scan_active and len(window.store) == 5)
    names = list(window.store.paths)
    w = window
    w.show()
    w.activateWindow()
    qapp.processEvents()
    # Search box: Delete edits the text, nothing leaves the list.
    w.search_edit.setFocus()
    w.search_edit.setText("ab")
    w.search_edit.setCursorPosition(0)
    QTest.keyClick(w.search_edit, Qt.Key.Key_Delete)
    assert w.search_edit.text() == "b" and len(w.store) == 5
    w.search_edit.clear()
    qapp.processEvents()
    # Over the video: selected items are removed (the files are kept).
    w.video.setFocus()
    _select_rows(w, [1, 2])
    QTest.keyClick(w.video, Qt.Key.Key_Delete)
    assert w.store.paths == [names[0], names[3], names[4]]
    # Nothing selected: the song playing now leaves the list.
    w.play_index(1)
    playing = w.current_path
    assert playing == names[3]
    w.playlist.selectionModel().clearSelection()
    QTest.keyClick(w.video, Qt.Key.Key_Delete)
    assert playing not in w.store.paths and len(w.store) == 2
    # Shift+Delete in fullscreen: asks first; "No" keeps the file.
    asked = []

    class No:
        def __init__(self, parent, title, message, yes_text=""):
            asked.append(title)

        def setModal(self, _):
            pass

        def exec(self):
            return ui.QDialog.DialogCode.Rejected

        def deleteLater(self):
            pass

    sent = []
    monkeypatch.setattr(ui, "CustomConfirmDialog", No)
    monkeypatch.setattr(pw, "recycle_bin_available", lambda p: True)
    monkeypatch.setattr(pw, "send_to_recycle_bin", lambda *a, **k: sent.append(a))
    w._toggle_fullscreen()
    try:
        qapp.processEvents()
        w.video.setFocus()
        w.playlist.selectionModel().clearSelection()
        QTest.keyClick(w.video, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
        assert asked == ["Delete File"] and sent == [] and len(w.store) == 2
    finally:
        w._toggle_fullscreen()

"""8.7.0: the playing track's cover, format and tags are read off the window thread, once per track."""
import os
import threading
import time

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from almp import trackinfo  # noqa: E402
from almp.trackinfo import TrackInfo, TrackInfoReader  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication  # a full QApplication: later test files need widgets
    return QApplication.instance() or QApplication(["almp-test"])


def _pump(qapp, until, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return False


def test_reader_runs_off_the_window_thread_and_caches(qapp):
    threads, calls = [], []

    def fake_read(path, want_tags=False, want_cover_file=False):
        threads.append(threading.current_thread() is threading.main_thread())
        calls.append(path)
        return TrackInfo(path, None, (24, 96000), {"artist": "A"} if want_tags else {})

    r = TrackInfoReader(read=fake_read)
    got = []
    r.ready.connect(got.append)
    assert r.request("/m/a.flac") is None                    # not known yet: read in the background
    assert _pump(qapp, lambda: got)
    assert threads == [False]                                # never on the window thread
    assert got[0].fmt == (24, 96000)
    assert r.request("/m/a.flac").fmt == (24, 96000)         # second time: from the cache, no new read
    assert calls == ["/m/a.flac"]
    r.close()


def test_slow_drive_newest_request_wins_and_the_window_is_not_blocked(qapp):
    release = threading.Event()
    calls = []

    def slow_read(path, want_tags=False, want_cover_file=False):
        calls.append(path)
        if path == "/hdd/1.mp3":
            release.wait(5)                                  # a sleeping HDD spinning up
        return TrackInfo(path)

    r = TrackInfoReader(read=slow_read)
    got = []
    r.ready.connect(lambda info: got.append(info.path))
    t0 = time.monotonic()
    r.request("/hdd/1.mp3")
    r.request("/hdd/2.mp3")
    r.request("/hdd/3.mp3")
    assert time.monotonic() - t0 < 0.5                       # requests return at once
    release.set()
    assert _pump(qapp, lambda: "/hdd/3.mp3" in got)
    assert "/hdd/2.mp3" not in calls                         # skipped: a newer track was asked for
    r.close()


def test_cache_is_bounded_and_close_deletes_cover_files(qapp, tmp_path):
    made = []

    def read(path, want_tags=False, want_cover_file=False):
        f = tmp_path / (path.strip("/") + ".png")
        f.write_bytes(b"x")
        made.append(f)
        return TrackInfo(path, cover_file=str(f))

    r = TrackInfoReader(read=read, cache_size=2)
    got = []
    r.ready.connect(got.append)
    for i in range(3):
        r.request(f"/m{i}", want_cover_file=True)
        assert _pump(qapp, lambda n=i: len(got) == n + 1)
    assert r.cached("/m0") is None and not made[0].exists()  # pushed out: its PNG is gone too
    r.close()
    assert not any(f.exists() for f in made)


def test_read_track_info_on_a_missing_or_broken_file_never_raises(tmp_path):
    info = trackinfo.read_track_info(str(tmp_path / "missing.mp3"), want_tags=True, want_cover_file=True)
    assert info.image is None and info.fmt is None and info.tags == {} and info.cover_file is None
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"not an mp3" * 10)
    info = trackinfo.read_track_info(str(bad))
    assert info.image is None


def test_reader_survives_a_crashing_read(qapp):
    def boom(path, want_tags=False, want_cover_file=False):
        raise RuntimeError("drive gone")

    r = TrackInfoReader(read=boom)
    got = []
    r.ready.connect(got.append)
    r.request("/gone.mp3")
    assert _pump(qapp, lambda: got)
    assert got[0].path == "/gone.mp3" and got[0].image is None
    r.close()

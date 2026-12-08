"""8.7.0: read the playing track's cover, sound format and tags OFF the window thread, once per track.

Before 8.7.0 ALMP read the playing file with mutagen on the window thread at every track change (and on
Linux up to three times: cover, tags, and the cover again for the desktop's media panel). A sleeping HDD,
a USB stick or a network share could freeze the window for its spin-up time (1-10 s). Now one worker
thread reads each file once, the window shows ALMP's logo meanwhile, and the result arrives through a
queued Qt signal. The last few results are kept, so going back to a track shows its cover at once.

Only QImage is made in the worker (QPixmap belongs to the window thread). Nothing here touches widgets.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QImage

from .media import audio_tags

log = logging.getLogger("almp")

CACHE_SIZE = 16          # tracks whose result is kept (a cover is at most a few hundred KB as QImage)
COVER_PX = 512           # size of the cover picture saved for the Linux desktop's media panel


@dataclass(frozen=True)
class TrackInfo:
    path: str                          # the file that was read (for a .cue track: its album file)
    image: QImage | None = None        # the cover, or None
    fmt: tuple | None = None           # (bits, sample rate) from the file's header, either may be None
    tags: dict = field(default_factory=dict)   # {"title", "artist", "album"} it has (only when asked for)
    cover_file: str | None = None      # PNG of the cover for MPRIS (Linux only, when asked for)


def read_cover_and_format(file_path):
    """(cover QImage or None, (bits, sample rate) or None) from one mutagen read of `file_path`.
    Never raises: a broken tag only means "no picture"."""
    info = None
    try:
        from mutagen import File as MutagenFile
        audio = MutagenFile(file_path)
        if audio is None:
            return None, None
        ai = getattr(audio, "info", None)
        bits = getattr(ai, "bits_per_sample", None)
        rate = getattr(ai, "sample_rate", None)
        info = (bits if isinstance(bits, int) and bits > 0 else None,
                rate if isinstance(rate, int) and rate > 0 else None)
        art_data = None
        tags = getattr(audio, "tags", None)
        pics = []
        try:
            from mutagen.id3 import ID3
            if isinstance(tags, ID3):
                pics = tags.getall("APIC")     # covers saved as "APIC:Cover", "APIC:Front" and so on
        except Exception:          # noqa: BLE001
            pics = []
        if pics:
            front = [p for p in pics if getattr(p, "type", None) == 3]
            art_data = (front or pics)[0].data
        elif tags is not None and 'APIC:' in tags:
            art_data = tags['APIC:'].data
        elif hasattr(audio, 'pictures') and len(audio.pictures) > 0:
            art_data = audio.pictures[0].data
        elif tags is not None and 'covr' in tags:
            art_data = bytes(tags['covr'][0])
        if art_data:
            image = QImage.fromData(art_data)
            if not image.isNull():
                return image, info
    except Exception:          # noqa: BLE001 - a broken tag only means "no picture"
        log.debug("No album art for %s", file_path, exc_info=True)
    return None, info


def save_cover_png(image, key, folder=None):
    """Save `image` scaled to COVER_PX as a PNG for the Linux media panel; returns its path or None."""
    if image is None or image.isNull():
        return None
    folder = folder or os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    target = os.path.join(folder, f"almp-cover-{os.getpid()}-{abs(hash(key)) % 10**8}.png")
    try:
        small = image.scaled(COVER_PX, COVER_PX, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        return target if small.save(target, "PNG") else None
    except Exception:          # noqa: BLE001 - no picture for the panel then
        log.debug("Cover not saved for the media panel", exc_info=True)
        return None


def read_track_info(file_path, want_tags=False, want_cover_file=False):
    """Everything the window needs about the playing file, read in one go (runs on the worker thread)."""
    image, fmt = read_cover_and_format(file_path)
    tags = audio_tags(file_path) if want_tags else {}      # second open is served from the OS cache
    cover_file = save_cover_png(image, file_path) if want_cover_file else None
    return TrackInfo(file_path, image, fmt, tags, cover_file)


class TrackInfoReader(QObject):
    """One worker thread; the newest request wins. `ready(TrackInfo)` arrives on the window thread."""
    ready = pyqtSignal(object)
    _finished = pyqtSignal(object)      # worker -> window thread (queued: the receiver lives there)

    def __init__(self, parent=None, read=None, cache_size=CACHE_SIZE):
        super().__init__(parent)
        self._read = read or read_track_info
        self._cache: OrderedDict[str, TrackInfo] = OrderedDict()
        self._cache_size = cache_size
        self._lock = threading.Lock()
        self._wanted = None            # (path, want_tags, want_cover_file) still to read, newest only
        self._wake = threading.Event()
        self._thread = None
        self._closed = False
        self._files = []               # cover PNGs made for the media panel, deleted by close()
        self._finished.connect(self._store)

    def cached(self, path):
        info = self._cache.get(path)
        if info is not None:
            self._cache.move_to_end(path)
        return info

    def request(self, path, want_tags=False, want_cover_file=False):
        """Return the cached result for `path` at once, or start reading it and return None."""
        info = self.cached(path)
        if info is not None and (info.tags or not want_tags) and (info.cover_file or not want_cover_file
                                                                   or info.image is None):
            return info
        with self._lock:
            if self._closed:
                return None
            self._wanted = (path, want_tags, want_cover_file)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="almp-trackinfo", daemon=True)
                self._thread.start()
        self._wake.set()
        return None

    def _run(self):
        while True:
            self._wake.wait()
            with self._lock:
                self._wake.clear()
                job, self._wanted = self._wanted, None
                if self._closed:
                    return
            if job is None:
                continue
            try:
                info = self._read(*job)
            except Exception:          # noqa: BLE001 - never let the worker die
                log.warning("Reading the track's details failed: %s", job[0], exc_info=True)
                info = TrackInfo(job[0])
            with self._lock:
                if self._closed:
                    return                     # the window closed while the drive was being read
            try:
                self._finished.emit(info)
            except RuntimeError:               # the window is already gone
                return

    def _store(self, info):
        if self._closed:
            return
        if info.cover_file:
            self._files.append(info.cover_file)
        self._cache[info.path] = info
        self._cache.move_to_end(info.path)
        while len(self._cache) > self._cache_size:
            _, old = self._cache.popitem(last=False)
            if old.cover_file and old.cover_file in self._files:
                self._files.remove(old.cover_file)
                _remove_quietly(old.cover_file)
        self.ready.emit(info)

    def close(self):
        """Stop the worker (it is a daemon, so a read stuck on a dead drive never holds up closing) and
        delete the cover PNGs made for the media panel."""
        with self._lock:
            self._closed = True
        self._wake.set()
        for f in self._files:
            _remove_quietly(f)
        self._files.clear()
        self._cache.clear()


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass

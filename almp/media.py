# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""File types ALMP plays, and reading/writing M3U and PLS playlists. No Qt here."""
import locale
import os
import re
import sys
import urllib.parse

from .logsetup import log

AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".wav", ".aac", ".m4a", ".ogg", ".oga", ".opus", ".wma",
    ".aiff", ".aif", ".aifc", ".ape", ".alac", ".amr", ".awb", ".mp2", ".mp1",
    ".mpa", ".ac3", ".eac3", ".dts", ".wv", ".mka", ".mpc", ".tta", ".spx",
    ".caf", ".au", ".snd", ".m4r", ".m4b", ".weba", ".ra", ".dsf", ".dff",
}
VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".mpeg", ".mpg", ".mpe",
    ".m4v", ".3gp", ".3g2", ".ts", ".m2ts", ".mts", ".m2t", ".tp", ".trp",
    ".vob", ".ogv", ".ogm", ".flv", ".f4v", ".rm", ".rmvb", ".asf", ".divx",
    ".xvid", ".dv", ".mxf", ".qt", ".wtv", ".dvr-ms", ".amv", ".nsv", ".ivf",
}
SUPPORTED_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS
PLAYLIST_EXTENSIONS = {".m3u", ".m3u8", ".pls"}


def file_ext(name):
    """Lower-case extension with the dot ('' if none). Faster than pathlib for 100,000 names.
    '.dvr-ms' is the only two-part one ALMP knows, and it has a single dot, so splitext is enough."""
    return os.path.splitext(name)[1].lower()


# Full-width punctuation ("｜", "＂", "？", "：" ...) that download tools put into file names
# instead of the characters Windows does not allow. "Segoe UI" has none of them, and with Qt's
# GDI font list Qt then searched every installed font: 6.3 s per text style with 6,674 font
# families (about 14 s in all: the window froze right after opening such a file). They are shown
# as their ordinary ASCII twins; the file itself is never renamed.
_SCREEN_MAP = {cp: cp - 0xFEE0 for cp in range(0xFF01, 0xFF5F)}
_SCREEN_MAP[0x3000] = 0x20                     # full-width space


def screen_text(text):
    """`text` as ALMP draws it: full-width ASCII forms replaced by plain ASCII."""
    return text.translate(_SCREEN_MAP) if text else text


def is_media_name(name):
    return file_ext(name) in SUPPORTED_EXTENSIONS


def is_audio_path(path):
    ext = file_ext(path)
    return ext in AUDIO_EXTENSIONS or ext == CUE_EXTENSION


# ------------------------------------------------------------------ 8.6.0: .cue album sheets
# An album ripped as one file (album.flac) with a cue sheet (album.cue) next to it: ALMP lists the
# .cue INSTEAD of the big file, so the album appears once and mpv shows the songs as chapters
# (seek-bar marks, Ctrl+Left / Ctrl+Right). Only a sheet that names exactly ONE audio file that is in
# the same folder takes over; any other sheet is ignored and the files are listed as before.
CUE_EXTENSION = ".cue"
_CUE_FILE_LINE = re.compile(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', re.IGNORECASE | re.MULTILINE)
_CUE_MAX_BYTES = 256 * 1024


def _cue_text(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def cue_file_names(text):
    """The file names a cue sheet's FILE lines name, in order (without folders)."""
    names = []
    for m in _CUE_FILE_LINE.finditer(text or ""):
        name = (m.group(1) or m.group(2) or "").strip()
        if name:
            names.append(name.replace("\\", "/").rsplit("/", 1)[-1])
    return names


def cue_audio_file(cue_path, folder_files=None, read=None):
    """The one audio file in the same folder that this .cue plays, or None when the sheet names no file,
    several files, a file that is not there, or something that is not music.
    `folder_files` (optional): the folder's files already listed, to avoid asking the disk again."""
    try:
        if read is None:
            with open(cue_path, "rb") as f:
                data = f.read(_CUE_MAX_BYTES)
        else:
            data = read(cue_path)
    except OSError:
        return None
    written = cue_file_names(_cue_text(data) if isinstance(data, bytes) else data)
    names = set(n.lower() for n in written)
    if len(names) != 1:
        return None
    wanted = names.pop()
    folder = os.path.dirname(cue_path)
    if folder_files is None:
        try:
            folder_files = [os.path.join(folder, n) for n in os.listdir(folder)]
        except OSError:
            return None
    for path in folder_files:
        if os.path.basename(path).lower() == wanted:
            return path if file_ext(path) in AUDIO_EXTENSIONS else None     # e.g. a CD image (.bin)
    if os.path.exists(os.path.join(folder, written[0])):
        return None                     # the sheet's own file is there but is not music (a CD image)
    music = [p for p in folder_files if file_ext(p) in AUDIO_EXTENSIONS]
    # Rips often name "album.wav" in the sheet while the folder holds "album.flac"; mpv then opens the file
    # with the same name and another extension, so ALMP does too (only when exactly one fits).
    stem = os.path.splitext(wanted)[0]
    same = [p for p in music if os.path.splitext(os.path.basename(p))[0].lower() == stem]
    return same[0] if len(same) == 1 else None


def apply_cue_sheets(files, cues, read=None):
    """One folder's media files with each album file that a .cue sheet plays replaced by that sheet
    (the .cue takes the album file's place in the order). Sheets that do not fit are left out."""
    if not cues:
        return files
    replace = {}
    for cue in sorted(cues):
        target = cue_audio_file(cue, files, read)
        if target is not None and target not in replace:
            replace[target] = cue
    if not replace:
        return files
    log.debug("Cue sheets used instead of their album files: %d", len(replace))
    return [replace.get(p, p) for p in files]


def source_file(path):
    """The file that holds the sound: for a .cue, its album file (for album art and tags); else the path."""
    if file_ext(path) == CUE_EXTENSION:
        return cue_audio_file(path) or path
    return path


def display_title(path):
    """A file's name without its extension, as the media controls show it. Trailing dots and spaces
    are dropped ("Tangled.2010..mp4" -> "Tangled.2010"; found on the Mint PC's sound applet)."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.rstrip(". ") or stem


def audio_tags(path):
    """{"title", "artist", "album"} from a music file's tags (only those it has). One small read with
    mutagen; never raises."""
    out = {}
    try:
        from mutagen import File as MutagenFile
        audio = MutagenFile(path, easy=True)
        tags = (audio.tags or {}) if audio is not None else {}
        for key in ("title", "artist", "album"):
            values = tags.get(key)
            text = str(values[0]).strip() if values else ""
            if text:
                out[key] = text
    except Exception:          # noqa: BLE001 - no tags is fine
        log.debug("No tags read from %s", path, exc_info=True)
    return out


def audio_artist(path):
    """The artist tag of a music file, or None."""
    return audio_tags(path).get("artist")


def decode_playlist_bytes(raw, fallback_encoding=None):
    """Playlists from Windows Media Player, Winamp and older tools are often in the old Windows
    ("ANSI") code page instead of UTF-8. Try UTF-8 (with or without BOM) first, then fall back."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    if fallback_encoding is None:
        fallback_encoding = "mbcs" if sys.platform == "win32" else (locale.getpreferredencoding(False) or "cp1252")
    for enc in (fallback_encoding, "cp1252"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1")


def _playlist_entry_to_path(line, base):
    if line.lower().startswith("file:"):
        parsed = urllib.parse.urlparse(line)
        p = parsed.path
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            p = "//" + parsed.netloc + p          # file://server/share/song.mp3
        p = urllib.parse.unquote(p)
        if re.match(r"/[A-Za-z]:", p):            # file:///C:/Music/song.mp3
            p = p[1:]
        return os.path.normpath(p)
    entry = line if os.path.isabs(line) else os.path.join(base, line)
    return os.path.normpath(entry)


def read_playlist_file(path, fallback_encoding=None):
    """Existing local media files listed in an M3U/M3U8/PLS file (anything else is skipped)."""
    out = []
    base = os.path.dirname(path)
    is_pls = path.lower().endswith(".pls")
    try:
        with open(path, "rb") as f:
            text = decode_playlist_bytes(f.read(), fallback_encoding)
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if is_pls:
                if not line.lower().startswith("file"):
                    continue
                line = line.split("=", 1)[-1].strip()
            entry = _playlist_entry_to_path(line, base)
            if file_ext(entry) in SUPPORTED_EXTENSIONS and os.path.isfile(entry):
                out.append(entry)
    except Exception:          # noqa: BLE001 - a broken playlist must not stop the import
        log.exception("Could not read playlist %s", path)
    return out


def write_playlist_file(path, files):
    """.m3u8 is UTF-8 by definition. Plain .m3u gets a UTF-8 BOM so other players
    do not show accented names as garbage."""
    encoding = "utf-8" if path.lower().endswith(".m3u8") else "utf-8-sig"
    with open(path, "w", encoding=encoding, newline="\n") as f:
        f.write("#EXTM3U\n")
        for item in files:
            f.write(item + "\n")

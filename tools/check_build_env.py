"""8.7.0: check that the build uses the pinned versions, and record what went into it.

    python tools/check_build_env.py [--dll runtime/mpv-2.dll] [--info BUILD-INFO.txt] [--allow-unpinned]

Compares the installed packages with requirements-build.txt (lines for this system only), then prints
(and writes to --info) Python, Nuitka, PyQt6, Qt, python-mpv and mutagen versions and the SHA-256 of
the bundled libmpv. Exit code 1 when a pin is not met (unless --allow-unpinned). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import platform
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON_PINS = {"win32": "3.15"}        # major.minor of the release build's Python (and CI's)
LINE = re.compile(r'^\s*([A-Za-z0-9_.\-]+)\s*==\s*([^;\s]+)\s*(?:;\s*sys_platform\s*==\s*"([^"]+)")?\s*$')


def read_pins(path, plat=None):
    """{normalized name: version} for the lines that apply to `plat` (sys.platform by default)."""
    plat = plat or sys.platform
    pins = {}
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = LINE.match(line)
        if not m:
            raise ValueError(f"not a pin: {raw!r}")
        name, version, only = m.groups()
        if only and only != plat:
            continue
        pins[norm(name)] = version
    return pins


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def installed(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def mismatches(pins, lookup=installed):
    """[(name, wanted, found)] for every pin that is not met."""
    return [(n, v, lookup(n)) for n, v in sorted(pins.items()) if lookup(n) != v]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def qt_version():
    try:
        from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
        return QT_VERSION_STR, PYQT_VERSION_STR
    except Exception:          # noqa: BLE001 - reported as unknown
        return "?", "?"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--requirements", default=str(ROOT / "requirements-build.txt"))
    ap.add_argument("--dll", help="libmpv to record (runtime/mpv-2.dll on Windows)")
    ap.add_argument("--info", help="also write the lines to this file (BUILD-INFO.txt, shipped in the zip)")
    ap.add_argument("--allow-unpinned", action="store_true")
    a = ap.parse_args(argv)
    pins = read_pins(a.requirements)
    bad = mismatches(pins)
    want_py = PYTHON_PINS.get(sys.platform)
    have_py = ".".join(platform.python_version_tuple()[:2])
    if want_py and have_py != want_py:
        bad.append(("python", want_py, have_py))
    qt, pyqt = qt_version()
    lines = [
        f"Python: {platform.python_version()} ({platform.architecture()[0]}, {sys.platform})",
        f"Nuitka: {installed('nuitka') or '?'}",
        f"PyQt6: {pyqt} (Qt {qt})",
        f"python-mpv: {installed('python-mpv') or '?'}",
        f"mutagen: {installed('mutagen') or '?'}",
    ]
    if a.dll:
        dll = Path(a.dll)
        lines.append(f"libmpv: {dll.name} SHA-256 {sha256(dll)} ({dll.stat().st_size:,} bytes)"
                     if dll.is_file() else f"libmpv: {dll} MISSING")
    lines.append("Pins (requirements-build.txt): " + ("all met" if not bad else "NOT MET: " + ", ".join(
        f"{n} {found or 'missing'} (wanted {want})" for n, want, found in bad)))
    text = "\n".join(lines)
    print(text)
    if a.info:
        Path(a.info).write_text(text + "\n", encoding="utf-8")
    if bad and not a.allow_unpinned:
        print("ERROR: the build environment does not match requirements-build.txt "
              "(install the pins, or pass --allow-unpinned for a test build only)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

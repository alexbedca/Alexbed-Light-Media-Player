# Alexbed Light Media Player (ALMP)
# Copyright (C) 2026 Alexander Bediako
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic clean-up of ALMP's own leftover files (8.5.0). Runs once per start, in the background, after
the window is open, so start-up is not slower. Only ALMP's own files, by name, inside ALMP's Data folder:

  * shader-cache/shader_*: the prepared shaders mpv keeps so sharpening starts faster. Files not written
    for SHADER_MAX_AGE_DAYS are deleted, and if the folder is still over SHADER_MAX_BYTES the oldest go
    first. A deleted shader is simply prepared again the next time (about 3 s once).
  * almp.log / almp.log.1: normally deleted when ALMP closes; a log kept after an error (or in "Keep the
    last run" mode) is deleted once it is LOG_MAX_AGE_DAYS old. The log is also never larger than
    256 KB plus one older copy (logsetup).

Nothing else is touched: no other names, no symlinks, no folders outside Data.
"""
import time
from pathlib import Path

from .logsetup import LOG_NAME, log

SHADER_MAX_AGE_DAYS = 60
SHADER_MAX_BYTES = 16 * 1024 * 1024
LOG_MAX_AGE_DAYS = 14
DAY = 24 * 3600


def _own_files(folder, prefix=None, names=None):
    out = []
    try:
        for p in Path(folder).iterdir():
            if p.is_symlink() or not p.is_file():
                continue
            if (prefix and p.name.startswith(prefix)) or (names and p.name in names):
                st = p.stat()
                out.append((p, st.st_mtime, st.st_size))
    except OSError:
        pass
    return out


def prune_shader_cache(folder, now=None, max_age_days=SHADER_MAX_AGE_DAYS, max_bytes=SHADER_MAX_BYTES):
    """Returns the number of files deleted."""
    now = time.time() if now is None else now
    files = sorted(_own_files(folder, prefix="shader_"), key=lambda f: f[1])      # oldest first
    removed = 0
    keep = []
    for p, mtime, size in files:
        if now - mtime > max_age_days * DAY and _unlink(p):
            removed += 1
        else:
            keep.append((p, mtime, size))
    total = sum(size for _p, _m, size in keep)
    for p, _mtime, size in keep:
        if total <= max_bytes:
            break
        if _unlink(p):
            removed += 1
            total -= size
    return removed


def prune_old_logs(folder, now=None, max_age_days=LOG_MAX_AGE_DAYS):
    """Deletes almp.log / almp.log.1 that were last written more than max_age_days ago."""
    now = time.time() if now is None else now
    removed = 0
    for p, mtime, _size in _own_files(folder, names=(LOG_NAME, LOG_NAME + ".1")):
        if now - mtime > max_age_days * DAY and _unlink(p):
            removed += 1
    return removed


def _unlink(p):
    try:
        p.unlink()
        return True
    except OSError:
        return False


def run_cleanup(data_dir, log_dir):
    """The start-up clean-up (called in a background thread). Never raises."""
    try:
        shaders = prune_shader_cache(Path(data_dir) / "shader-cache")
        logs = prune_old_logs(log_dir)
        if shaders or logs:
            log.info("Clean-up: removed %d old shader file(s) and %d old log file(s)", shaders, logs)
    except Exception:          # noqa: BLE001 - clean-up must never disturb ALMP
        log.debug("Clean-up skipped", exc_info=True)

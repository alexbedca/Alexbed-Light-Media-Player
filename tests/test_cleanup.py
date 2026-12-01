"""ALMP 8.5.0: automatic clean-up of ALMP's own leftovers (shader cache, old logs)."""
import os
import time

from almp.cleanup import DAY, prune_old_logs, prune_shader_cache, run_cleanup


def _file(path, size, age_days, now):
    path.write_bytes(b"x" * size)
    t = now - age_days * DAY
    os.utime(path, (t, t))
    return path


def test_old_shaders_go_and_the_size_is_capped(tmp_path):
    now = time.time()
    old = _file(tmp_path / "shader_old", 100, 90, now)
    new = _file(tmp_path / "shader_new", 100, 1, now)
    mine = _file(tmp_path / "my-notes.txt", 100, 400, now)           # not ALMP's: never touched
    assert prune_shader_cache(tmp_path, now=now) == 1
    assert not old.exists() and new.exists() and mine.exists()
    a = _file(tmp_path / "shader_a", 600, 3, now)                     # oldest of the three
    b = _file(tmp_path / "shader_b", 600, 2, now)
    c = _file(tmp_path / "shader_c", 600, 1, now)
    assert prune_shader_cache(tmp_path, now=now, max_bytes=1000) == 2   # 1900 -> 1300 -> 700 bytes
    assert not a.exists() and not b.exists() and c.exists() and new.exists()


def test_only_old_logs_are_removed(tmp_path):
    now = time.time()
    old = _file(tmp_path / "almp.log.1", 10, 30, now)
    fresh = _file(tmp_path / "almp.log", 10, 0, now)                  # this run's log stays
    other = _file(tmp_path / "other.log", 10, 300, now)
    assert prune_old_logs(tmp_path, now=now) == 1
    assert not old.exists() and fresh.exists() and other.exists()


def test_cleanup_never_raises_and_skips_missing_folders(tmp_path):
    run_cleanup(tmp_path / "nope", tmp_path / "nope-either")          # nothing there: no error


def test_symlinks_are_left_alone(tmp_path):
    now = time.time()
    target = _file(tmp_path / "elsewhere.bin", 10, 400, now)
    cache = tmp_path / "cache"
    cache.mkdir()
    try:
        (cache / "shader_link").symlink_to(target)
    except (OSError, NotImplementedError):
        return                                                         # no symlink rights on this PC
    assert prune_shader_cache(cache, now=now) == 0 and target.exists()

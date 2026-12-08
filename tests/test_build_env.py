"""8.7.0: the release build checks its pinned versions and records them (tools/check_build_env.py)."""
import sys

from conftest import ROOT

sys.path.insert(0, str(ROOT / "tools"))
import check_build_env as cbe  # noqa: E402


def test_pins_follow_the_platform_markers():
    win = cbe.read_pins(ROOT / "requirements-build.txt", "win32")
    lin = cbe.read_pins(ROOT / "requirements-build.txt", "linux")
    assert win["pyqt6-qt6"] == lin["pyqt6-qt6"] == "6.12.0"            # the same Qt everywhere
    assert win["python-mpv"] == lin["python-mpv"] and win["mutagen"] == lin["mutagen"]
    assert "nuitka" in win and "nuitka" in lin and "pyqt6" in win and "pyqt6" in lin


def test_mismatch_is_reported(tmp_path):
    req = tmp_path / "r.txt"
    req.write_text('a==1.0\nb==2.0 ; sys_platform == "linux"\n# comment\n', encoding="utf-8")
    pins = cbe.read_pins(req, "win32")
    assert pins == {"a": "1.0"}
    found = {"a": "1.1"}
    assert cbe.mismatches(pins, found.get) == [("a", "1.0", "1.1")]
    assert cbe.mismatches(pins, {"a": "1.0"}.get) == []


def test_records_the_libmpv_hash(tmp_path, capsys):
    dll = tmp_path / "mpv-2.dll"
    dll.write_bytes(b"abc")
    info = tmp_path / "BUILD-INFO.txt"
    req = tmp_path / "r.txt"
    req.write_text("", encoding="utf-8")
    cbe.main(["--requirements", str(req), "--dll", str(dll), "--info", str(info), "--allow-unpinned"])
    text = info.read_text(encoding="utf-8")
    assert "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD" in text   # sha256("abc")
    assert "Python:" in text and "Qt " in text


def test_every_build_script_checks_the_pins_and_leaves_out_pil_and_tls():
    for name in ("Build-ALMP.bat", "Build-ALMP-Linux.sh", ".github/workflows/build.yml"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "check_build_env.py" in text, name
        for module in ("PIL", "ssl", "_ssl", "_hashlib"):
            assert f"--nofollow-import-to={module}" in text, (name, module)
    for name in ("ci.yml", "build.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert 'python-version: "3.15"' in text and "requirements-build.txt" in text, name

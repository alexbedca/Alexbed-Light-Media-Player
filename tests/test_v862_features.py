"""ALMP 8.6.2: interface size "Automatic" makes the whole app bigger on a TV from the start."""
import os

from almp import screensize
from almp.settings import DEFAULTS, SCALE_CHOICES, effective_settings


def _edid(cm=(121, 68), dtd_mm=(1209, 680)):
    e = bytearray(128)
    e[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    e[21], e[22] = cm
    if dtd_mm:
        e[54], e[55] = 0x02, 0x3A                                   # a pixel clock: a timing, not text
        w, h = dtd_mm
        e[66], e[67], e[68] = w & 0xFF, h & 0xFF, ((w >> 8) << 4) | (h >> 8)
    return bytes(e)


def test_ui_scale_for_screen_uses_the_tv_rule():
    assert screensize.ui_scale_for_screen(527, 296) == 1.0          # Alexander's 24" monitors
    assert screensize.ui_scale_for_screen(700, 394) == 1.0          # 31.6": a 32" monitor
    assert screensize.ui_scale_for_screen(1209, 680) == 1.5         # a 55" TV (the Media PC)
    assert screensize.ui_scale_for_screen(800, 335) == 1.0          # 34" ultrawide
    assert screensize.ui_scale_for_screen(160, 90) == 1.5           # only the shape: a TV / AV receiver
    assert screensize.ui_scale_for_screen(16, 9) == 1.5             # (the Media PC's LG home theater)
    assert screensize.ui_scale_for_screen(160, 100) == 1.5
    assert screensize.ui_scale_for_screen(154, 86) == 1.0           # a real 7" screen is not "shape only"
    assert screensize.ui_scale_for_screen(0, 0) == 1.0              # nothing reported: normal size


def test_edid_size():
    assert screensize.edid_size_mm(_edid()) == (1209, 680)          # the exact size in mm wins
    assert screensize.edid_size_mm(_edid(dtd_mm=None)) == (1210, 680)   # else the size in cm
    assert screensize.edid_size_mm(_edid(cm=(0, 0), dtd_mm=None)) is None
    assert screensize.edid_size_mm(b"\x00" * 128) is None           # not EDID
    assert screensize.edid_size_mm(b"") is None


def _drm(tmp_path, outputs):
    for name, status, edid in outputs:
        d = tmp_path / name
        d.mkdir()
        (d / "status").write_text(status + "\n", encoding="ascii")
        (d / "edid").write_bytes(edid)
    (tmp_path / "card0").mkdir()                                    # the card itself is not an output
    return str(tmp_path)


def test_linux_reads_the_one_connected_screen(tmp_path):
    drm = _drm(tmp_path, [("card0-HDMI-A-1", "connected", _edid()),
                          ("card0-DP-1", "disconnected", b"")])
    assert screensize.linux_screen_mm(drm) == (1209, 680)


def test_linux_with_several_screens_or_none_is_unknown(tmp_path):
    drm = _drm(tmp_path, [("card0-HDMI-A-1", "connected", _edid()),
                          ("card0-eDP-1", "connected", _edid(cm=(34, 19), dtd_mm=(344, 193)))])
    assert screensize.linux_screen_mm(drm) is None                  # which one ALMP opens on is not known
    assert screensize.linux_screen_mm(str(tmp_path / "missing")) is None


def test_automatic_is_the_default_and_a_users_choice_wins(monkeypatch):
    assert DEFAULTS["ui_scale"] == "auto" and SCALE_CHOICES[0][1] == "auto"
    assert effective_settings({})["ui_scale"] == "auto"             # never chose: Automatic
    assert effective_settings({"ui_scale": "auto"})["ui_scale"] == "auto"
    assert effective_settings({"ui_scale": 1.0})["ui_scale"] == 1.0    # chose Normal: stays Normal, also on a TV
    assert effective_settings({"ui_scale": 1.25})["ui_scale"] == 1.25
    monkeypatch.setattr(screensize, "_cache", {"scale": 1.5})
    assert screensize.resolve_ui_scale("auto") == 1.5
    assert screensize.resolve_ui_scale(1.0) == 1.0
    assert screensize.resolve_ui_scale("junk") == 1.0


def test_automatic_ui_scale_reads_the_screen_once(monkeypatch):
    calls = []
    monkeypatch.setattr(screensize, "_cache", {})
    monkeypatch.setattr(screensize, "screen_info", lambda platform=None: (calls.append(1) or (1209, 680), "test", None))
    assert screensize.automatic_ui_scale() == 1.5
    assert screensize.automatic_ui_scale() == 1.5 and len(calls) == 1
    monkeypatch.setattr(screensize, "_cache", {})
    monkeypatch.setattr(screensize, "screen_info", lambda platform=None: (None, "test", None))
    assert screensize.automatic_ui_scale() == 1.0                   # unknown: normal size


def test_fullscreen_on_a_tv_lands_at_about_twice_not_three_times():
    # With the whole app at 1.5x on a 1080p TV, Qt reports a logical height of 720, so the fullscreen TV size
    # adds 1.33x: 2x in all, as in 8.6.1. It must not multiply 1.5 by 2.
    from almp.logic import tv_scale
    fs = min(2.0, tv_scale("auto", True, 1080 / 1.5, 55.0))
    assert abs(fs * 1.5 - 2.0) < 0.01


def test_screen_size_is_never_read_from_the_network_or_written():
    src = open(screensize.__file__, encoding="utf-8").read()
    for word in ("socket", "urllib", "http", "requests", "open(os.path.join(path, \"edid\"), \"w"):
        assert word not in src
    assert os.path.basename(screensize.__file__) == "screensize.py"


def test_media_pc_lg_home_theater_edid_counts_as_a_tv(tmp_path):
    # Real EDID values read from the Media PC (HDMI-A-1, "LG-BDHT"): 16 x 9 cm, timing size 160 x 90 mm.
    drm = _drm(tmp_path, [("card1-HDMI-A-1", "connected", _edid(cm=(16, 9), dtd_mm=(160, 90))),
                          ("card1-VGA-1", "disconnected", b"")])
    size = screensize.linux_screen_mm(drm)
    assert size == (160, 90) and screensize.ui_scale_for_screen(*size) == 1.5


def test_describe_screen_says_what_was_decided():
    d = screensize.describe_screen
    assert d((527, 296), "EDID", 1.0) == ('Screen: 527 x 296 mm = 24" -> monitor; from EDID. '
                                          'Interface size Automatic = 100%.')
    assert "only the shape" in d((160, 90), "EDID", 1.5) and "-> TV" in d((160, 90), "EDID", 1.5)
    assert "= 150%" in d((160, 90), "EDID", 1.5)
    assert '55" -> TV' in d((1209, 680), "EDID", 1.5)
    assert "ultrawide" in d((800, 335), "x", 1.0)
    assert "no size" in d(None, "x", 1.0) and "not believable" in d((5000, 3000), "x", 1.0)


def test_edid_name():
    e = bytearray(_edid())
    e[72:90] = bytes([0, 0, 0, 0xFC, 0]) + b"SAMSUNG\n     "
    assert screensize.edid_name(bytes(e)) == "SAMSUNG"
    assert screensize.edid_name(_edid()) == ""


def _receiver_edid(maker="YMH", name=b"RX-V685", cm=(0, 0)):
    e = bytearray(_edid(cm=cm, dtd_mm=None))
    v = 0
    for ch in maker:
        v = (v << 5) | (ord(ch) - 64)
    e[8], e[9] = v >> 8, v & 0xFF
    e[72:90] = bytes([0, 0, 0, 0xFC, 0]) + (name + b"\n" + b" " * 13)[:13]
    return bytes(e)


def test_edid_maker_code():
    assert screensize.edid_maker(_receiver_edid("YMH")) == "YMH"
    assert screensize.edid_maker(_receiver_edid("SAM", b"SAMSUNG")) == "SAM"
    assert screensize.edid_maker(b"junk") == ""


def test_an_av_receiver_without_a_size_counts_as_a_tv():
    assert screensize.ui_scale_for_edid(None, _receiver_edid("YMH", b"RX-V685")) == 1.5       # Yamaha
    assert screensize.ui_scale_for_edid(None, _receiver_edid("DON", b"AVR-X1700H")) == 1.5   # Denon
    assert screensize.ui_scale_for_edid(None, _receiver_edid("ABC", b"DENON-AVR")) == 1.5    # by name
    assert screensize.ui_scale_for_edid(None, _receiver_edid("SAM", b"SAMSUNG")) == 1.0      # no size, a TV maker: 100%
    assert screensize.ui_scale_for_edid(None, None) == 1.0
    assert "an AV receiver" in screensize.describe_screen(None, "EDID", 1.5, _receiver_edid())


def test_a_receivers_reported_size_is_ignored_but_monitors_keep_theirs():
    # A receiver has no screen: whatever size it sends means nothing (the offline PC's Yamaha sent 480 x 270 mm).
    assert screensize.ui_scale_for_edid((527, 296), _receiver_edid("YMH", b"YAMAHA")) == 1.5
    # Real screens keep their own size: a 24" monitor 100%, a 60" TV 150%, shape only 150%.
    assert screensize.ui_scale_for_edid((527, 296), _receiver_edid("SAM", b"LF24T450F")) == 1.0
    assert screensize.ui_scale_for_edid((1330, 750), _receiver_edid("SAM", b"SAMSUNG")) == 1.5
    assert screensize.ui_scale_for_edid((160, 90), None) == 1.5


def test_alexanders_yamaha_rx_v379_with_no_size_is_a_tv():
    # The offline PC: CRU lists "YMH31AD - RX-V379 (active)", the receiver's own EDID, size 0.
    e = _receiver_edid("YMH", b"RX-V379", cm=(0, 0))
    assert screensize.edid_size_mm(e) is None and screensize.edid_maker(e) == "YMH"
    assert screensize.ui_scale_for_edid(screensize.edid_size_mm(e), e) == 1.5
    line = screensize.describe_screen(None, 'EDID YMH31AD ("RX-V379")', 1.5, e)
    assert "an AV receiver" in line and 'YMH31AD ("RX-V379")' in line and "= 150%" in line


# ------------------------------------------------------------------ Alexander's rule: Automatic first, a choice wins

def _saved(tmp_path):
    import json
    p = tmp_path / "settings.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def test_rule_1_first_start_and_old_files_are_automatic():
    assert effective_settings({})["ui_scale"] == "auto"                            # first start
    assert effective_settings({"volume": 40, "shuffle": True})["ui_scale"] == "auto"   # old file, never chose
    assert effective_settings({})["large_buttons"] == "auto"


def test_rule_2_a_picked_size_is_kept_and_detection_never_overrides_it(tmp_path, monkeypatch):
    from almp import settings
    monkeypatch.setattr(settings, "SETTINGS_DIR", tmp_path)
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    for picked in (1.0, 1.25, 1.5, 2.0):
        settings.update_settings(ui_scale=picked)
        s = effective_settings(settings.load_settings())                            # a restart / an update
        assert s["ui_scale"] == picked
        for detected in (1.0, 1.5):                                                 # monitor or TV detected
            monkeypatch.setattr(screensize, "_cache", {"scale": detected})
            assert screensize.resolve_ui_scale(s["ui_scale"]) == picked             # Normal on a TV stays Normal


def test_rule_3_picking_automatic_again_detects_again(tmp_path, monkeypatch):
    from almp import settings
    monkeypatch.setattr(settings, "SETTINGS_DIR", tmp_path)
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    settings.update_settings(ui_scale=1.0)
    settings.update_settings(ui_scale="auto")
    assert _saved(tmp_path)["ui_scale"] == "auto"
    s = effective_settings(settings.load_settings())
    monkeypatch.setattr(screensize, "_cache", {"scale": 1.5})
    assert screensize.resolve_ui_scale(s["ui_scale"]) == 1.5


def test_rule_4_tv_size_in_fullscreen_keeps_the_choice(tmp_path, monkeypatch):
    from almp import settings
    from almp.logic import tv_scale
    monkeypatch.setattr(settings, "SETTINGS_DIR", tmp_path)
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    for picked, on_tv, on_monitor in (("auto", 2.0, 1.0), ("always", 2.0, 2.0), ("never", 1.0, 1.0)):
        settings.update_settings(large_buttons=picked)
        s = effective_settings(settings.load_settings())
        assert s["large_buttons"] == picked
        assert tv_scale(s["large_buttons"], True, 1080, 55.0) == on_tv
        assert tv_scale(s["large_buttons"], True, 1080, 23.8) == on_monitor


from test_v824_features import qapp, qt, win  # noqa: E402,F401  (shared window fixtures)


@qt
def test_settings_window_saves_automatic_and_numbers(win, monkeypatch):  # noqa: F811
    from almp import settings
    monkeypatch.setattr(screensize, "_cache", {"scale": 1.5, "report": "x"})
    win.save_ui_scale(1.0)
    assert settings.load_settings()["ui_scale"] == 1.0 and win.settings["ui_scale"] == 1.0
    win.save_ui_scale("auto")
    assert settings.load_settings()["ui_scale"] == "auto" and win.settings["ui_scale"] == "auto"
    dlg = win.show_settings()
    assert dlg.scale.currentText() == "Automatic (bigger on a TV)"
    dlg.close()


# ------------------------------------------------------------------ the offline PC: Yamaha RX-V379 in SAM03EA

def _yamaha_in_samsung_key():
    # Real values from the About line: registry SAM03EA, name "RX-V379", size 480 x 270 mm (22", made up).
    e = bytearray(_receiver_edid("SAM", b"RX-V379", cm=(48, 27)))
    e[54], e[55] = 0x02, 0x3A
    e[66], e[67], e[68] = 480 & 0xFF, 270 & 0xFF, ((480 >> 8) << 4) | (270 >> 8)
    return bytes(e)


def test_offline_pc_yamaha_name_with_a_made_up_size_is_a_tv():
    e = _yamaha_in_samsung_key()
    assert screensize.edid_maker(e) == "SAM" and screensize.edid_size_mm(e) == (480, 270)
    assert screensize.ui_scale_for_edid((480, 270), e) == 1.5            # was 100% in the 3c0ecf7 test build
    assert screensize.is_tv((480, 270), e) is True
    line = screensize.describe_screen((480, 270), 'EDID SAM03EA ("RX-V379")', 1.5, e)
    assert "480 x 270 mm ignored" in line and 'AV receiver ("RX-V379")' in line and "= 150%" in line


def test_receiver_model_names():
    for name in (b"RX-V379", b"RX-A2080", b"AVR-X1700H", b"SR6015", b"NR1711", b"TX-NR686", b"VSX-934",
                 b"STR-DH790"):
        assert screensize.is_av_receiver(_receiver_edid("ABC", name)), name
    for name in (b"LF24T450F", b"SAMSUNG", b"DELL U2419H", b"LG ULTRAGEAR", b"VS247", b"SR"):
        assert not screensize.is_av_receiver(_receiver_edid("ABC", name)), name
    assert screensize.ui_scale_for_edid((527, 296), _receiver_edid("SAM", b"LF24T450F")) == 1.0
    assert screensize.is_tv((527, 296), _receiver_edid("SAM", b"LF24T450F")) is False
    assert screensize.is_tv(None, None) is None


@qt
def test_fullscreen_uses_almps_own_tv_decision_on_the_main_screen(win, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QSize
    screen = win.screen()
    monkeypatch.setattr(type(screen), "physicalSize", lambda self: QSize(480, 270))   # what Windows/Qt said
    monkeypatch.setattr(screensize, "_cache", {"scale": 1.5, "is_tv": True, "report": "x"})
    monkeypatch.setattr("almp.ui.QGuiApplication.primaryScreen", staticmethod(lambda: screen))
    win.settings["large_buttons"] = "auto"
    win._is_fullscreen = True
    win._apply_tv_mode()
    assert win._fs_scale > 1.0                       # big, although Qt's size said "22-inch monitor"
    monkeypatch.setattr(screensize, "_cache", {"scale": 1.0, "is_tv": False, "report": "x"})
    win._apply_tv_mode()
    assert win._fs_scale == 1.0
    win._is_fullscreen = False
    win._apply_tv_mode()


# ------------------------------------------------------------------ order: receiver, CRU override, EDID, Windows

def _sized_edid(name, mm, maker="SAM"):
    e = bytearray(_receiver_edid(maker, name, cm=(mm[0] // 10, mm[1] // 10)))
    e[54], e[55] = 0x02, 0x3A
    e[66], e[67], e[68] = mm[0] & 0xFF, mm[1] & 0xFF, ((mm[0] >> 8) << 4) | (mm[1] >> 8)
    return bytes(e)


def test_pick_edid_order():
    receiver = _yamaha_in_samsung_key()                                  # base: RX-V379, 480 x 270
    cru = _sized_edid(b"SAMSUNG", (1280, 720))                            # Alexander's CRU edit: 58"
    plain = _sized_edid(b"LF24T450F", (527, 296))
    assert screensize.pick_edid(receiver, cru) == ("EDID", receiver)     # a receiver always wins -> TV
    assert screensize.pick_edid(plain, cru) == ("EDID override", cru)    # a believable override comes first
    assert screensize.pick_edid(plain, _sized_edid(b"X", (0, 0))) == ("EDID", plain)   # no size in it: base
    assert screensize.pick_edid(plain, None) == ("EDID", plain)
    assert screensize.pick_edid(None, None) is None
    which, e = screensize.pick_edid(plain, cru)
    assert screensize.ui_scale_for_edid(screensize.edid_size_mm(e), e) == 1.5   # 58" -> TV


def test_windows_made_up_size_is_recognised():
    assert screensize.is_made_up_windows_size((508, 286), (1920, 1080))
    assert screensize.is_made_up_windows_size((677, 381), (2560, 1440))
    assert not screensize.is_made_up_windows_size((527, 296), (1920, 1080))     # a real 24" monitor
    assert not screensize.is_made_up_windows_size(None, (1920, 1080))


@qt
def test_apply_now_is_always_clickable(win, monkeypatch):  # noqa: F811
    monkeypatch.setattr(screensize, "_cache", {"scale": 1.0, "report": "x", "is_tv": False})
    dlg = win.show_settings()
    dlg._scale_changed(0, save=False)                                     # Automatic, same size as running
    assert dlg.apply_scale.isEnabled()
    dlg.close()


# ------------------------------------------------------------------ no double scaling (Windows 150% + ALMP 150%)

def test_automatic_never_doubles_the_systems_own_scaling():
    assert screensize.extra_scale(1.5, 1.0) == 1.5            # Windows 100% on a TV: ALMP adds 150%
    assert screensize.extra_scale(1.5, 1.5) == 1.0            # the offline PC: Windows 150% already (was 225%)
    assert screensize.extra_scale(1.5, 1.25) == 1.2
    assert screensize.extra_scale(1.5, 2.0) == 1.0            # never smaller than the system's own size
    assert screensize.extra_scale(1.0, 1.5) == 1.0            # a monitor stays as Windows shows it
    line = screensize.describe_screen((1280, 720), "EDID override", 1.5, None, 1.5)
    assert "Windows already scales this screen to 150%, ALMP adds 100%" in line


def test_automatic_ui_scale_uses_the_system_scale(monkeypatch):
    monkeypatch.setattr(screensize, "_cache", {})
    monkeypatch.setattr(screensize, "screen_info", lambda platform=None: ((1280, 720), "EDID override", None))
    monkeypatch.setattr(screensize, "system_display_scale", lambda platform=None: 1.5)
    assert screensize.automatic_ui_scale() == 1.0 and screensize.detected_tv() is True


@qt
def test_playlist_buttons_never_cut_their_text(win, qapp):  # noqa: F811
    win.set_playlist_panel(True)
    win.splitter.setSizes([1000, 100])                         # squeeze the playlist panel
    qapp.processEvents()
    for b in (win.add_media_button, win.clear_playlist_button, win.remove_from_list_button):
        assert b.width() >= b.sizeHint().width(), b.text()

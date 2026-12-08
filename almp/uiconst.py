"""Constants the main window and its parts (almp/win_*.py) share. 8.7.0: moved out of ui.py."""
import sys
from pathlib import Path

from . import platform_win as pw

APP_EXE_PATH = pw.resolve_app_exe_path()
BIN = pw.bin_name()          # 'Recycle Bin' on Windows, 'Trash' on Linux
# Windows: WASAPI exclusive. Linux: straight to a chosen ALSA device, or PipeWire's exclusive mode.
EXCLUSIVE_AUDIO_SUPPORTED = sys.platform == "win32" or sys.platform.startswith("linux")
LINUX_AUTOSTART_DIR = Path.home() / ".config" / "autostart"
LINUX_DESKTOP_FILE = LINUX_AUTOSTART_DIR / "almp.desktop"
CHUNK_ROWS = 5000            # rows added to the list per event-loop turn (about 5-15 ms of work)
ICON_PX = 18

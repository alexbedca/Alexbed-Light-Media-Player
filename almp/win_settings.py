"""What the Settings window, Help and About call on the main window (one setter per option), the Windows/Linux registration options and Run at Startup. 8.7.0: moved out of ui.py unchanged."""
import os
import sys
import threading

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

from . import platform_linux as pl
from . import platform_win as pw
from . import winidentity
from .dialogs import AboutDialog, HelpDialog, SettingsDialog, describe_engine
from .logsetup import log
from .paths import get_app_icon_path, is_compiled
from .player import set_prop, subtitle_background_options
from .screensize import resolve_ui_scale
from .settings import update_settings
from .uiconst import APP_EXE_PATH, LINUX_AUTOSTART_DIR, LINUX_DESKTOP_FILE


class SettingsCallbacksMixin:
    """Part of MediaWindow (almp/ui.py); uses the window's own fields."""

    def show_help(self):
        with self._modal():
            dlg = HelpDialog(self)
            dlg.exec()
            dlg.deleteLater()

    def show_shortcuts(self):
        with self._modal():
            dlg = HelpDialog(self, start_tab=1)
            dlg.exec()
            dlg.deleteLater()

    def show_about(self):
        with self._modal():
            dlg = AboutDialog(self, describe_engine(self.player))
            dlg.exec()
            dlg.deleteLater()

    def show_settings(self):
        """Settings is NOT modal (8.2.6): its changes apply at once, and a modal window blocked every
        button of the player. In fullscreen the control bar stayed on screen but ignored the mouse,
        so even the close button did nothing while Settings was open. Only one is open at a time."""
        if self._is_fullscreen:
            self._on_fs_activity()
        dlg = self._settings_dialog
        if dlg is not None:
            dlg.showNormal()
            dlg.raise_()
            dlg.activateWindow()
            return dlg
        guard = self._modal()          # keeps the pointer and the fullscreen controls visible
        guard.__enter__()
        dlg = SettingsDialog(self)
        dlg.setModal(False)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        def closed(_result=0):
            if self._settings_dialog is dlg:
                self._settings_dialog = None
                guard.__exit__(None, None, None)
                if self._is_fullscreen and not self._closing:
                    self.video.setFocus()

        dlg.finished.connect(closed)
        dlg.destroyed.connect(closed)
        self._settings_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def set_simple_setting(self, key, value):
        self.settings[key] = value
        update_settings(**{key: value})

    def save_ui_scale(self, value):
        value = "auto" if value == "auto" else float(value)
        self.settings["ui_scale"] = value
        update_settings(ui_scale=value)
        if abs(resolve_ui_scale(value) - self.running_scale) > 0.01:
            self._status("Interface size saved. It changes when ALMP restarts (Settings > Apply now).")

    def restart_for_new_size(self):
        """Close and start again (the size can only change at start). The playlist is not kept."""
        self._restart_requested = True
        self.close()

    def can_register_with_windows(self):
        return pw.can_register(APP_EXE_PATH)

    def folder_verb_installed(self):
        return pw.folder_verb_installed()

    # Linux port: app-menu entry and default player through a .desktop file (platform_linux.py)
    def can_register_with_desktop(self):
        return pl.can_register(APP_EXE_PATH)

    def desktop_entry_installed(self):
        return pl.desktop_entry_installed()

    def set_desktop_entry(self, on):
        if on:
            ok, details = pl.install_desktop_entry(APP_EXE_PATH, icon=get_app_icon_path())
        else:
            ok, details = pl.remove_desktop_entry()
        if ok:
            self._status("ALMP is now in the app menu and in Open With." if on
                         else "ALMP was removed from the app menu.")
        else:
            self._status("Could not change the app menu entry: " + details)
        return ok

    def make_default_player(self):
        if sys.platform.startswith("linux"):
            ok, details = pl.install_desktop_entry(APP_EXE_PATH, icon=get_app_icon_path(), make_default=True)
            self._status("ALMP is now the default player for audio and video files." if ok
                         else "Could not make ALMP the default player: " + details)
            return
        ok, details = pw.register_default_player(APP_EXE_PATH)
        if not ok:
            with self._modal():
                QMessageBox.warning(self, "Default player", "ALMP could not register itself with Windows.\n\n" + details)
            return
        with self._modal():
            QMessageBox.information(
                self, "Default player",
                "ALMP is now in Windows' list of players.\n\n"
                "ONE LAST STEP (Windows asks you to do it yourself): on the page that opens now,\n"
                "  - Windows 11: click \"Set default\" at the top;\n"
                "  - Windows 10: click \"Set this program as default\".\n\n"
                "If you move the ALMP folder later, press this button again.")
        pw.open_default_apps_settings()
        self._status("ALMP was added to Windows' Default apps.")

    def remove_default_player(self):
        ok, details = pw.unregister_default_player()
        self._status("ALMP was removed from Windows' Default apps." if ok else "Could not remove: " + details)

    def start_menu_entry_installed(self):
        return winidentity.installed()

    def set_start_menu_entry(self, on):
        """8.6.3: the Start-menu shortcut that makes Windows show ALMP's name in its media pop-up."""
        ok, details = winidentity.set_shortcut(APP_EXE_PATH, on)
        if ok:
            self.settings["start_menu_entry"] = bool(on)      # off stays off: never added again at start
            update_settings(start_menu_entry=bool(on))
            self._status("ALMP is now in the Start menu; Windows shows its name in the media pop-up."
                         if on else "ALMP was removed from the Start menu.")
        else:
            self._status("Could not change the Start-menu entry: " + details)
        return ok

    def set_folder_verb(self, on):
        ok, details = pw.set_folder_verb(APP_EXE_PATH, on)
        if ok:
            self._status('"Play with ALMP" and "Add to ALMP playlist" are now in the right-click menu.' if on
                         else 'The ALMP right-click menu entries were removed.')
        else:
            self._status("Could not change the folder menu: " + details)
        return ok

    def set_subtitle_scale(self, value):
        self.settings["subtitle_scale"] = float(value)
        update_settings(subtitle_scale=float(value))
        set_prop(self.player, "sub-scale", float(value))

    def set_show_subtitles(self, on, announce=True):
        """Settings > Subtitles > Show subtitles, and Off / a track in the subtitles menu (same setting,
        remembered between runs, default off)."""
        on = bool(on)
        self.settings["show_subtitles"] = on
        update_settings(show_subtitles=on)
        set_prop(self.player, "sub-visibility", on)
        if announce:
            self._status("Subtitles are shown." if on else "Subtitles are hidden.")

    def pick_subtitle(self, track_id):
        self._safe_set_mpv_prop("sid", track_id)
        self.set_show_subtitles(True)

    def set_log_mode(self, mode):
        """Settings > Privacy > Log. Used when ALMP closes (and at the next start)."""
        self.settings["log_mode"] = mode
        update_settings(log_mode=mode)

    def set_subtitle_background(self, on):
        self.settings["subtitle_background"] = bool(on)
        update_settings(subtitle_background=bool(on))
        for k, v in subtitle_background_options(on).items():
            set_prop(self.player, k, v)

    def check_startup_state(self):
        if sys.platform == "win32":
            on = pw.WIN_SHORTCUT.exists()
            self._set_startup_box(on)
            if on and is_compiled() and APP_EXE_PATH:
                threading.Thread(target=pw.repair_startup_shortcut, args=(APP_EXE_PATH,), daemon=True).start()
            if is_compiled() and APP_EXE_PATH:
                threading.Thread(target=pw.refresh_menu_entries, args=(APP_EXE_PATH,), daemon=True).start()
                # 8.6.3: Start-menu entry, on by default (not on a USB stick); follows a moved ALMP folder
                threading.Thread(target=winidentity.on_start,
                                 args=(APP_EXE_PATH, bool(self.settings.get("start_menu_entry", True))),
                                 daemon=True).start()
            pw.remove_legacy_run_value()
        else:
            on = False
            if LINUX_DESKTOP_FILE.exists():
                try:
                    on = sys.executable in LINUX_DESKTOP_FILE.read_text(encoding="utf-8")
                except OSError:
                    on = False
            self._set_startup_box(on)

    def _set_startup_box(self, checked):
        self.startup_checkbox.blockSignals(True)
        self.startup_checkbox.setChecked(checked)
        self.startup_checkbox.blockSignals(False)

    def toggle_startup(self, checked):
        if not is_compiled():
            self._set_startup_box(False)
            with self._modal():
                QMessageBox.warning(self, "Notice", "Run at Startup only works in the compiled .exe version.")
            return
        exe_path = APP_EXE_PATH
        if not exe_path or not os.path.isfile(exe_path):
            self._set_startup_box(False)
            with self._modal():
                QMessageBox.warning(self, "Notice", "Could not locate ALMP.exe, so Run at Startup was not changed.")
            return

        if sys.platform == "win32":
            if checked:
                if self._startup_busy:
                    return
                self._startup_busy = True
                self.startup_checkbox.setEnabled(False)
                self._status("Adding ALMP to Windows startup...")
                bridge = self._bridge

                def work():
                    try:
                        ok, details = pw.write_startup_shortcut(exe_path)
                    except Exception as e:          # noqa: BLE001
                        ok, details = False, str(e)
                    try:
                        bridge.startup_done.emit(ok, details)
                    except RuntimeError:
                        pass          # the window was closed meanwhile

                threading.Thread(target=work, daemon=True).start()
            else:
                try:
                    pw.remove_startup_shortcut()
                    self._status("ALMP removed from Windows startup.")
                except OSError as e:
                    log.exception("Could not remove the startup shortcut")
                    self._set_startup_box(True)
                    with self._modal():
                        QMessageBox.critical(self, "Startup Error", f"Could not remove ALMP from Windows startup:\n{e}")
        else:
            try:
                if checked:
                    LINUX_AUTOSTART_DIR.mkdir(parents=True, exist_ok=True)
                    LINUX_DESKTOP_FILE.write_text(
                        "[Desktop Entry]\nType=Application\nName=ALMP\n"
                        f'Exec="{exe_path}"\nTerminal=false\n', encoding="utf-8")
                    self._status("App set to run at Linux startup.")
                else:
                    if LINUX_DESKTOP_FILE.exists():
                        LINUX_DESKTOP_FILE.unlink()
                    self._status("App removed from Linux startup.")
            except OSError as e:
                log.exception("Autostart change failed")
                self._set_startup_box(not checked)
                with self._modal():
                    QMessageBox.critical(self, "Autostart Error", f"Failed to modify startup settings: {e}")

    def _on_startup_result(self, ok, details):
        self._startup_busy = False
        self.startup_checkbox.setEnabled(True)
        if ok:
            self._set_startup_box(True)
            self._status("ALMP will now start when you sign in to Windows.")
            return
        log.warning("Run at Startup failed: %s", details)
        self._set_startup_box(False)
        self._status("Run at Startup could not be turned on.")
        if not self._closing:
            with self._modal():
                QMessageBox.warning(
                    self, "Run at Startup",
                    "Windows did not allow ALMP to add itself to startup, so nothing was changed.\n\n"
                    "This can happen on school or office computers. "
                    "Details were saved in almp.log.")

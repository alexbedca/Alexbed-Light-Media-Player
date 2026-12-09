# Alexbed Light Media Player (ALMP): project notes for Claude

## What this project is
A simple, free, offline media player for Windows built on mpv (libmpv): big clear buttons, dark theme,
high-contrast theme, huge playlists (100,000+ files with a streaming scan and virtual list), search, sleep timer,
media keys, accessibility, TV-size start screen in fullscreen. Portable zip, no installer, no telemetry.

- **Status:** v8.7.1 released 2026-12-09 (Windows + Linux): the fullscreen window is fitted to its screen again
  after an HDMI re-sync changes the TV's scale (`FullscreenOverlay.fit_to_screen`, Windows only; TV-tested by
  Alexander). 8.7.0 (2026-12-08) brought the 5 internal upgrades (background cover/tags, right-click entries left
  alone, smaller pinned build, fullscreen.py, win_*.py mixins). winget: 8.7.0 merged, 8.7.1 PR #501984 and 8.6.3
  PR #500247 open. Public repo https://github.com/alexbedca/Alexbed-Light-Media-Player
  (GPL-3.0-or-later). Release assets: `ALMP-vX.Y.Z-Portable.zip` + Linux tar.gz + SHA-256. Not code-signed.
- **Next:** see `ROADMAP.md` (open items: bigger fullscreen drawer/text for TVs, Scoop submission, follow the
  winget PR; for every release also update the winget manifest: version, URL, SHA-256).
- **Read first:** `README.md` (features, performance numbers, build), `ROADMAP.md`, `docs/release-notes/`,
  `docs/MANUAL-TEST-v8.1.md` (manual Windows test checklist).

## Stack and layout
Python 3.10+ (CI uses 3.13), PyQt6, python-mpv + `runtime\mpv-2.dll`, mutagen. Built with **Nuitka** (standalone).
```
main.py                   only starts the app
almp/__init__.py          __version__ (single source of the version; plain X.Y.Z)
almp/                     logic.py, store.py, naturalsort.py, settings.py, media.py, scanner.py (plain, tested logic);
                          playlist_model.py, player.py (mpv options), ui.py / widgets.py / dialogs.py (window),
                          platform_win.py + smtc.py (Windows-only calls, all guarded), ipc.py (single instance);
                          8.7.0: trackinfo.py (cover/format/tags on a worker thread), fullscreen.py
                          (FullscreenOverlay: bar + drawer, state off/hidden/shown, repair counter),
                          win_audio / win_picture / win_sleep / win_mediacontrols / win_delete / win_settings.py
                          (parts of MediaWindow as mixins, methods moved unchanged), uiconst.py (shared constants)
tests/                    pytest; Qt window tests run offscreen with mpv replaced by a stand-in
tools/                    bench_playlist.py (public benchmark), bench_startup.py (open-time benchmark),
                          make_test_library.py, get_version.py
packaging/                winget + Scoop drafts (not submitted)
runtime/mpv-2.dll         libmpv, NOT committed (git-ignored); needed to run and build
Build-ALMP.bat            Nuitka build -> main.dist\ (log: build.log)
Package-ALMP.bat          -> release\ALMP-vX.Y.Z-Portable.zip + .sha256.txt (with LICENSES\)
Set-/Remove-ALMP-Defaults.bat  shipped in the zip: default-player registration / uninstall (HKCU only)
.github/workflows/ci.yml   ruff + tests on Ubuntu and Windows + short benchmark, every push/PR
.github/workflows/build.yml  manual (workflow_dispatch) portable build with pinned, hash-checked libmpv
```

## Tools for this project
**Project commands**
- Run: `python main.py` (needs `runtime\mpv-2.dll`).
- Tests and lint: `python -m pytest tests` and `ruff check .` (config in `ruff.toml`).
- Benchmark: `python tools/bench_playlist.py --sizes 100000,250000 --disk-sizes 100000 --json my-pc.json`.
- Open time: `python tools/bench_startup.py <video> [--exe main.dist\ALMP.exe] [--runs 5]` (close ALMP first;
  reads the "Start-up: window shown / playing after" lines in `%LOCALAPPDATA%\ALMP\almp.log`).
- Build: `pip install -r requirements-build.txt` (exact pins), then `Build-ALMP.bat` (stops if the pins differ;
  writes versions + libmpv SHA-256 to build.log and BUILD-INFO.txt), then `Package-ALMP.bat`.

**Skills**
- Release: use the claude.ai library skill **`anthropic-skills:almp-release`** (version bump, notes, build, merge,
  GitHub release, cleanup). There is no separate project release skill, to avoid two versions of the same steps.
- Personal skill `alexbed-github-publish` for repo-wide conventions.

**Account tools this project uses** (full list in `~/.claude/CLAUDE.md`)
- `git push` via Git Credential Manager. The `gh` token has **no `workflow` scope**: any change under
  `.github/workflows/` must be pushed with plain `git push`, not through gh.
- `gh` for PRs, releases and CI (`gh run watch`). Work is done on a branch (`release/vX.Y.Z`, `v8.2-tv-mode`, …)
  and merged to `main` through a PR.
- Claude in Chrome for GitHub web-only settings (social preview).

## Linux version (from 8.3.0)
One repo, one version: every release carries `ALMP-vX.Y.Z-Portable.zip` (Windows) AND
`ALMP-vX.Y.Z-Linux-x86_64.tar.gz` (Linux, portable, libmpv bundled in `mpv-libs/`). Details: `docs/LINUX.md`.
- Linux-only code: `platform_linux.py` (Trash, .desktop entry, default player), `mpris.py` (media keys / desktop
  media panel), `x11_theme.py` (dark window frame), exclusive-audio options in `player.py`, `bundle_libs.py`.
  Shared code must stay identical for both systems; every change needs a test (`tests/test_linux_port.py`).
- Build the tarball on Ubuntu 24.04 (glibc 2.39) with `tools/linux-vm/noble_build_env.sh` (chroot) so it runs on
  Mint 22 / Ubuntu 24.04 and newer; `Build-ALMP-Linux.sh` does the Nuitka build and bundling.
- Release checks on Linux: `tools/linux_smoke.py` (28), `tools/linux-vm/built_check.sh` (19) and
  `tools/linux-vm/mouse_check.py` (12, REAL mouse/keys: xdotool on Xorg, uinput on Wayland, python-xlib XTEST
  when xdotool is missing) on one Xorg and one Wayland desktop plus a system without mpv. Test like a person
  (real input) and compare screenshots with Windows (`tools/linux-vm/look_shots.py`).
- Release rule (Alexander): every release with a Windows build first updates his installed copy (back up the old
  version without its Data folder, copy the new one over keeping Data, compare files) and runs the built-app checks
  THERE, before publishing. Never start ALMP.exe from another folder (it re-points the right-click entries).

## Decisions and gotchas
- **8.7.1:** on the TV PC Windows flips the TV between 1.20 (1600x900) and 1.50 (1280x720) across receiver
  re-syncs; ALMP's own 120% is fixed at start, so only the window is re-fitted (no live re-apply of Automatic).
- **8.7.0:** entries (right-click, startup shortcut, Start-menu shortcut) are only re-pointed when the exe they point
  at no longer exists, so a copy elsewhere no longer takes them over. The rule below stays until 8.7.0 is
  installed everywhere (older builds still re-point).
- **Tests that patch module names** must patch the module that uses them since the 8.7.0 split (e.g.
  `win_delete.CustomConfirmDialog`, `win_audio.set_prop`, `win_mediacontrols.LinuxMediaControls`).
- **Never start a copy of the built ALMP.exe outside the installed folder for a test** (e.g. a temp copy):
  at start ALMP re-points Alexander's Explorer right-click entries ("Play with ALMP") to whichever exe runs.
  If it happens, start the installed copy once (it points them back) and check HKCU\Software\Classes. Test
  builds from source (drive scripts) or in the installed copy instead (2026-11-17).
- **Fonts (8.2.8):** Alexander's PC has 6,674 font families. Any character "Segoe UI" lacks makes Qt (GDI font
  list) search all of them: 6.3-6.8 s per text style, window frozen. `QFont.insertSubstitutions` fixes the draw
  but moves the same 6.4 s into every start-up, so it was rejected. Show such text through `screen_text`.
- **Taskbar (8.2.8):** never set an explicit AppUserModelID again: a pin of ALMP.exe then never matches the
  window and Windows shows two buttons. Restarting Explorer can drop a pin made by dragging a shortcut.
- **Media pop-up name (8.6.3):** "Unknown app" comes from having no Start-menu entry, not from the missing
  ID. A plain Start-menu shortcut to ALMP.exe (no ID) shows "Alexbed Light Media Player" + icon with one
  taskbar button (tested 2026-12-02). winidentity.py; ON by default (Alexander, 2026-12-02), not added on
  USB sticks/CDs, unticking saves start_menu_entry=false so it is never re-added. Fixed-ID ideas from ChatGPT/Grok/Gemini (own ID + pin rewrite, HKCU AppUserModelId
  DisplayName, sparse MSIX) were not needed.
- **ReplayGain is Off by default (8.2.7):** in Alexander's library only 9 of 182 folders have real tags;
  with it on, those albums just played quieter. Picture sharpening: FSRCNNX costs a one-off ~3 s shader
  preparation (56 dropped frames) on the GTX 960, then 0 drops; the drop check ignores the first 1.5 s.
- **Fonts and start-up speed (v8.2.2):** Alexander's PC has 9,223 fonts. Qt searches *all* installed fonts for
  (1) its DirectWrite font list, (2) a weight the family lacks, (3) a character the font lacks; each cost
  5-70 s there. So: ALMP sets `QT_QPA_PLATFORM=windows:fontengine=gdi` (unless the user set it), semi-bold uses
  `SEMIBOLD` in `theme.py` ("Segoe UI Semibold" by name, never bare `font-weight: 600` on Windows), and window
  text must not use symbols Segoe UI lacks (no "✓"; use checkable actions). Re-measure with
  `tools/bench_startup.py` after UI/font changes; target: window ~1 s, video playing ~1.5-2 s.
- **Fullscreen freeze (v8.2.3):** Qt 6.12's Windows plugin redraws a hidden title bar
  (`updateCustomTitlebar`) on every maximize/fullscreen in Segoe UI + Segoe Fluent Icons at *Thin* weight;
  with GDI fonts that searched all fonts (6.4 s, once per run). `almp/titlefonts.py` registers in-memory Thin
  copies of the PC's own fonts right after `window.show()` (must be after Qt loaded the family). Dead ends,
  measured: font substitutions, stand-in fonts for missing fallbacks, Qt's emoji/fallback-family APIs,
  `darkmode=` (moves the cost to start-up), `fontengine=freetype` (25 s).
- **Still slow (known, not fixed):** names with emoji or Chinese/Japanese/Korean text freeze the controls
  7-9 s the first time one is drawn (Qt's `populateFamilyAliases` loads every family before fallbacks).
- Debugging Qt freezes: sample the GUI thread's native stack from a second process (dbghelp
  StackWalk64, GIL blocks an in-process sampler) and name Qt6Gui offsets from its export table.
- Known quirk (not fixed): right after ALMP is force-killed, a new start within ~1-2 s can find the stale
  single-instance lock and hand its file to nothing (normal close is fine).
- Performance claims must match `tools/bench_playlist.py` runs; the README states where targets were **not** met
  (window stall 61–148 ms during a 100,000-file scan). Keep that honesty when updating numbers.
- The playlist is a one-column table, not `QListView` (measured ~30× faster to append rows).
- ALMP never remembers the last playlist (fast start); Loop choice is not remembered; "Remove played" is off for
  new installs. These are deliberate.
- Delete on removable/network drives is permanent (no Recycle Bin) and must keep its clear warning.
- `release/`, `main.build/`, `main.dist/`, `*.log`, `*.zip` and `runtime/` are git-ignored.
- Old single-file versions (`main-V7.2*.py`, `main-V7.7.0-DeepSeek.py`, `main-usabke.py`) sit one folder up in
  the parent folder (`..\`) and early builds in `..\..\Media-Player` and `..\..\version Control`.
  They are history only; all work happens in this repo.

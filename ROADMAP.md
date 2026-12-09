# ALMP Roadmap

ALMP is free software for people who just want to press play. This roadmap shows where the project is heading.
Plans can change - open an issue or a discussion if something matters to you.

## Next: v8.6 - picture controls and a faster start in light mode
- [x] Windows light mode: ALMP opens in about 4-5 s instead of about 1 s (dark mode is fine); fixed: the cause was a user-set
      QT_QPA_PLATFORM without fontengine=gdi (and Qt ignoring "," option lists); real light theme: see notes
- [x] Brightness / contrast / gamma in the video right-click menu, with Reset; reset for every new file
- [x] "Deband" checkbox (removes stripes in dark scenes and anime): off by default, switches itself off when
      frames drop (like picture sharpening), so older graphics cards stay smooth
- [x] Frame by frame while paused: `.` next frame, `,` previous frame (also in the video right-click menu)
- [x] Audio and subtitle sync in steps of 0.1 s (video right-click menu) with Reset; reset for every new file
- [x] "Load subtitle file..." (.srt, .ass, .vtt) in the video right-click menu (local files only)
- [x] Click the time to switch between elapsed and remaining time (remembered)
- [x] .cue album sheets (mpv shows the songs as chapters): ONLY if adding a folder with album.flac + album.cue
      lists the album once (no duplicates); otherwise moves to 8.7
- [ ] Narrator check of the main buttons in the release checklist
- [ ] README.txt (the guide inside the zip) checked against README.md for every release

## v8.7.1 (released 2026-12-09) - fullscreen fix for TVs behind an AV receiver
- [x] After an HDMI re-sync Windows changed the TV's scale and the fullscreen window kept its old size (drawer as a
      thin strip, bar below the screen): the window is fitted to its screen again (Windows only); TV-tested

## v8.7.0 (released 2026-12-08) - a sturdier inside
- [x] Cover, sound format and tags read in the background, once per song (almp/trackinfo.py): no freeze at a
      track change on a sleeping disk, USB stick or network share
- [x] A second ALMP copy no longer takes over the right-click entries, startup and Start-menu shortcuts
- [x] Pillow and Python's TLS modules left out of the download; pinned build that writes BUILD-INFO.txt
- [x] Fullscreen bar and drawer in one place with one state and a repair counter (almp/fullscreen.py)
- [x] Main window code split by area into almp/win_*.py (mixins of the same window class)

## Next: v8.8 (ideas, not started)
- [ ] Linux: the close-time log line `Fullscreen overlay repairs this run` says "hidden by Windows" there too;
      reword it to "hidden by the system" (wording only; left out of 8.7.0 so the tested build is the one published)
- [ ] Test the 8.7.0 right-click entry rule with a real second copy (USB stick), and covers on a really slow drive
- [ ] Qt's `tls` plugin (Windows) and `libssl.so.3` / `libcrypto.so.3` (Linux) are still bundled though unused:
      leave them out if the build allows it
- [ ] Interface size Automatic: ask "Is ALMP on a TV?" once when the screen reports nothing useful (remember
      the answer for that screen, changeable in Settings)
- [x] The Windows media pop-up showed "Unknown app" for ALMP: fixed by an optional Start-menu shortcut
      (Settings > Windows, on by default except on USB sticks; no AppUserModelID, pins untouched). Volume mixer name was "mpv":
      now mpv's audio-client-name "Alexbed Light Media Player" (Linux PipeWire too)
- [x] Fullscreen: the playlist drawer or the control bar sometimes did not come back on mouse move (TV PC,
      2026-12-04). Drawer is never narrower than its own minimum (stuck out past the edge at TV size), every
      mouse move re-checks and repairs their place, and a log line says when it had to
- [ ] Windows screen size: also try QueryDisplayConfig when there is no EDID in the registry
- [ ] A long status message (e.g. "Picture sharpening turned off ... frames dropped. Press E ...") runs into the
      time at large sizes and is cut off: shorten it or wrap it

## Done (v8.5.0, 2026-12-01) - TV, chapters, sound, Linux audio
- [x] TV-size fullscreen control bar and playlist drawer (closes the open v8.2.0 item)
- [x] Chapter marks on the seek bar, Previous/Next chapter (Ctrl+Left/Right); A-B repeat (B)
- [x] Sound presets (More bass, Clearer voices, Night), never with Exclusive audio
- [x] Optional "Open the last playlist when ALMP starts" (off by default, loads after the window is open)
- [x] Remote Back button / Backspace in fullscreen; follow Windows Contrast themes
- [x] Linux Exclusive audio: no more 0:00 freezes (16-bit stereo on HDMI; another program playing);
      5.1 films on the right speakers
- [x] Automatic clean-up of ALMP's own leftovers (shader cache, old logs)

## Maybe later
- [ ] HDR: one simple choice (Automatic / Brighter / More detail) instead of tone-mapping curves
- [ ] A short, allow-listed video settings file for power users (picture options only; anything that could
      reach the internet is refused, so ALMP stays offline)
- [ ] Code signing (SignPath reapply) and Scoop submission: not now (Alexander, 2026-12-01)

## Not planned
- Seek-bar thumbnail previews (a second decoder running = lag on older PCs)
- NVIDIA RTX Video Super Resolution and Dolby Vision tuning (one vendor / one OS, heavy testing; not a fit
  for a simple portable player)
- A free mpv.conf (it could switch on mpv's internet features and break the offline promise)

## Done (v8.2.1) - fullscreen fix
- [x] The title bar (minimise, maximise, close) is always back after leaving fullscreen

## Done (v8.2.0) - TV-size start screen
- [x] In fullscreen the start screen (logo, text, Add Files / Add Folder) scales with the screen height, so it is easy
      to read and click on a TV or big monitor. Setting: *Start screen in fullscreen* = Automatic / Always big / Never
- [x] Real-PC test with 100,120 files (see README, Performance)
- [ ] Bigger fullscreen playlist drawer and time/volume text; bold outlined *Add Folder* button for TVs

## Done (v8.1.0) - big playlists, settings, accessibility
- [x] Virtual playlist (one list model, no item per file) and a streaming folder scan: the first track plays at once
- [x] Search over a prepared index; natural sort ("2" before "10"); Play next; Move up/down; sort by name/folder
- [x] Settings window (gear): contrast, interface size with "Apply now", video size, remove played (Off for new
      installs), speed kept for the session, volume normaliser and 150% boost, subtitle size and box, media keys,
      Run at Startup, default player and "Play with ALMP" on folders
- [x] High contrast for every label and the welcome screen; control bar that fits 150-200% on small screens
      (icons, two rows); accessible names; Space/arrows go to the focused control first
- [x] Playlist and video right-click menus; Help and About (version, licence, log folder); version in the title
- [x] Windows media controls (media keys in the background, title in the volume pop-up), with a safe fallback
- [x] Sleep timer: end of track, fade-out, +15 min. Optional resume for files of 20+ minutes (off by default)
- [x] `main.py` split into the `almp/` package; ruff in CI; tests run with real Qt on Linux and Windows
- [x] Public benchmark (`tools/bench_playlist.py`) with measured numbers in the README
- [x] Manual Windows test of the built exe (docs/MANUAL-TEST-v8.1.md) on a PC and an offline PC
- [x] winget submission: microsoft/winget-pkgs PR #488105 (8.2.8, 2026-11-24)
- [ ] Scoop submission (draft in `packaging/scoop`)

## Done (v8.0.1, shipped inside v8.1.0) - safety and reliability
- [x] Delete warns clearly on drives without a Recycle Bin (USB sticks, memory cards, network drives)
- [x] Removed the "Remember Playlist" checkbox that did not work; ALMP always starts clean and removes old v7 history files
- [x] Errors are written to a local log file (`%LOCALAPPDATA%\ALMP\almp.log`) instead of closing ALMP
- [x] Several files opened from Explorer at once all reach the same window; opening a file adds it instead of wiping the playlist
- [x] Click-to-seek, Enter plays the selected item, visible keyboard focus, fullscreen pointer stays visible over dialogs
- [x] Old "ANSI" `.m3u` playlists load correctly; licence texts included in the zip
- [x] Build version comes from `main.py`; workflow inputs pinned
- [x] High contrast on/off button on the control bar; three-way loop (Off / One / All, key `L`), not remembered between runs

## Done (v8.0.0)
- [x] Starts clean: no remembered position or playlist, lower memory use
- [x] Save playlist as M3U, sleep timer (pause or close), high-contrast theme
- [x] Delete to the Recycle Bin (on drives without one, a warning was added in v8.0.1); delete works in fullscreen without leaving it
- [x] Previous goes back; first-run welcome screen
- [x] Tested with a 10,000-file library and a 3,500-song real library
- [x] Build and package scripts; GitHub Actions workflow (run by hand) with a pinned libmpv

## Done (v7.2.0)
- [x] Modern dark interface, floating fullscreen controls, playlist search
- [x] Large playlists load in batches (window stays responsive)
- [x] Set-as-default script, single-window mode, remembered settings
- [x] GPL-3.0 licence, third-party notices, honest documentation

## Next: v8.2 - trust and reach
- [ ] Settings: make the window show the Windows options without scrolling on small screens (already moved up in 8.1)
- [ ] Fullscreen start screen: larger buttons for TVs and big screens
- [ ] Code signing: the free SignPath Foundation application was declined for now (not enough public visibility yet).
      Grow the project's visibility and reapply later, or choose another route (see SIGNING.md)
- [ ] Build releases only from Actions; attest builds (GitHub artifact attestations)
- [ ] Host a copy of the exact libmpv/FFmpeg source next to each release (today: a written offer, see THIRD-PARTY-NOTICES.txt)
- [ ] Microsoft Store (MSIX) listing; submit the winget and Scoop manifests
- [ ] Translations: route all texts through one function, then community languages
- [x] Album art loaded off the window thread (slow USB/network drives) - 8.7.0, almp/trackinfo.py
- [ ] "Keep on top" and a simple layout preset

## Later
- [ ] Optional installer (after signing)
- [ ] Translations by the community
- [ ] Switch to PySide6 (LGPL) so the project can be offered under more permissive terms

## Principles
Free forever. No ads, no tracking, no accounts. Works offline. Simple first.

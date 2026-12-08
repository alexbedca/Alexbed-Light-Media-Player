@echo off
setlocal
cd /d "%~dp0"
echo Build started %date% %time% > build.log
python --version >> build.log 2>&1
python -m nuitka --version >> build.log 2>&1
if not exist runtime\mpv-2.dll (echo ERROR: runtime\mpv-2.dll missing >> build.log & exit /b 1)
REM 8.7.0: the pinned versions (requirements-build.txt) must be installed; the versions and the SHA-256 of
REM the bundled libmpv go into build.log and BUILD-INFO.txt (Package-ALMP.bat puts that file in the zip).
python tools\check_build_env.py --dll runtime\mpv-2.dll --info BUILD-INFO.txt >> build.log 2>&1
if errorlevel 1 (echo ERROR: build environment does not match requirements-build.txt, see build.log >> build.log & exit /b 1)

REM The version is read from __version__ in almp\__init__.py (plain X.Y.Z only), so it is set in one place.
set "VER="
for /f "usebackq delims=" %%v in (`python tools\get_version.py`) do set "VER=%%v"
if not defined VER (echo ERROR: could not read the version from almp\__init__.py >> build.log & exit /b 1)
echo Version %VER% >> build.log

python -m nuitka --standalone --enable-plugin=pyqt6 --windows-console-mode=disable --lto=yes --nofollow-import-to=PIL --nofollow-import-to=ssl --nofollow-import-to=_ssl --nofollow-import-to=_hashlib --windows-icon-from-ico=icon.ico --include-data-file=icon.ico=icon.ico --include-data-file=icon.png=icon.png --include-data-file=runtime/mpv-2.dll=runtime/mpv-2.dll --include-data-file=shaders-builtin/FSRCNNX_x2_16-0-4-1.glsl=shaders-builtin/FSRCNNX_x2_16-0-4-1.glsl --include-package=almp --output-filename=ALMP.exe --assume-yes-for-downloads --company-name=Alexbed --product-name="Alexbed Light Media Player" --file-description="Alexbed Light Media Player" --file-version=%VER%.0 --product-version=%VER%.0 main.py >> build.log 2>&1
set "RC=%errorlevel%"
echo Build finished errorlevel %RC% %date% %time% >> build.log
exit /b %RC%

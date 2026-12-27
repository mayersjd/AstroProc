@echo off
rem Removes this copy of AstroProc; your photos, results (_processed) and the photo library stay, and so do your
rem gear, site and preset files unless you add --my-files. It lists what goes, with sizes, and asks once; --dry-run
rem only lists it. Close AstroProc first. The uninstaller runs with uv's Python, outside the AstroProc folder, and
rem this folder goes a few seconds after the window closes.
setlocal
cd /d "%~dp0.."
set "UVEXE="
where uv >nul 2>nul && set "UVEXE=uv"
if not defined UVEXE if exist "%USERPROFILE%\.local\bin\uv.exe" set "UVEXE=%USERPROFILE%\.local\bin\uv.exe"
if not defined UVEXE if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UVEXE=%USERPROFILE%\.cargo\bin\uv.exe"
if not defined UVEXE (
  echo uv wasn't found, so there's no Python to run the uninstaller. The install guide says how to remove
  echo AstroProc by hand: https://github.com/mayersjd/AstroProc/blob/main/_tools/docs/INSTALL.md#uninstalling-astroproc
  pause
  exit /b 2
)
set "ASTROPROC_UNINSTALL_FROM=%~dp0"
set "ASTROPROC_UNINSTALL_PAUSE=1"
set "UV_PYTHON_DOWNLOADS=never"
"%UVEXE%" run --python 3.13 --no-project _tools\uninstall_all.py %* & exit /b

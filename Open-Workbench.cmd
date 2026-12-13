@echo off
setlocal DisableDelayedExpansion
set "entry=%~dp0maintenance\portable.py"
set "runtime=%~dp0Runtime"
if exist "%~dp0workbench_server.py" (
  set "entry=%~dp0portable.py"
  set "runtime=%~dp0Runtime-31411-a1"
)
if exist "%~dp0workbench\current\edition.json" (
  set "entry=%~dp0workbench\current\portable.py"
  set "runtime=%~dp0workbench\Runtime-31411-a1"
)
if exist "%~dp0current\edition.json" (
  set "entry=%~dp0current\portable.py"
  set "runtime=%~dp0Runtime-31411-a1"
)
if exist "%~dp0edition.json" set "runtime=%~dp0..\Runtime-31411-a1"
if exist "%runtime%\pythonw.exe" (
  start "" "%runtime%\pythonw.exe" -B -X utf8 "%entry%"
  exit /b
)
python -B -X utf8 "%entry%"
if errorlevel 1 (
  echo Workbench unavailable. Open MANUAL.html or use the complete Windows kit.
  pause
  exit /b 1
)

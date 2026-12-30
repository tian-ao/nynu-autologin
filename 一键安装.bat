@echo off
setlocal EnableExtensions
set "DIR=%~dp0"
set "PYEXE="

for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do if not defined PYEXE set "PYEXE=%%P"
if not defined PYEXE (
  for /f "delims=" %%P in ('python -c "import sys;print(sys.executable)" 2^>nul') do if not defined PYEXE set "PYEXE=%%P"
)
if not defined PYEXE (
  if exist "%DIR%python\python.exe" set "PYEXE=%DIR%python\python.exe"
)
if not defined PYEXE (
  echo [ERROR] Python 3 not found.
  echo Install Python 3 from https://www.python.org/downloads/
  echo or copy the "python" folder from campus-autologin into this folder.
  pause
  exit /b 1
)

echo Using Python: %PYEXE%
if not exist "%DIR%config.json" (
  "%PYEXE%" "%DIR%nynu_autologin.py" --setup
)
"%PYEXE%" "%DIR%nynu_autologin.py" --install
"%PYEXE%" "%DIR%nynu_autologin.py"
echo.
echo Setup finished. Restart your PC or reconnect NYNU-WLAN to test.
pause

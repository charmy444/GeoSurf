@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call :create_env
if not exist ".venv\Scripts\python.exe" exit /b 1
if not exist ".venv\geosurf-installed-v2" (
  ".venv\Scripts\python.exe" -m pip install -r requirements-web.txt || exit /b 1
  type nul > ".venv\geosurf-installed-v2"
)
".venv\Scripts\python.exe" -m geosurf_project %*
exit /b %errorlevel%

:create_env
py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 (
  py -3.12 -m venv .venv
  exit /b
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv
  exit /b
)
python -c "import sys; sys.exit(sys.version_info[:2] < (3, 12))" >nul 2>nul
if not errorlevel 1 (
  python -m venv .venv
  exit /b
)
echo Install Python 3.12 from python.org and run start.cmd again.
exit /b 1

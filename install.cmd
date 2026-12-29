@echo off
setlocal
cd /d "%~dp0"
set "GEMINI_API_KEY="
set "GOOGLE_API_KEY="
set "PYTHONNOUSERSITE=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if exist ".venv\Scripts\python.exe" goto check
py -3.12 -V >nul 2>&1
if errorlevel 1 goto direct
py -3.12 -m venv .venv
if errorlevel 1 exit /b 1
goto check
:direct
if not exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
  echo Please install CPython 3.12 x64 or create .venv manually as described in README.md.
  exit /b 1
)
"%LocalAppData%\Programs\Python\Python312\python.exe" -m venv .venv
if errorlevel 1 exit /b 1
:check
".venv\Scripts\python.exe" -I -B -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 (
  echo Use Python 3.12 x64. The existing environment was not replaced.
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -B -X utf8 check_demo.py
if errorlevel 1 exit /b 1
echo Checking scores against the competition v12 export...
".venv\Scripts\python.exe" -B -X utf8 verify_scores.py
if errorlevel 1 exit /b 1
echo Ready. Run start.cmd or start_local.cmd.
exit /b 0

@echo off
setlocal
cd /d "%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
title TRACE AI Analyst - Google AI Studio
if not exist ".venv\Scripts\python.exe" (
  echo Run install.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B -X utf8 -c "import sys,os,runpy;sys.path.insert(0,os.getcwd());runpy.run_path('app.py',run_name='__main__')" --setup --open --record-check
if errorlevel 1 pause

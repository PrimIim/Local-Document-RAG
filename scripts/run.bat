@echo off
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
if not exist "runtime\python\python.exe" (
  echo Run 01_INSTALL.bat first.
  exit /b 1
)
"runtime\python\python.exe" -X utf8 rag_cli.py %*
exit /b %errorlevel%

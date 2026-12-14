@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*
set "RAG_EXIT=%errorlevel%"
if not "%RAG_EXIT%"=="0" echo Installation failed. Read the error above and README_EN.md / README_RU.md.
if not defined RAG_NO_PAUSE pause
exit /b %RAG_EXIT%

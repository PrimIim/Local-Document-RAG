@echo off
setlocal
call "%~dp0scripts\run.bat" search %*
set "RAG_EXIT=%errorlevel%"
if not defined RAG_NO_PAUSE pause
exit /b %RAG_EXIT%

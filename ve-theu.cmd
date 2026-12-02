@echo off
setlocal
"%~dp0runtime\python.exe" -B -X utf8 "%~dp0ve_theu.py" %*
exit /b %errorlevel%

@echo off
rem Vibe2 on Windows: double-click to set up and start. Runs vibe2.ps1 (which uses WSL).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0vibe2.ps1" %*
if errorlevel 1 pause

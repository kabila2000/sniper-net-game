@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py sniper_net_updater.py
) else (
  python sniper_net_updater.py
)
if errorlevel 1 pause

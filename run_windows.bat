@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python -u termenal_eye.py
) else (
    py -u termenal_eye.py
)
if errorlevel 1 pause

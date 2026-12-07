@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
rem Schreibt den aktuellen Datenstand nach webapp\data.json.
rem Danach in Claude sagen: "WebApp-Daten veroeffentlichen".
"%~dp0python\python.exe" "%~dp0app\export_web.py"
pause

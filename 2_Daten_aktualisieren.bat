@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0python\python.exe" (
  echo Bitte zuerst "1_Setup.bat" ausfuehren.
  pause
  exit /b 1
)
set PYTHONIOENCODING=utf-8
rem 1. neuesten Stand von GitHub holen (falls verbunden), 2. aktualisieren,
rem 3. WebApp-Daten exportieren, 4. zu GitHub hochladen (falls verbunden)
"%~dp0python\python.exe" "%~dp0app\sync.py" holen
"%~dp0python\python.exe" "%~dp0app\update.py" %*
"%~dp0python\python.exe" "%~dp0app\export_web.py"
"%~dp0python\python.exe" "%~dp0app\sync.py" senden
pause

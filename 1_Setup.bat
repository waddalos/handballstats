@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\setup.ps1"
if errorlevel 1 (
  echo.
  echo FEHLER beim Setup. Bitte Internetverbindung pruefen und erneut starten.
  pause
  exit /b 1
)
echo.
echo Lade jetzt die Spieldaten ...
set PYTHONIOENCODING=utf-8
"%~dp0python\python.exe" "%~dp0app\update.py"
echo.
echo Fertig. Die Auswertung startet mit "3_Auswertung_starten.bat".
pause

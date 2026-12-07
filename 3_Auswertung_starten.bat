@echo off
cd /d "%~dp0"
if not exist "%~dp0python\pythonw.exe" (
  echo Bitte zuerst "1_Setup.bat" ausfuehren.
  pause
  exit /b 1
)
rem Startet die Auswertung unsichtbar im Hintergrund. Sie beendet sich selbst,
rem sobald der Browser-Tab geschlossen wird. Protokoll: data\auswertung.log
start "" "%~dp0python\pythonw.exe" "%~dp0app\launcher.py"

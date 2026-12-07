@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
rem Gleicht die Datenbank mit GitHub ab - z. B. nach dem Zusammenfuehren von Spielerinnen
rem in der Verwaltung. Holt den neuesten Stand, exportiert die WebApp-Daten und laedt alles hoch.
"%~dp0python\python.exe" "%~dp0app\sync.py" holen
"%~dp0python\python.exe" "%~dp0app\export_web.py"
"%~dp0python\python.exe" "%~dp0app\sync.py" senden
pause

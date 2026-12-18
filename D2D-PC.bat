@echo off
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw "%~dp0D2D-PC.pyw"
) else (
  echo pythonw not found. Please install Python 3 and add it to PATH.
  pause
)

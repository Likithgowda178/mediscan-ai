@echo off
rem Double-click to open the MediScan AI Launcher window.
cd /d "%~dp0"
where pyw >nul 2>nul && ( start "" pyw -3 "launcher\mediscan_launcher.py" & exit /b )
where pythonw >nul 2>nul && ( start "" pythonw "launcher\mediscan_launcher.py" & exit /b )
if exist "backend\.venv\Scripts\pythonw.exe" (
    start "" "backend\.venv\Scripts\pythonw.exe" "launcher\mediscan_launcher.py"
    exit /b
)
echo Python 3.12+ was not found. Install it from https://www.python.org/downloads/ and tick "Add to PATH".
pause

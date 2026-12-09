@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "main.py"
) else if exist "..\Crashing-RDP Versión 2.0\.venv\Scripts\pythonw.exe" (
    start "" "..\Crashing-RDP Versión 2.0\.venv\Scripts\pythonw.exe" "main.py"
) else (
    start "" pythonw "main.py"
)

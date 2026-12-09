@echo off
cd /d "%~dp0"
echo Compilando Crashing-RDP.exe (Version 2.5) portable...
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "Crashing-RDP.spec"
) else if exist "..\Crashing-RDP Versión 2.0\.venv\Scripts\python.exe" (
    "..\Crashing-RDP Versión 2.0\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "Crashing-RDP.spec"
) else (
    python -m PyInstaller --noconfirm --clean "Crashing-RDP.spec"
)
echo.
if exist "dist\Crashing-RDP.exe" (
    echo OK: dist\Crashing-RDP.exe listo!
) else (
    echo ERROR al compilar.
)
pause

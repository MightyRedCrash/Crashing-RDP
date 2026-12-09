@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Crashing Games - Instalador de Certificado de Confianza
echo ============================================================
echo.

if not exist "%~dp0Crashing-Games-CodeSigning.cer" (
    echo [ERROR] No se encontro Crashing-Games-CodeSigning.cer en esta carpeta.
    pause
    exit /b 1
)

echo [1/3] Instalando certificado en Entidades de certificacion raiz de confianza (usuario actual)...
certutil -user -addstore Root "%~dp0Crashing-Games-CodeSigning.cer"
if errorlevel 1 (
    echo [ERROR] No se pudo instalar en Root.
    pause
    exit /b 1
)

echo.
echo [2/3] Instalando certificado en Editores de confianza (usuario actual)...
certutil -user -addstore TrustedPublisher "%~dp0Crashing-Games-CodeSigning.cer"
if errorlevel 1 (
    echo [ERROR] No se pudo instalar en TrustedPublisher.
    pause
    exit /b 1
)

echo.
echo [3/3] Desbloqueando archivos descargados (MotW)...
if exist "%~dp0Crashing-RDP.exe" (
    powershell -NoProfile -Command "Unblock-File -Path '%~dp0Crashing-RDP.exe' -ErrorAction SilentlyContinue"
)

echo.
echo Listo! Windows en este equipo ahora confia en la firma digital de Crashing Games.
echo Ya podes ejecutar Crashing-RDP.exe sin advertencias.
echo.
pause

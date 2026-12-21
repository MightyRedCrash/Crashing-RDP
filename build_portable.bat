@echo off
cd /d "%~dp0"
echo Compilando Crashing-RDP.exe (Version 2.6.1 - Crashing Games) portable...
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "Crashing-RDP.spec"
) else if exist "..\Crashing-RDP Versión 2.0\.venv\Scripts\python.exe" (
    "..\Crashing-RDP Versión 2.0\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "Crashing-RDP.spec"
) else (
    python -m PyInstaller --noconfirm --clean "Crashing-RDP.spec"
)
echo.
if exist "dist\Crashing-RDP\Crashing-RDP.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$c = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Where-Object { $_.Subject -like 'CN=Crashing Games*' } | Sort-Object NotAfter -Descending | Select-Object -First 1; if ($c) { Set-AuthenticodeSignature -FilePath 'dist\Crashing-RDP\Crashing-RDP.exe' -Certificate $c -HashAlgorithm SHA256 -TimestampServer 'http://timestamp.digicert.com' | Out-Null; if (Test-Path 'dist\Crashing-RDP\_internal\app\native\RdpHost.exe') { Set-AuthenticodeSignature -FilePath 'dist\Crashing-RDP\_internal\app\native\RdpHost.exe' -Certificate $c -HashAlgorithm SHA256 -TimestampServer 'http://timestamp.digicert.com' | Out-Null }; Write-Host 'Firmado digitalmente con certificado Crashing Games.' } else { Write-Host 'Aviso: No se encontro certificado Crashing Games en CurrentUser\My; ejecutable sin firma.' }"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\Crashing-RDP\*' -DestinationPath 'dist\Crashing-RDP-2.6.1.zip' -Force"
    echo OK: dist\Crashing-RDP\Crashing-RDP.exe y dist\Crashing-RDP-2.6.1.zip listos!
) else (
    echo ERROR al compilar.
)
pause

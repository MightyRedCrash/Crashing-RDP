"""Windows Default RDP Application registration (.rdp files & rdp:// protocol)."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import sys
import tempfile
from typing import Optional

_IS_WINDOWS = sys.platform == "win32"

PROG_ID = "CrashingRDP.File"
APP_REG_NAME = "Crashing-RDP"
CAPABILITIES_KEY = r"Software\Crashing Games\Crashing-RDP\Capabilities"


def get_launch_exe_and_args() -> tuple[str, str]:
    """Returns (executable_path, open_command_line) for shell associations."""
    exe = str(Path(sys.executable).resolve())
    if getattr(sys, "frozen", False):
        return exe, f'"{exe}" "%1"'
    script = str((Path(__file__).resolve().parents[2] / "main.py").resolve())
    return exe, f'"{exe}" "{script}" "%1"'


def get_launch_command() -> str:
    return get_launch_exe_and_args()[1]


def _notify_shell_assoc_changed() -> None:
    if not _IS_WINDOWS:
        return
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.SHChangeNotify(0x08000000, 0x0000, None, None)  # SHCNE_ASSOCCHANGED
    except Exception:
        pass


def is_default_rdp_app() -> tuple[bool, str]:
    """Checks whether Crashing-RDP is currently registered/active for .rdp files."""
    if not _IS_WINDOWS:
        return False, "Solo disponible en Windows."
    try:
        import winreg

        # 1. Windows 10/11 UserChoice ProgId takes precedence if present
        uc_prog = ""
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.rdp\UserChoice",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "ProgId")
                uc_prog = str(val or "")
        except OSError:
            pass

        if uc_prog:
            if uc_prog == PROG_ID:
                return True, "Crashing-RDP es la app predeterminada del sistema (.rdp)."
            return False, f"Actualmente predeterminado: {uc_prog}"

        # 2. Fallback check: HKCU\Software\Classes\.rdp default value
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\.rdp") as k:
                val, _ = winreg.QueryValueEx(k, "")
                if str(val or "") == PROG_ID:
                    return True, "Crashing-RDP está asociado a archivos .rdp."
        except OSError:
            pass
        return False, "Predeterminado actual: Conexión a Escritorio remoto (mstsc.exe)."
    except Exception as exc:
        return False, str(exc)


def _write_hkcu_registration(exe_path: str, open_cmd: str) -> None:
    import winreg

    def _set_str(root, subkey: str, name: str, value: str) -> None:
        with winreg.CreateKeyEx(root, subkey, 0, winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

    # ProgID CrashingRDP.File
    _set_str(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROG_ID}", "", "Conexión a Escritorio remoto (Crashing-RDP)")
    _set_str(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROG_ID}\DefaultIcon", "", f'"{exe_path}",0')
    _set_str(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROG_ID}\shell\open\command", "", open_cmd)

    # .rdp extension + OpenWithProgids
    _set_str(winreg.HKEY_CURRENT_USER, r"Software\Classes\.rdp", "", PROG_ID)
    _set_str(winreg.HKEY_CURRENT_USER, r"Software\Classes\.rdp\OpenWithProgids", PROG_ID, "")

    # rdp:// URI protocol
    _set_str(winreg.HKEY_CURRENT_USER, r"Software\Classes\rdp", "", "URL:Protocolo RDP (Crashing-RDP)")
    _set_str(winreg.HKEY_CURRENT_USER, r"Software\Classes\rdp", "URL Protocol", "")
    _set_str(winreg.HKEY_CURRENT_USER, r"Software\Classes\rdp\DefaultIcon", "", f'"{exe_path}",0')
    _set_str(winreg.HKEY_CURRENT_USER, r"Software\Classes\rdp\shell\open\command", "", open_cmd)

    # Default Programs Capabilities + RegisteredApplications
    _set_str(winreg.HKEY_CURRENT_USER, CAPABILITIES_KEY, "ApplicationName", APP_REG_NAME)
    _set_str(
        winreg.HKEY_CURRENT_USER,
        CAPABILITIES_KEY,
        "ApplicationDescription",
        "Gestor RDP multipestaña, monitor y herramientas de red por Crashing Games",
    )
    _set_str(winreg.HKEY_CURRENT_USER, rf"{CAPABILITIES_KEY}\FileAssociations", ".rdp", PROG_ID)
    _set_str(winreg.HKEY_CURRENT_USER, rf"{CAPABILITIES_KEY}\URLAssociations", "rdp", "rdp")
    _set_str(
        winreg.HKEY_CURRENT_USER,
        r"Software\RegisteredApplications",
        APP_REG_NAME,
        CAPABILITIES_KEY,
    )


def _run_elevated_hklm_registration(exe_path: str, open_cmd: str) -> tuple[bool, str]:
    """Requests Windows UAC permission to mirror ProgID + RegisteredApplications into HKLM."""
    if not _IS_WINDOWS:
        return False, "No es Windows"

    exe_ps = exe_path.replace("'", "''")
    cmd_ps = open_cmd.replace("'", "''")
    ps_script = (
        "$ErrorActionPreference = 'Stop'\n"
        f"$exe = '{exe_ps}'\n"
        f"$cmd = '{cmd_ps}'\n"
        f"$prog = '{PROG_ID}'\n"
        "function Set-RegVal($path, $name, $val) {\n"
        "  if (!(Test-Path $path)) { New-Item -Path $path -Force | Out-Null }\n"
        "  if ($name -eq '') { Set-ItemProperty -LiteralPath $path -Name '(default)' -Value $val }\n"
        "  else { New-ItemProperty -LiteralPath $path -Name $name -Value $val -PropertyType String -Force | Out-Null }\n"
        "}\n"
        "Set-RegVal \"HKLM:\\SOFTWARE\\Classes\\$prog\" '' 'Conexión a Escritorio remoto (Crashing-RDP)'\n"
        "Set-RegVal \"HKLM:\\SOFTWARE\\Classes\\$prog\\DefaultIcon\" '' \"`\"$exe`\",0\"\n"
        "Set-RegVal \"HKLM:\\SOFTWARE\\Classes\\$prog\\shell\\open\\command\" '' $cmd\n"
        "Set-RegVal 'HKLM:\\SOFTWARE\\Classes\\.rdp\\OpenWithProgids' $prog ''\n"
        f"Set-RegVal 'HKLM:\\{CAPABILITIES_KEY}' 'ApplicationName' '{APP_REG_NAME}'\n"
        f"Set-RegVal 'HKLM:\\{CAPABILITIES_KEY}' 'ApplicationDescription' 'Gestor RDP multipestaña por Crashing Games'\n"
        f"Set-RegVal 'HKLM:\\{CAPABILITIES_KEY}\\FileAssociations' '.rdp' $prog\n"
        f"Set-RegVal 'HKLM:\\{CAPABILITIES_KEY}\\URLAssociations' 'rdp' 'rdp'\n"
        f"Set-RegVal 'HKLM:\\SOFTWARE\\RegisteredApplications' '{APP_REG_NAME}' '{CAPABILITIES_KEY}'\n"
    )
    ps_path = Path(tempfile.gettempdir()) / "crdp_register_default_rdp.ps1"
    ps_path.write_text(ps_script, encoding="utf-8")

    # SE_ERR > 32 means ShellExecuteW launched the UAC prompt (user accepted or process started)
    params = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{ps_path}"'
    rc = int(ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", params, None, 0))
    if rc <= 32:
        if rc == 1223:
            return False, "Permiso de administrador cancelado por el usuario."
        return False, f"ShellExecuteW devolvió código {rc}."
    return True, "Registro de sistema (HKLM) aplicado con permisos de administrador."


def register_as_default_rdp_app(elevate: bool = True) -> tuple[bool, bool, str]:
    """Registers Crashing-RDP for .rdp & rdp://. Returns (ok, needs_settings_confirm, detail)."""
    if not _IS_WINDOWS:
        return False, False, "La asociación predeterminada del sistema solo está disponible en Windows."

    exe_path, open_cmd = get_launch_exe_and_args()
    try:
        _write_hkcu_registration(exe_path, open_cmd)
    except Exception as exc:
        return False, False, f"No se pudo registrar en HKCU: {exc}"

    uac_msg = ""
    if elevate:
        uac_ok, uac_detail = _run_elevated_hklm_registration(exe_path, open_cmd)
        if not uac_ok:
            uac_msg = f" ({uac_detail})"

    _notify_shell_assoc_changed()
    is_def, status_msg = is_default_rdp_app()
    needs_confirm = not is_def
    if is_def:
        return True, False, f"Crashing-RDP quedó configurado como aplicación RDP predeterminada.{uac_msg}"
    return (
        True,
        needs_confirm,
        f"Crashing-RDP quedó registrado en Windows para archivos .rdp y enlaces rdp://.{uac_msg} "
        f"Windows requiere confirmarlo una sola vez en Aplicaciones predeterminadas ({status_msg}).",
    )


def unregister_default_rdp_app() -> tuple[bool, str]:
    """Restores .rdp files to Windows native mstsc.exe (RDP.File)."""
    if not _IS_WINDOWS:
        return False, "Solo disponible en Windows."
    try:
        import winreg

        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Classes\.rdp", 0, winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "RDP.File")
        except OSError:
            pass
        for sub in (
            rf"Software\Classes\{PROG_ID}",
            r"Software\Classes\rdp",
            r"Software\Crashing Games\Crashing-RDP",
        ):
            try:
                winreg.DeleteTree(winreg.HKEY_CURRENT_USER, sub)
            except Exception:
                pass
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\RegisteredApplications", 0, winreg.KEY_WRITE
            ) as k:
                winreg.DeleteValue(k, APP_REG_NAME)
        except OSError:
            pass
        _notify_shell_assoc_changed()
        return True, "Se restauró Conexión a Escritorio remoto (mstsc.exe) como predeterminado."
    except Exception as exc:
        return False, f"No se pudo restaurar: {exc}"


def open_windows_default_apps() -> None:
    """Opens Windows Default Apps Settings so the user can confirm Crashing-RDP for .rdp."""
    if not _IS_WINDOWS:
        return
    try:
        os.startfile("ms-settings:defaultapps")  # type: ignore[attr-defined]
    except Exception:
        pass

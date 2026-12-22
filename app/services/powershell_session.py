"""Non-blocking embedded multi-shell session engine (PowerShell 5.1, PowerShell 7+, and CMD)."""

from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from typing import Optional
import uuid

from PySide6.QtCore import QThread, Signal

from app.core.models import ServerConnection

_IS_WINDOWS = sys.platform == "win32"

_PROMPT_SENTINEL = "__CRDP_PROMPT__:"
_ERR_SENTINEL = "__CRDP_ERR__:"
_SYS_SENTINEL = "__CRDP_SYS__:"
_STATE_SENTINEL = "__CRDP_STATE__:"


@dataclass(frozen=True)
class ShellOption:
    """Represents a detected local shell engine."""

    id: str
    label: str
    exe: str
    kind: str  # "powershell" | "pwsh" | "cmd"


def detect_available_shells() -> list[ShellOption]:
    """Detects installed PowerShell 5.1, PowerShell 7+ (pwsh), and CMD engines on Windows."""
    found: list[ShellOption] = []
    seen_paths: set[str] = set()

    def _add(opt_id: str, label: str, candidate: Optional[str], kind: str) -> None:
        if not candidate:
            return
        p = Path(candidate)
        if not p.exists():
            return
        norm = str(p.resolve()).lower()
        if norm in seen_paths:
            return
        seen_paths.add(norm)
        found.append(ShellOption(id=opt_id, label=label, exe=str(p), kind=kind))

    sys_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))

    # 1. Windows PowerShell 5.1
    _add(
        "ps51",
        "Windows PowerShell 5.1",
        shutil.which("powershell.exe") or shutil.which("powershell"),
        "powershell",
    )
    _add(
        "ps51",
        "Windows PowerShell 5.1",
        str(sys_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"),
        "powershell",
    )

    # 2. PowerShell 7+ (Core / Preview)
    _add("pwsh", "PowerShell 7+ (pwsh)", shutil.which("pwsh.exe") or shutil.which("pwsh"), "pwsh")
    prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    prog_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    _add("pwsh", "PowerShell 7+ (pwsh)", str(prog_files / "PowerShell" / "7" / "pwsh.exe"), "pwsh")
    _add("pwsh_x86", "PowerShell 7+ (x86)", str(prog_x86 / "PowerShell" / "7" / "pwsh.exe"), "pwsh")
    _add("pwsh_preview", "PowerShell 7 Preview", str(prog_files / "PowerShell" / "7-preview" / "pwsh.exe"), "pwsh")

    # 3. CMD (Command Prompt)
    _add(
        "cmd",
        "CMD (Símbolo del sistema)",
        os.environ.get("COMSPEC") or shutil.which("cmd.exe") or shutil.which("cmd"),
        "cmd",
    )
    _add(
        "cmd",
        "CMD (Símbolo del sistema)",
        str(sys_root / "System32" / "cmd.exe"),
        "cmd",
    )

    if not found:
        found.append(ShellOption(id="ps51", label="Windows PowerShell 5.1", exe="powershell.exe", kind="powershell"))
        found.append(ShellOption(id="cmd", label="CMD (Símbolo del sistema)", exe="cmd.exe", kind="cmd"))
    return found


def is_process_elevated() -> bool:
    """Returns True if the current Windows process already runs as Administrator."""
    if not _IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _ps_single_quote(value: str) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


def _quote_win_arg(arg: str) -> str:
    if not arg or any(ch in arg for ch in (" ", "\t", '"')):
        return '"' + arg.replace('"', '\\"') + '"'
    return arg


def build_embedded_runner_script(
    target_conn: Optional[ServerConnection] = None,
    bridge_port: int = 0,
    bridge_token: str = "",
    shell_kind: str = "powershell",
    temp_dir: Optional[Path] = None,
) -> tuple[Path, Optional[Path], str]:
    """Creates a self-deleting PowerShell host script for embedded stdio or UAC loopback IPC.

    Handles both PowerShell (`powershell`/`pwsh`) and CMD (`cmd` via remote WinRM or elevated UAC).
    Passwords are NEVER placed in the .ps1 body or CLI arguments; if a saved password exists,
    it is stored in a separate temp .key file read once and deleted immediately.
    """
    base_dir = temp_dir or Path(tempfile.gettempdir())
    token = uuid.uuid4().hex[:12]
    script_path = base_dir / f"crdp_ps_host_{token}.ps1"
    secret_path: Optional[Path] = None

    use_tcp = bridge_port > 0 and bool(bridge_token)
    is_remote = target_conn is not None
    is_cmd = (shell_kind or "").lower() == "cmd"
    alias = (target_conn.name or target_conn.host or "Servidor").strip() if target_conn else "Equipo local"
    host = (target_conn.host or "").strip() if target_conn else ""
    user = (target_conn.full_username or "").strip() if target_conn else ""
    pwd = (target_conn.password or "") if target_conn else ""

    lines = [
        "$ErrorActionPreference = 'Continue'",
        "$ProgressPreference = 'SilentlyContinue'",
        "try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}",
        "try { [Console]::InputEncoding = [System.Text.Encoding]::UTF8 } catch {}",
        "$OutputEncoding = [System.Text.Encoding]::UTF8",
        "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue",
    ]

    if use_tcp:
        lines.extend([
            "$script:_tcp = $null",
            "$script:_reader = $null",
            "$script:_writer = $null",
            "try {",
            f"    $script:_tcp = New-Object System.Net.Sockets.TcpClient('127.0.0.1', {int(bridge_port)})",
            "    $stream = $script:_tcp.GetStream()",
            "    $utf8 = New-Object System.Text.UTF8Encoding($false)",
            "    $script:_reader = New-Object System.IO.StreamReader($stream, $utf8)",
            "    $script:_writer = New-Object System.IO.StreamWriter($stream, $utf8)",
            "    $script:_writer.AutoFlush = $true",
            f"    $script:_writer.WriteLine('AUTH:' + {_ps_single_quote(bridge_token)})",
            "} catch { exit 2 }",
            "function Write-Crdp([string]$line) { try { $script:_writer.WriteLine($line) } catch {} }",
            "function Read-Crdp { try { return $script:_reader.ReadLine() } catch { return $null } }",
        ])
    else:
        lines.extend([
            "function Write-Crdp([string]$line) { [Console]::Out.WriteLine($line); [Console]::Out.Flush() }",
            "function Read-Crdp { return [Console]::In.ReadLine() }",
        ])

    lines.extend([
        "function Emit-Lines([string]$text, [string]$prefix='') {",
        "    if ($null -eq $text) { return }",
        "    $norm = $text -replace \"`r`n\", \"`n\" -replace \"`r\", \"`n\"",
        "    foreach ($ln in ($norm -split \"`n\")) {",
        "        if ($prefix) { Write-Crdp ($prefix + $ln) } else { Write-Crdp $ln }",
        "    }",
        "}",
        "$global:_crdpSess = $null",
        "$script:_isRemote = $false",
        f"$script:_isCmd = ${'true' if is_cmd else 'false'}",
        f"$script:_remoteLabel = {_ps_single_quote(alias)}",
        "$script:_remoteCwd = ''",
        "$isAdm = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)",
    ])

    def _emit_prompt_lines(indent: str = "    ") -> list[str]:
        return [
            f"{indent}if ($script:_isRemote) {{",
            f"{indent}    if ($script:_isCmd) {{ Write-Crdp ('{_PROMPT_SENTINEL}[' + $script:_remoteLabel + '] ' + $script:_remoteCwd + '>') }}",
            f"{indent}    else {{ Write-Crdp ('{_PROMPT_SENTINEL}[' + $script:_remoteLabel + '] PS ' + $script:_remoteCwd + '>') }}",
            f"{indent}}} else {{",
            f"{indent}    $admTag = if ($isAdm) {{ '[ADMIN] ' }} else {{ '' }}",
            f"{indent}    if ($script:_isCmd) {{ Write-Crdp ('{_PROMPT_SENTINEL}' + $admTag + (Get-Location).Path + '>') }}",
            f"{indent}    else {{ Write-Crdp ('{_PROMPT_SENTINEL}' + $admTag + 'PS ' + (Get-Location).Path + '>') }}",
            f"{indent}}}",
        ]

    cred_summary = "Equipo local"
    if is_remote and target_conn is not None:
        proto_lbl = "CMD remoto (WinRM)" if is_cmd else "PowerShell remoto (WinRM)"
        lines.extend([
            f"$targetHost = {_ps_single_quote(host)}",
            f"Write-Crdp ('{_SYS_SENTINEL}Conectando {proto_lbl} a ' + {_ps_single_quote(alias)} + ' (' + $targetHost + ')...')",
        ])
        if user and pwd:
            secret_path = base_dir / f"crdp_ps_host_{token}.key"
            secret_path.write_text(pwd, encoding="utf-8")
            lines.extend([
                f"$secFile = {_ps_single_quote(str(secret_path))}",
                "$cred = $null",
                "try {",
                "    if (Test-Path -LiteralPath $secFile) {",
                "        $rawPwd = [System.IO.File]::ReadAllText($secFile, [System.Text.Encoding]::UTF8)",
                "        Remove-Item -LiteralPath $secFile -Force -ErrorAction SilentlyContinue",
                "        $secPwd = ConvertTo-SecureString $rawPwd -AsPlainText -Force",
                "        $rawPwd = $null",
                f"        $cred = New-Object System.Management.Automation.PSCredential({_ps_single_quote(user)}, $secPwd)",
                "    }",
                "} finally {",
                "    if (Test-Path -LiteralPath $secFile) { Remove-Item -LiteralPath $secFile -Force -ErrorAction SilentlyContinue }",
                "}",
            ])
            cred_summary = f"WinRM → {host} ({user})"
        else:
            lines.extend([
                f"Write-Crdp '{_ERR_SENTINEL}Esta conexión no tiene usuario/clave guardados para sesión remota integrada.'",
                f"Write-Crdp '{_SYS_SENTINEL}Editá la conexión y guardá credenciales de Administrador, o ejecutá en modo Equipo local.'",
                f"Write-Crdp '{_STATE_SENTINEL}error:sin_credenciales'",
                "if ($script:_tcp) { try { $script:_tcp.Close() } catch {} }",
                "exit 0",
            ])
            cred_summary = f"WinRM → {host} (sin credenciales)"

        lines.extend([
            "try {",
            "    $opt = New-PSSessionOption -SkipCACheck -SkipCNCheck -SkipRevocationCheck -OperationTimeout 12000 -OpenTimeout 12000 -ErrorAction SilentlyContinue",
            "    $global:_crdpSess = New-PSSession -ComputerName $targetHost -Credential $cred -SessionOption $opt -ErrorAction Stop",
            "    $script:_isRemote = $true",
            "    $rInfo = Invoke-Command -Session $global:_crdpSess -ScriptBlock { @{ Host=$env:COMPUTERNAME; User=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name; Cwd=(Get-Location).Path } }",
            "    $script:_remoteCwd = [string]$rInfo.Cwd",
            f"    Write-Crdp ('{_SYS_SENTINEL}Sesión ' + ($(if ($script:_isCmd) {{ 'CMD' }} else {{ 'PowerShell' }})) + ' lista en ' + $rInfo.Host + ' como ' + $rInfo.User)",
            f"    Write-Crdp ('{_STATE_SENTINEL}ready:remote')",
        ])
        lines.extend(_emit_prompt_lines("    "))
        lines.extend([
            "} catch {",
            f"    Write-Crdp ('{_ERR_SENTINEL}Error WinRM en ' + $targetHost + ': ' + $_.Exception.Message)",
            f"    Write-Crdp '{_SYS_SENTINEL}Sugerencias: Enable-PSRemoting -Force en el destino · TrustedHosts en esta PC · TCP 5985/5986.'",
            f"    Write-Crdp '{_STATE_SENTINEL}error:winrm_failed'",
            "    if ($script:_tcp) { try { $script:_tcp.Close() } catch {} }",
            "    exit 0",
            "}",
        ])
    else:
        role_expr = "if ($isAdm) { 'Administrador' } else { 'estándar' }"
        if is_cmd:
            lines.extend([
                f"$roleTxt = {role_expr}",
                f"Write-Crdp ('{_SYS_SENTINEL}Microsoft Windows CMD integrado · ' + $env:COMPUTERNAME + ' (' + $roleTxt + ')')",
                f"Write-Crdp ('{_STATE_SENTINEL}ready:' + ($(if ($isAdm) {{ 'admin' }} else {{ 'local' }})))",
            ])
        else:
            lines.extend([
                f"$roleTxt = {role_expr}",
                f"Write-Crdp ('{_SYS_SENTINEL}PowerShell ' + $PSVersionTable.PSVersion.ToString() + ' listo · ' + $env:COMPUTERNAME + ' (' + $roleTxt + ')')",
                f"Write-Crdp ('{_STATE_SENTINEL}ready:' + ($(if ($isAdm) {{ 'admin' }} else {{ 'local' }})))",
            ])
        lines.extend(_emit_prompt_lines(""))

    lines.extend([
        "try {",
        "    while ($true) {",
        "        $raw = Read-Crdp",
        "        if ($null -eq $raw) { break }",
        "        if ($raw -eq 'EXIT') { break }",
        "        if (-not $raw.StartsWith('CMD:')) { continue }",
        "        $b64 = $raw.Substring(4)",
        "        $cmd = ''",
        "        try { $cmd = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($b64)) } catch { continue }",
        "        if (-not $cmd.Trim()) {",
    ])
    lines.extend(_emit_prompt_lines("            "))
    lines.extend([
        "            continue",
        "        }",
        "        try {",
        "            if ($script:_isRemote -and $global:_crdpSess) {",
        "                $res = Invoke-Command -Session $global:_crdpSess -ArgumentList $cmd,$script:_isCmd -ScriptBlock {",
        "                    param($c, $useCmd)",
        "                    try {",
        "                        if ($useCmd) {",
        "                            $cur = (Get-Location).Path",
        "                            $tmp = cmd.exe /d /c (\"cd /d `\"$cur`\" && \" + $c + \" && echo __CRDP_CWD__:%CD%\") 2>&1 | Out-String -Width 140",
        "                            $linesOut = @()",
        "                            $newCwd = $cur",
        "                            foreach ($l in (($tmp -replace \"`r`n\", \"`n\") -split \"`n\")) {",
        "                                if ($l.StartsWith('__CRDP_CWD__:')) { $newCwd = $l.Substring(13).Trim() }",
        "                                else { $linesOut += $l }",
        "                            }",
        "                            if ($newCwd -and (Test-Path -LiteralPath $newCwd)) { Set-Location -LiteralPath $newCwd -ErrorAction SilentlyContinue }",
        "                            @{ Out=(($linesOut -join \"`n\").TrimEnd(\"`r\", \"`n\")); Err=''; Cwd=(Get-Location).Path }",
        "                        } else {",
        "                            $out = (Invoke-Expression $c 2>&1 | Out-String -Width 140).TrimEnd(\"`r\", \"`n\")",
        "                            @{ Out=$out; Err=''; Cwd=(Get-Location).Path }",
        "                        }",
        "                    } catch {",
        "                        @{ Out=''; Err=$_.Exception.Message; Cwd=(Get-Location).Path }",
        "                    }",
        "                }",
        "                if ($res.Out) { Emit-Lines ([string]$res.Out) '' }",
        f"                if ($res.Err) {{ Emit-Lines ([string]$res.Err) '{_ERR_SENTINEL}' }}",
        "                if ($res.Cwd) { $script:_remoteCwd = [string]$res.Cwd }",
        "            } elseif ($script:_isCmd) {",
        "                $cur = (Get-Location).Path",
        "                $rawOut = (& cmd.exe /d /c (\"chcp 65001 >nul && cd /d `\"$cur`\" && \" + $cmd + \" && echo __CRDP_CWD__:%CD%\") 2>&1 | Out-String -Width 140)",
        "                $outLines = @()",
        "                foreach ($l in (($rawOut -replace \"`r`n\", \"`n\") -split \"`n\")) {",
        "                    if ($l.StartsWith('__CRDP_CWD__:')) {",
        "                        $nc = $l.Substring(13).Trim()",
        "                        if ($nc -and (Test-Path -LiteralPath $nc)) { Set-Location -LiteralPath $nc -ErrorAction SilentlyContinue }",
        "                    } else { $outLines += $l }",
        "                }",
        "                $joined = ($outLines -join \"`n\").TrimEnd(\"`r\", \"`n\")",
        "                if ($joined) { Emit-Lines $joined '' }",
        "            } else {",
        "                $out = (Invoke-Expression $cmd 2>&1 | Out-String -Width 140).TrimEnd(\"`r\", \"`n\")",
        "                if ($out) { Emit-Lines $out '' }",
        "            }",
        "        } catch {",
        f"            Emit-Lines ($_.Exception.Message) '{_ERR_SENTINEL}'",
        "        }",
    ])
    lines.extend(_emit_prompt_lines("        "))
    lines.extend([
        "    }",
        "} finally {",
        "    if ($global:_crdpSess) { Remove-PSSession -Session $global:_crdpSess -ErrorAction SilentlyContinue }",
        "    if ($script:_tcp) { try { $script:_tcp.Close() } catch {} }",
        "}",
    ])

    script_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8-sig")
    return script_path, secret_path, cred_summary


class EmbeddedPowerShellWorker(QThread):
    """Runs an embedded PowerShell 5.1, PowerShell 7+, or CMD session off the GUI thread."""

    output_line = Signal(str, str)  # text, kind ('out'|'err'|'sys'|'cmd')
    prompt_changed = Signal(str)
    state_changed = Signal(str, str)  # state ('connecting'|'ready'|'error'|'closed'), detail

    def __init__(
        self,
        shell_exe: str = "powershell.exe",
        shell_kind: str = "powershell",
        as_admin: bool = False,
        target_conn: Optional[ServerConnection] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.shell_exe = shell_exe or "powershell.exe"
        self.shell_kind = (shell_kind or "powershell").lower()
        self.as_admin = bool(as_admin)
        self.target_conn = target_conn
        self._stop_flag = False
        self._write_lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._server_sock: Optional[socket.socket] = None
        self._conn_sock: Optional[socket.socket] = None
        self._script_path: Optional[Path] = None
        self._secret_path: Optional[Path] = None
        self._is_native_cmd = False

    def _emit_protocol_line(self, raw_line: str) -> None:
        line = raw_line.rstrip("\r\n")
        if self._is_native_cmd:
            if _PROMPT_SENTINEL in line:
                cwd = line.split(_PROMPT_SENTINEL, 1)[1].strip()
                self.prompt_changed.emit(f"{cwd}>" if not cwd.endswith(">") else cwd)
                return
            if line.strip() == "__CRDP_READY__":
                return
            # Suppress cmd.exe's own native prompt echoes (e.g. "C:\...>" on bare lines)
            if line.startswith(" ") and line.strip() == "":
                return
            self.output_line.emit(line, "out")
            return
        if line.startswith(_PROMPT_SENTINEL):
            self.prompt_changed.emit(line[len(_PROMPT_SENTINEL):])
        elif line.startswith(_ERR_SENTINEL):
            self.output_line.emit(line[len(_ERR_SENTINEL):], "err")
        elif line.startswith(_SYS_SENTINEL):
            self.output_line.emit(line[len(_SYS_SENTINEL):], "sys")
        elif line.startswith(_STATE_SENTINEL):
            payload = line[len(_STATE_SENTINEL):]
            st, detail = payload.split(":", 1) if ":" in payload else (payload, "")
            self.state_changed.emit(st, detail)
        else:
            self.output_line.emit(line, "out")

    def send_command(self, cmd: str) -> bool:
        if self._stop_flag:
            return False
        if self._is_native_cmd:
            admin_prefix = "[ADMIN] " if (self.as_admin or is_process_elevated()) else ""
            raw = f"{cmd}\r\necho {_PROMPT_SENTINEL}{admin_prefix}%CD%\r\n"
            return self._write_raw(raw.encode("utf-8", errors="replace"))
        b64 = base64.b64encode((cmd or "").encode("utf-8")).decode("ascii")
        frame = f"CMD:{b64}\n".encode("utf-8")
        return self._write_raw(frame)

    def _write_raw(self, data: bytes) -> bool:
        with self._write_lock:
            try:
                if self._conn_sock is not None:
                    self._conn_sock.sendall(data)
                    return True
                if self._proc is not None and self._proc.stdin is not None:
                    self._proc.stdin.write(data)
                    self._proc.stdin.flush()
                    return True
            except Exception:
                return False
        return False

    def stop(self) -> None:
        self._stop_flag = True
        try:
            if self._is_native_cmd:
                self._write_raw(b"exit\r\n")
            else:
                self._write_raw(b"EXIT\n")
        except Exception:
            pass
        for sock_attr in ("_conn_sock", "_server_sock"):
            s = getattr(self, sock_attr, None)
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
                setattr(self, sock_attr, None)
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _cleanup_temp_files(self) -> None:
        for p in (self._script_path, self._secret_path):
            if p is not None:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
        self._script_path = None
        self._secret_path = None

    def run(self) -> None:
        if not _IS_WINDOWS:
            self.state_changed.emit("error", "unsupported_os")
            self.output_line.emit("Crashing-POWER integrado está disponible solo en Windows.", "err")
            return

        need_uac = self.as_admin and not is_process_elevated()
        self.state_changed.emit("connecting", "admin" if self.as_admin else "local")
        try:
            if need_uac:
                self._run_elevated_bridge()
            elif self.shell_kind == "cmd" and self.target_conn is None:
                self._run_native_cmd()
            else:
                self._run_stdio()
        except Exception as exc:
            if not self._stop_flag:
                self.output_line.emit(f"Error de sesión: {exc}", "err")
                self.state_changed.emit("error", str(exc)[:80])
        finally:
            self._cleanup_temp_files()
            for sock_attr in ("_conn_sock", "_server_sock"):
                s = getattr(self, sock_attr, None)
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
                    setattr(self, sock_attr, None)
            proc = self._proc
            if proc is not None:
                try:
                    if proc.poll() is None:
                        proc.terminate()
                except Exception:
                    pass
                self._proc = None
            if not self._stop_flag:
                self.state_changed.emit("closed", "")

    def _run_native_cmd(self) -> None:
        """Runs a persistent native cmd.exe /D /Q /K process with UTF-8 codepage."""
        self._is_native_cmd = True
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        cmd_exe = self.shell_exe or os.environ.get("COMSPEC", "cmd.exe")
        env = os.environ.copy()
        env["PROMPT"] = "$_"
        self._proc = subprocess.Popen(
            [cmd_exe, "/D", "/Q", "/K"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            env=env,
            creationflags=creation_flags,
        )
        is_adm = is_process_elevated()
        adm_prefix = "[ADMIN] " if is_adm else ""
        role_txt = "Administrador" if is_adm else "estándar"
        host_name = os.environ.get("COMPUTERNAME") or socket.gethostname()
        self.output_line.emit(f"Microsoft Windows CMD integrado · {host_name} ({role_txt})", "sys")
        self.state_changed.emit("ready", "admin" if is_adm else "local")
        init_cmd = f"chcp 65001 >nul\r\necho {_PROMPT_SENTINEL}{adm_prefix}%CD%\r\n"
        self._write_raw(init_cmd.encode("utf-8"))

        assert self._proc.stdout is not None
        while not self._stop_flag:
            raw = self._proc.stdout.readline()
            if not raw:
                break
            text = raw.decode("utf-8", errors="replace")
            if self._stop_flag:
                break
            self._emit_protocol_line(text)

    def _run_stdio(self) -> None:
        self._is_native_cmd = False
        host_exe = "powershell.exe" if self.shell_kind == "cmd" else self.shell_exe
        self._script_path, self._secret_path, _summary = build_embedded_runner_script(
            target_conn=self.target_conn,
            shell_kind=self.shell_kind,
        )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        cmd = [
            host_exe,
            "-NoLogo",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self._script_path),
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            creationflags=creation_flags,
        )
        assert self._proc.stdout is not None
        while not self._stop_flag:
            raw = self._proc.stdout.readline()
            if not raw:
                break
            text = raw.decode("utf-8", errors="replace")
            if self._stop_flag:
                break
            self._emit_protocol_line(text)

    def _run_elevated_bridge(self) -> None:
        self._is_native_cmd = False
        host_exe = "powershell.exe" if self.shell_kind == "cmd" else self.shell_exe
        token = uuid.uuid4().hex
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(1)
        srv.settimeout(0.5)
        self._server_sock = srv

        self._script_path, self._secret_path, _summary = build_embedded_runner_script(
            target_conn=self.target_conn,
            bridge_port=port,
            bridge_token=token,
            shell_kind=self.shell_kind,
        )
        args = [
            "-NoLogo",
            "-NoProfile",
            "-WindowStyle",
            "Hidden",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self._script_path),
        ]
        arg_str = " ".join(_quote_win_arg(a) for a in args)
        ret = int(ctypes.windll.shell32.ShellExecuteW(None, "runas", host_exe, arg_str, None, 0))
        if ret <= 32:
            self.output_line.emit("Elevación UAC cancelada o bloqueada por Windows.", "err")
            self.state_changed.emit("error", "uac_cancelled")
            return

        conn_sock: Optional[socket.socket] = None
        for _ in range(40):
            if self._stop_flag:
                return
            try:
                conn_sock, _addr = srv.accept()
                break
            except socket.timeout:
                continue
        if conn_sock is None:
            self.output_line.emit("Tiempo de espera agotado esperando la sesión elevada.", "err")
            self.state_changed.emit("error", "uac_timeout")
            return

        conn_sock.settimeout(5.0)
        buf = b""
        while b"\n" not in buf and not self._stop_flag:
            chunk = conn_sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        if b"\n" not in buf:
            conn_sock.close()
            self.output_line.emit("La sesión elevada cerró antes de autenticar.", "err")
            self.state_changed.emit("error", "auth_failed")
            return
        auth_line, buf = buf.split(b"\n", 1)
        if auth_line.decode("utf-8", errors="replace").strip() != f"AUTH:{token}":
            conn_sock.close()
            self.output_line.emit("Falló la verificación de seguridad de la sesión elevada.", "err")
            self.state_changed.emit("error", "auth_mismatch")
            return

        conn_sock.settimeout(0.5)
        self._conn_sock = conn_sock
        while not self._stop_flag:
            while b"\n" in buf:
                raw_ln, buf = buf.split(b"\n", 1)
                self._emit_protocol_line(raw_ln.decode("utf-8", errors="replace"))
            try:
                chunk = conn_sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
            except socket.timeout:
                continue
        if buf and not self._stop_flag:
            self._emit_protocol_line(buf.decode("utf-8", errors="replace"))

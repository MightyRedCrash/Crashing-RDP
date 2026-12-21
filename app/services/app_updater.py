"""GitHub Release update checker and safe Windows in-place self-updater."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from typing import Optional

from PySide6.QtCore import QThread, Signal

from app.core.version import APP_VERSION

GITHUB_REPO = "MightyRedCrash/Crashing-RDP"
RELEASES_LATEST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0


@dataclass
class ReleaseInfo:
    version: str
    tag_name: str
    html_url: str
    notes: str
    asset_name: str = ""
    download_url: str = ""
    asset_size: int = 0


def _build_ssl_context() -> Optional[ssl.SSLContext]:
    try:
        import certifi

        ca_file = certifi.where()
        if ca_file and os.path.isfile(ca_file):
            return ssl.create_default_context(cafile=ca_file)
    except Exception:
        pass
    try:
        return ssl.create_default_context()
    except Exception:
        return None


def _open_url(req: urllib.request.Request, timeout: float = 8.0):
    ctx = _build_ssl_context()
    if ctx is not None:
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)
    return urllib.request.urlopen(req, timeout=timeout)


def parse_version_tuple(tag: str) -> tuple[int, ...]:
    cleaned = str(tag or "").strip().lstrip("vV")
    nums = [int(n) for n in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    lt = parse_version_tuple(latest)
    ct = parse_version_tuple(current)
    max_len = max(len(lt), len(ct))
    lt_pad = lt + (0,) * (max_len - len(lt))
    ct_pad = ct + (0,) * (max_len - len(ct))
    return lt_pad > ct_pad


def select_release_asset(assets: list[dict], platform_name: str = sys.platform) -> tuple[str, str, int]:
    """Selects the matching ZIP asset for the running platform."""
    candidates: list[tuple[str, str, int]] = []
    for item in assets or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        url = str(item.get("browser_download_url") or "")
        size = int(item.get("size") or 0)
        if name.lower().endswith(".zip") and url:
            candidates.append((name, url, size))

    if not candidates:
        return ("", "", 0)

    if platform_name == "win32":
        for name, url, size in candidates:
            low = name.lower()
            if any(x in low for x in ("linux", "mac", "darwin", "server2012", "winserver")):
                continue
            if "crashing-rdp" in low:
                return (name, url, size)
    elif platform_name == "darwin":
        for name, url, size in candidates:
            if "mac" in name.lower() or "darwin" in name.lower():
                return (name, url, size)
    else:
        for name, url, size in candidates:
            if "linux" in name.lower():
                return (name, url, size)

    return candidates[0]


def fetch_latest_release(timeout: float = 6.0) -> Optional[ReleaseInfo]:
    """Queries GitHub Releases API for the latest published release."""
    req = urllib.request.Request(
        RELEASES_LATEST_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Crashing-RDP/{APP_VERSION}",
        },
    )
    with _open_url(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))

    if not isinstance(data, dict) or data.get("draft"):
        return None

    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    ver = tag.lstrip("vV")
    if not ver:
        return None

    asset_name, dl_url, asset_size = select_release_asset(data.get("assets", []))
    return ReleaseInfo(
        version=ver,
        tag_name=tag,
        html_url=str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases/latest"),
        notes=str(data.get("body") or "").strip(),
        asset_name=asset_name,
        download_url=dl_url,
        asset_size=asset_size,
    )


class CheckUpdateWorker(QThread):
    """Non-blocking background check against GitHub Releases."""

    update_found = Signal(object)   # ReleaseInfo
    up_to_date = Signal(str)      # current version
    check_failed = Signal(str)    # error message

    def __init__(self, current_version: str = APP_VERSION, parent=None) -> None:
        super().__init__(parent)
        self.current_version = current_version
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        try:
            rel = fetch_latest_release(timeout=6.0)
        except Exception as exc:
            if not self._stop_flag:
                self.check_failed.emit(str(exc)[:180])
            return
        if self._stop_flag:
            return
        if rel is None:
            self.up_to_date.emit(self.current_version)
            return
        if is_newer_version(rel.version, self.current_version):
            self.update_found.emit(rel)
        else:
            self.up_to_date.emit(self.current_version)


class DownloadUpdateWorker(QThread):
    """Streams the release ZIP, verifies archive integrity, and extracts to %TEMP%."""

    progress = Signal(int)
    download_ready = Signal(str)   # extracted_dir path
    download_failed = Signal(str)  # error message

    def __init__(self, release: ReleaseInfo, parent=None) -> None:
        super().__init__(parent)
        self.release = release
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        if not self.release.download_url:
            self.download_failed.emit("El release no contiene un paquete descargable.")
            return

        work_root = Path(tempfile.gettempdir()) / f"crdp_update_{self.release.version}"
        try:
            if work_root.exists():
                shutil.rmtree(work_root, ignore_errors=True)
            work_root.mkdir(parents=True, exist_ok=True)
            zip_path = work_root / (self.release.asset_name or "Crashing-RDP-update.zip")
            extract_dir = work_root / "extracted"
            extract_dir.mkdir(parents=True, exist_ok=True)

            req = urllib.request.Request(
                self.release.download_url,
                headers={"User-Agent": f"Crashing-RDP/{APP_VERSION}"},
            )
            with _open_url(req, timeout=30.0) as resp:
                total = int(resp.headers.get("Content-Length") or self.release.asset_size or 0)
                downloaded = 0
                last_pct = -1
                with zip_path.open("wb") as fh:
                    while not self._stop_flag:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = min(98, int((downloaded * 98) / total))
                            if pct != last_pct:
                                last_pct = pct
                                self.progress.emit(pct)

            if self._stop_flag:
                return

            with zipfile.ZipFile(zip_path, "r") as zf:
                bad = zf.testzip()
                if bad is not None:
                    raise ValueError(f"Archivo corrupto en ZIP: {bad}")
                zf.extractall(extract_dir)

            self.progress.emit(100)
            if not self._stop_flag:
                self.download_ready.emit(str(extract_dir))
        except Exception as exc:
            if not self._stop_flag:
                self.download_failed.emit(str(exc)[:220])


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def find_extracted_app_root(extracted_dir: Path) -> Optional[Path]:
    """Finds the folder containing Crashing-RDP.exe (root or 1-level nested)."""
    ext = Path(extracted_dir)
    if (ext / "Crashing-RDP.exe").is_file():
        return ext
    if not ext.is_dir():
        return None
    for child in sorted(ext.iterdir()):
        if child.is_dir() and (child / "Crashing-RDP.exe").is_file():
            return child
    return None


def _build_clean_subprocess_env() -> dict[str, str]:
    """Removes PyInstaller/Qt runtime env vars so the updater and relaunched app start cleanly."""
    env = dict(os.environ)
    for key in (
        "_MEIPASS",
        "_MEIPASS2",
        "_PYI_APPLICATION_HOME_DIR",
        "_PYI_ARCHIVE_FILE",
        "_PYI_PARENT_PROCESS_LEVEL",
        "QT_PLUGIN_PATH",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "TCL_LIBRARY",
        "TK_LIBRARY",
    ):
        env.pop(key, None)

    path_val = env.get("PATH") or env.get("Path") or ""
    if path_val:
        clean_parts = [p for p in path_val.split(os.pathsep) if "_mei" not in p.lower()]
        cleaned = os.pathsep.join(clean_parts)
        if "PATH" in env:
            env["PATH"] = cleaned
        if "Path" in env:
            env["Path"] = cleaned
    return env


def build_windows_update_script(
    extracted_dir: Path,
    target_exe: Path,
    current_pid: int,
    launch_after: bool = True,
    log_path: Optional[Path] = None,
) -> str:
    """Builds a UTF-8 PowerShell updater script supporting onefile & onedir swaps (never touches data/)."""
    src_dir = Path(extracted_dir)
    src_exe = src_dir / "Crashing-RDP.exe"
    dst_exe = Path(target_exe)
    dst_dir = dst_exe.parent
    bak_exe = dst_exe.with_suffix(".bak.exe")
    src_internal = src_dir / "_internal"
    dst_internal = dst_dir / "_internal"
    new_internal = dst_dir / "_internal.new"
    bak_internal = dst_dir / "_internal.bak"
    resolved_log = Path(log_path) if log_path else (src_dir.parent / "update.log")

    launch_flag = "$true" if launch_after else "$false"
    lines = [
        "$ErrorActionPreference = 'Stop'",
        f"$SrcDir = {_ps_quote(str(src_dir))}",
        f"$SrcExe = {_ps_quote(str(src_exe))}",
        f"$SrcInternal = {_ps_quote(str(src_internal))}",
        f"$DstDir = {_ps_quote(str(dst_dir))}",
        f"$DstExe = {_ps_quote(str(dst_exe))}",
        f"$BakExe = {_ps_quote(str(bak_exe))}",
        f"$DstInternal = {_ps_quote(str(dst_internal))}",
        f"$NewInternal = {_ps_quote(str(new_internal))}",
        f"$BakInternal = {_ps_quote(str(bak_internal))}",
        f"$LogFile = {_ps_quote(str(resolved_log))}",
        f"$CurrentPid = {int(current_pid)}",
        f"$LaunchAfter = {launch_flag}",
        "",
        "function Write-Log([string]$Msg) {",
        "  try {",
        "    $ts = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff')",
        "    Add-Content -LiteralPath $LogFile -Value \"[$ts] $Msg\" -Encoding UTF8",
        "  } catch {}",
        "}",
        "",
        "function Test-TargetRunning {",
        "  try {",
        "    $p = Get-Process -Id $CurrentPid -ErrorAction SilentlyContinue",
        "    if ($null -ne $p) { return $true }",
        "  } catch {}",
        "  try {",
        "    $targetNorm = [System.IO.Path]::GetFullPath($DstExe).ToLowerInvariant()",
        "    $procs = Get-CimInstance Win32_Process -Filter \"Name='Crashing-RDP.exe'\" -ErrorAction SilentlyContinue",
        "    foreach ($proc in $procs) {",
        "      if ($proc.ExecutablePath) {",
        "        $pn = [System.IO.Path]::GetFullPath($proc.ExecutablePath).ToLowerInvariant()",
        "        if ($pn -eq $targetNorm) { return $true }",
        "      }",
        "    }",
        "  } catch {}",
        "  return $false",
        "}",
        "",
        "function Invoke-Retry([string]$Label, [scriptblock]$Action, [int]$Attempts = 15, [int]$DelayMs = 500) {",
        "  $lastErr = $null",
        "  for ($i = 1; $i -le $Attempts; $i++) {",
        "    try {",
        "      & $Action",
        "      return",
        "    } catch {",
        "      $lastErr = $_",
        "      Write-Log \"Retry $i/$Attempts failed for $Label : $($_.Exception.Message)\"",
        "      Start-Sleep -Milliseconds $DelayMs",
        "    }",
        "  }",
        "  throw \"Failed $Label after $Attempts attempts: $($lastErr.Exception.Message)\"",
        "}",
        "",
        "Write-Log \"Updater started: src=$SrcDir dst=$DstExe pid=$CurrentPid launch=$LaunchAfter\"",
        "if (-not (Test-Path -LiteralPath $SrcExe)) {",
        "  Write-Log \"ERROR: Missing source executable $SrcExe\"",
        "  exit 2",
        "}",
        "",
        "$deadline = (Get-Date).AddSeconds(30)",
        "while ((Get-Date) -lt $deadline) {",
        "  if (-not (Test-TargetRunning)) { break }",
        "  Start-Sleep -Milliseconds 400",
        "}",
        "if (Test-TargetRunning) {",
        "  Write-Log 'WARNING: Target process still detected after 30s wait; proceeding with retry loop.'",
        "}",
        "Start-Sleep -Milliseconds 500",
        "",
        "$exeBackedUp = $false",
        "$internalBackedUp = $false",
        "$internalStaged = $false",
        "$installed = $false",
        "",
        "try {",
        "  $srcSize = (Get-Item -LiteralPath $SrcExe).Length",
        "  if (Test-Path -LiteralPath $BakExe) { Remove-Item -LiteralPath $BakExe -Force -ErrorAction SilentlyContinue }",
        "  if (Test-Path -LiteralPath $NewInternal) { Remove-Item -LiteralPath $NewInternal -Recurse -Force -ErrorAction SilentlyContinue }",
        "  if (Test-Path -LiteralPath $BakInternal) { Remove-Item -LiteralPath $BakInternal -Recurse -Force -ErrorAction SilentlyContinue }",
        "",
        "  if (Test-Path -LiteralPath $SrcInternal) {",
        "    Write-Log 'Staging _internal directory to _internal.new'",
        "    Invoke-Retry 'Copy _internal.new' { Copy-Item -LiteralPath $SrcInternal -Destination $NewInternal -Recurse -Force }",
        "    $internalStaged = $true",
        "  }",
        "",
        "  if (Test-Path -LiteralPath $DstExe) {",
        "    Write-Log 'Backing up existing Crashing-RDP.exe'",
        "    Invoke-Retry 'Backup Crashing-RDP.exe' { Move-Item -LiteralPath $DstExe -Destination $BakExe -Force }",
        "    $exeBackedUp = $true",
        "  }",
        "",
        "  if ($internalStaged) {",
        "    if (Test-Path -LiteralPath $DstInternal) {",
        "      Write-Log 'Backing up existing _internal directory'",
        "      Invoke-Retry 'Backup _internal' { Move-Item -LiteralPath $DstInternal -Destination $BakInternal -Force }",
        "      $internalBackedUp = $true",
        "    }",
        "    Write-Log 'Promoting _internal.new -> _internal'",
        "    Invoke-Retry 'Move _internal.new' { Move-Item -LiteralPath $NewInternal -Destination $DstInternal -Force }",
        "  }",
        "",
        "  Write-Log 'Copying new Crashing-RDP.exe'",
        "  Invoke-Retry 'Copy Crashing-RDP.exe' { Copy-Item -LiteralPath $SrcExe -Destination $DstExe -Force }",
        "  $dstSize = (Get-Item -LiteralPath $DstExe).Length",
        "  if ($dstSize -ne $srcSize) {",
        "    throw \"Executable size mismatch: expected=$srcSize actual=$dstSize\"",
        "  }",
        "  $installed = $true",
        "",
        "  foreach ($aux in @('GUIA_DE_USUARIO.md', 'Crashing-Games-CodeSigning.cer', 'Instalar-Certificado-Crashing-Games.bat')) {",
        "    $auxSrc = Join-Path $SrcDir $aux",
        "    $auxDst = Join-Path $DstDir $aux",
        "    if (Test-Path -LiteralPath $auxSrc) {",
        "      try { Copy-Item -LiteralPath $auxSrc -Destination $auxDst -Force } catch { Write-Log \"Aux copy skipped ($aux): $($_.Exception.Message)\" }",
        "    }",
        "  }",
        "",
        "  if (Test-Path -LiteralPath $BakExe) { Remove-Item -LiteralPath $BakExe -Force -ErrorAction SilentlyContinue }",
        "  if (Test-Path -LiteralPath $BakInternal) { Remove-Item -LiteralPath $BakInternal -Recurse -Force -ErrorAction SilentlyContinue }",
        "  Write-Log \"SUCCESS: Updated $DstExe ($dstSize bytes)\"",
        "} catch {",
        "  Write-Log \"ERROR: $($_.Exception.Message)\"",
        "  if (Test-Path -LiteralPath $NewInternal) { Remove-Item -LiteralPath $NewInternal -Recurse -Force -ErrorAction SilentlyContinue }",
        "  if ($internalBackedUp -and (Test-Path -LiteralPath $BakInternal)) {",
        "    try {",
        "      if (Test-Path -LiteralPath $DstInternal) { Remove-Item -LiteralPath $DstInternal -Recurse -Force -ErrorAction SilentlyContinue }",
        "      Move-Item -LiteralPath $BakInternal -Destination $DstInternal -Force",
        "      Write-Log 'Rolled back _internal from backup'",
        "    } catch { Write-Log \"Rollback _internal failed: $($_.Exception.Message)\" }",
        "  }",
        "  if ($exeBackedUp -and (Test-Path -LiteralPath $BakExe)) {",
        "    try {",
        "      Move-Item -LiteralPath $BakExe -Destination $DstExe -Force",
        "      Write-Log 'Rolled back Crashing-RDP.exe from backup'",
        "    } catch { Write-Log \"Rollback exe failed: $($_.Exception.Message)\" }",
        "  }",
        "}",
        "",
        "if ($LaunchAfter -and (Test-Path -LiteralPath $DstExe)) {",
        "  try {",
        "    Start-Process -FilePath $DstExe -WorkingDirectory $DstDir",
        "    Write-Log \"Launched $DstExe (installed=$installed)\"",
        "  } catch {",
        "    Write-Log \"Failed to relaunch $DstExe : $($_.Exception.Message)\"",
        "  }",
        "}",
        "if (-not $installed) { exit 1 }",
    ]
    return "\r\n".join(lines) + "\r\n"


def launch_windows_self_update(
    extracted_dir: Path,
    target_exe: Optional[Path] = None,
    current_pid: Optional[int] = None,
    launch_after: bool = True,
) -> tuple[bool, str]:
    """Writes and launches a hidden PowerShell updater to swap Crashing-RDP.exe (and _internal/) and relaunch."""
    if sys.platform != "win32":
        return False, "Auto-actualización directa disponible en Windows (.exe)."

    app_root = find_extracted_app_root(Path(extracted_dir))
    if app_root is None:
        return False, "El paquete descargado no contiene Crashing-RDP.exe."

    tgt = Path(target_exe) if target_exe else Path(sys.executable)
    pid = int(current_pid if current_pid is not None else os.getpid())
    work_root = Path(extracted_dir).parent
    ps1_path = work_root / "crdp_apply_update.ps1"
    log_path = work_root / "update.log"
    script_text = build_windows_update_script(
        app_root,
        tgt,
        pid,
        launch_after=launch_after,
        log_path=log_path,
    )
    ps1_path.write_text(script_text, encoding="utf-8-sig", newline="")

    try:
        creation_flags = _CREATE_NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(ps1_path),
            ],
            creationflags=creation_flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=_build_clean_subprocess_env(),
            close_fds=True,
        )
        return True, "Actualizador iniciado."
    except Exception as exc:
        return False, f"No se pudo iniciar el actualizador: {exc}"


_HEADING_BUCKET_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("fixes", ("correcc", "bug", "fix", "estabilidad", "seguridad", "reparac")),
    ("content", ("contenido", "content", "visual", "tema", "diseñ", "guía", "manual", "document")),
    ("features", ("nueva", "nuevo", "feature", "mejora", "funcionalidad", "novedad")),
)

_FIX_KEYWORDS = (
    "fix",
    "bug",
    "correg",
    "correcc",
    "repar",
    "solucion",
    "freeze",
    "congel",
    "crash",
    "error",
    "estabilidad",
    "seguridad",
    "ssl",
    "cierre",
    "fuga",
    "bloqueo",
)
_CONTENT_KEYWORDS = (
    "contenido",
    "content",
    "tema",
    "theme",
    "estilo",
    "icono",
    "ícono",
    "guía",
    "guia",
    "manual",
    "visual",
    "diseño",
    "skin",
)
_FEATURE_KEYWORDS = (
    "feature",
    "nueva",
    "nuevo",
    "agreg",
    "incorpor",
    "añad",
    "add",
    "new",
    "función",
    "funcion",
    "funciones",
    "herramienta",
    "soporte",
    "auto-actualiz",
    "actualiz",
    "predeterminad",
    "export",
    "import",
    "alerta",
)


def categorize_release_notes(notes: str) -> dict[str, list[str]]:
    """Classifies markdown release notes into features, content, bug fixes, and other."""
    buckets: dict[str, list[str]] = {
        "features": [],
        "content": [],
        "fixes": [],
        "other": [],
    }
    active_section: Optional[str] = None
    for raw_line in (notes or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            h_low = line.lstrip("#").strip().lower()
            active_section = None
            for b_key, hints in _HEADING_BUCKET_HINTS:
                if any(h in h_low for h in hints):
                    active_section = b_key
                    break
            continue

        clean = re.sub(r"^[-*•]+\s*", "", line)
        clean = re.sub(r"^\d+[.)]\s*", "", clean).strip()
        if not clean:
            continue

        low = clean.lower()
        if any(k in low for k in _FIX_KEYWORDS):
            target = "fixes"
        elif any(k in low for k in _CONTENT_KEYWORDS):
            target = "content"
        elif any(k in low for k in _FEATURE_KEYWORDS):
            target = "features"
        elif active_section is not None:
            target = active_section
        else:
            target = "other"

        buckets[target].append(clean)
    return buckets


def summarize_change_badges(categorized: dict[str, list[str]]) -> list[str]:
    """Returns concise human-readable category badges present in the release."""
    badges: list[str] = []
    if categorized.get("fixes"):
        badges.append(f"Correcciones de bugs ({len(categorized['fixes'])})")
    if categorized.get("features"):
        badges.append(f"Nuevas funciones / Features ({len(categorized['features'])})")
    if categorized.get("content"):
        badges.append(f"Nuevos contenidos ({len(categorized['content'])})")
    if categorized.get("other"):
        badges.append(f"Otras mejoras ({len(categorized['other'])})")
    return badges


def save_pending_update_summary(data_dir: Path, previous_version: str, release: ReleaseInfo) -> None:
    """Stores release metadata in data_dir/just_updated.json to display after restart."""
    from datetime import datetime

    p = Path(data_dir)
    p.mkdir(parents=True, exist_ok=True)
    payload = {
        "previous_version": str(previous_version),
        "new_version": str(release.version),
        "tag_name": str(release.tag_name),
        "notes": str(release.notes),
        "html_url": str(release.html_url),
        "installed_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    try:
        (p / "just_updated.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass


def consume_pending_update_summary(data_dir: Path, current_version: str = APP_VERSION) -> Optional[dict]:
    """Reads and removes data_dir/just_updated.json only if current_version >= expected new_version."""
    marker = Path(data_dir) / "just_updated.json"
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        marker.unlink(missing_ok=True)
        if not isinstance(data, dict):
            return None
        new_ver = str(data.get("new_version") or "").strip()
        if new_ver and parse_version_tuple(current_version) < parse_version_tuple(new_ver):
            return None
        return data
    except Exception:
        try:
            marker.unlink(missing_ok=True)
        except OSError:
            pass
        return None


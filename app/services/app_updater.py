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


def build_windows_update_script(
    extracted_dir: Path,
    target_exe: Path,
    current_pid: int,
) -> str:
    """Builds the detached Windows .cmd updater script (never modifies data/)."""
    src_exe = extracted_dir / "Crashing-RDP.exe"
    target_dir = target_exe.parent
    bak_exe = target_exe.with_suffix(".bak.exe")
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        f'set "SRC_DIR={extracted_dir}"\r\n'
        f'set "SRC_EXE={src_exe}"\r\n'
        f'set "DST_EXE={target_exe}"\r\n'
        f'set "BAK_EXE={bak_exe}"\r\n'
        f'set "DST_DIR={target_dir}"\r\n'
        ":waitloop\r\n"
        f'tasklist /FI "PID eq {int(current_pid)}" 2>NUL | find /I "{int(current_pid)}" >NUL\r\n'
        "if not errorlevel 1 (\r\n"
        "  timeout /t 1 /nobreak >NUL\r\n"
        "  goto waitloop\r\n"
        ")\r\n"
        "timeout /t 1 /nobreak >NUL\r\n"
        'if exist "%BAK_EXE%" del /f /q "%BAK_EXE%" >NUL 2>&1\r\n'
        'if exist "%DST_EXE%" move /y "%DST_EXE%" "%BAK_EXE%" >NUL 2>&1\r\n'
        'copy /y "%SRC_EXE%" "%DST_EXE%" >NUL\r\n'
        'if errorlevel 1 (\r\n'
        '  if exist "%BAK_EXE%" move /y "%BAK_EXE%" "%DST_EXE%" >NUL 2>&1\r\n'
        "  exit /b 1\r\n"
        ")\r\n"
        'if exist "%SRC_DIR%\\_internal" xcopy /e /i /y "%SRC_DIR%\\_internal" "%DST_DIR%\\_internal" >NUL 2>&1\r\n'
        'if exist "%SRC_DIR%\\GUIA_DE_USUARIO.md" copy /y "%SRC_DIR%\\GUIA_DE_USUARIO.md" "%DST_DIR%\\GUIA_DE_USUARIO.md" >NUL 2>&1\r\n'
        'if exist "%SRC_DIR%\\Crashing-Games-CodeSigning.cer" copy /y "%SRC_DIR%\\Crashing-Games-CodeSigning.cer" "%DST_DIR%\\Crashing-Games-CodeSigning.cer" >NUL 2>&1\r\n'
        'if exist "%SRC_DIR%\\Instalar-Certificado-Crashing-Games.bat" copy /y "%SRC_DIR%\\Instalar-Certificado-Crashing-Games.bat" "%DST_DIR%\\Instalar-Certificado-Crashing-Games.bat" >NUL 2>&1\r\n'
        'start "" "%DST_EXE%"\r\n'
        'del /f /q "%BAK_EXE%" >NUL 2>&1\r\n'
        "endlocal\r\n"
    )


def launch_windows_self_update(
    extracted_dir: Path,
    target_exe: Optional[Path] = None,
    current_pid: Optional[int] = None,
) -> tuple[bool, str]:
    """Writes and launches a detached .cmd updater to swap Crashing-RDP.exe and relaunch."""
    if sys.platform != "win32":
        return False, "Auto-actualización directa disponible en Windows (.exe)."

    ext = Path(extracted_dir)
    new_exe = ext / "Crashing-RDP.exe"
    if not new_exe.is_file():
        return False, "El paquete descargado no contiene Crashing-RDP.exe."

    tgt = Path(target_exe) if target_exe else Path(sys.executable)
    pid = int(current_pid if current_pid is not None else os.getpid())
    cmd_path = ext.parent / "crdp_apply_update.cmd"
    cmd_path.write_text(build_windows_update_script(ext, tgt, pid), encoding="utf-8")

    try:
        subprocess.Popen(
            ["cmd.exe", "/c", str(cmd_path)],
            creationflags=_CREATE_NO_WINDOW | getattr(subprocess, "DETACHED_PROCESS", 0x00000008),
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


def consume_pending_update_summary(data_dir: Path) -> Optional[dict]:
    """Reads and removes data_dir/just_updated.json so the summary shows once post-update."""
    marker = Path(data_dir) / "just_updated.json"
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        marker.unlink(missing_ok=True)
        return data if isinstance(data, dict) else None
    except Exception:
        try:
            marker.unlink(missing_ok=True)
        except OSError:
            pass
        return None


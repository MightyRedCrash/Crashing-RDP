"""Themed Auto-Update prompt and Post-Update Categorized Summary dialogs."""

from __future__ import annotations

import html
from pathlib import Path
import sys
from typing import Callable, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from app.core.i18n import tr
from app.core.thread_utils import retire_worker
from app.services.app_updater import (
    DownloadUpdateWorker,
    ReleaseInfo,
    categorize_release_notes,
    launch_windows_self_update,
    save_pending_update_summary,
)
from app.ui.theme import Colors, svg_icon

def _bucket_meta() -> tuple[tuple[str, str, str], ...]:
    return (
        ("fixes", tr("Correcciones de bugs", "Bug Fixes"), Colors.SUCCESS),
        ("features", tr("Nuevas funciones / Features", "New Features"), Colors.ACCENT_BORDER),
        ("content", tr("Nuevos contenidos", "New Content"), Colors.CYAN),
        ("other", tr("Otras mejoras", "Other Improvements"), Colors.WARNING),
    )


def _render_categorized_html(notes: str) -> tuple[dict[str, list[str]], str]:
    cats = categorize_release_notes(notes)
    blocks: list[str] = []
    for key, label, color in _bucket_meta():
        items = cats.get(key) or []
        if not items:
            continue
        lis = "".join(f"<li>{html.escape(it)}</li>" for it in items)
        blocks.append(f"<h3 style='color:{color}; margin:8px 0 4px 0;'>{html.escape(label)}</h3><ul>{lis}</ul>")

    if not blocks:
        raw = html.escape(
            notes
            or tr(
                "Esta actualización incluye mejoras generales de estabilidad y rendimiento.",
                "This update includes general stability and performance improvements.",
            )
        )
        blocks.append(f"<p>{raw.replace(chr(10), '<br/>')}</p>")

    body = "".join(blocks)
    doc = (
        f"<html><body style='color:{Colors.TEXT_PRIMARY}; font-family:{Colors.FONT_FAMILY}; font-size:12.5px;'>"
        f"{body}</body></html>"
    )
    return cats, doc


def _build_category_pills_row(cats: dict[str, list[str]]) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(6)
    any_pill = False
    for key, label, col in _bucket_meta():
        cnt = len(cats.get(key) or [])
        if cnt <= 0:
            continue
        any_pill = True
        pill = QLabel(f"  {label}: {cnt}  ")
        pill.setStyleSheet(
            f"background-color: {Colors.BG_ELEVATED}; color: {col}; "
            f"border: 1px solid {col}; border-radius: 10px; "
            f"padding: 2px 6px; font-size: 11px; font-weight: 700;"
        )
        row.addWidget(pill)
    if not any_pill:
        pill = QLabel(tr("  Mantenimiento general  ", "  General maintenance  "))
        pill.setStyleSheet(
            f"background-color: {Colors.BG_ELEVATED}; color: {Colors.CYAN}; "
            f"border: 1px solid {Colors.BORDER}; border-radius: 10px; padding: 2px 6px; font-size: 11px;"
        )
        row.addWidget(pill)
    row.addStretch(1)
    return row


class UpdateDialog(QDialog):
    """Offers downloading and replacing the current executable with a newer GitHub release."""

    restart_requested = Signal()

    def __init__(
        self,
        release: ReleaseInfo,
        current_version: str,
        data_dir: Path,
        on_skip: Optional[Callable[[str], None]] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.release = release
        self.current_version = current_version
        self.data_dir = Path(data_dir)
        self._on_skip = on_skip
        self._dl_worker: Optional[DownloadUpdateWorker] = None

        self.setWindowTitle(
            tr(
                f"Nueva versión disponible · Crashing-RDP {release.version}",
                f"Update Available · Crashing-RDP {release.version}",
            )
        )
        self.setMinimumSize(560, 440)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(svg_icon("win_update", Colors.CYAN, 28).pixmap(28, 28))
        hdr.addWidget(ico)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        lbl_t = QLabel(
            tr(
                f"Hay una nueva versión disponible: v{release.version}",
                f"A new version is available: v{release.version}",
            )
        )
        lbl_t.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        lbl_s = QLabel(
            tr(
                f"Versión instalada: v{current_version}  ·  Paquete: {release.asset_name or release.tag_name}",
                f"Installed version: v{current_version}  ·  Package: {release.asset_name or release.tag_name}",
            )
        )
        lbl_s.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED};")
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_s)
        hdr.addLayout(title_col, 1)
        root.addLayout(hdr)

        cats, notes_html = _render_categorized_html(release.notes)
        root.addLayout(_build_category_pills_row(cats))

        frame = QFrame()
        frame.setObjectName("MetricCard")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(10, 10, 10, 10)
        self.notes_browser = QTextBrowser()
        self.notes_browser.setOpenExternalLinks(True)
        self.notes_browser.setHtml(notes_html)
        fl.addWidget(self.notes_browser, 1)
        root.addWidget(frame, 1)

        self.lbl_status = QLabel(
            tr(
                "Al actualizar, se reemplazará el ejecutable conservando intactos tus servidores, claves DPAPI y datos.",
                "Updating replaces the executable while preserving all your servers, DPAPI credentials, and data.",
            )
        )
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        root.addWidget(self.lbl_status)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        root.addWidget(self.progress)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_skip = QPushButton(tr("Omitir esta versión", "Skip this version"))
        self.btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip.clicked.connect(self._skip_version)
        btns.addWidget(self.btn_skip)

        btns.addStretch(1)

        self.btn_later = QPushButton(tr("Más tarde", "Later"))
        self.btn_later.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_later.clicked.connect(self.reject)
        btns.addWidget(self.btn_later)

        can_self_update = (
            sys.platform == "win32" and getattr(sys, "frozen", False) and bool(release.download_url)
        )
        btn_txt = (
            tr("  Actualizar ahora", "  Restart & Update")
            if can_self_update
            else tr("  Abrir descarga en GitHub", "  Open GitHub Download")
        )
        self.btn_update = QPushButton(btn_txt)
        self.btn_update.setObjectName("PrimaryBtn")
        self.btn_update.setIcon(svg_icon("win_update", Colors.ON_ACCENT, 14))
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.clicked.connect(lambda: self._start_update(can_self_update))
        btns.addWidget(self.btn_update)
        root.addLayout(btns)

    def _skip_version(self) -> None:
        if callable(self._on_skip):
            self._on_skip(self.release.version)
        self.reject()

    def _start_update(self, can_self_update: bool) -> None:
        if not can_self_update:
            save_pending_update_summary(self.data_dir, self.current_version, self.release)
            QDesktopServices.openUrl(QUrl(self.release.html_url))
            self.accept()
            return

        self.btn_update.setEnabled(False)
        self.btn_skip.setEnabled(False)
        self.btn_later.setText(tr("Cancelar", "Cancel"))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.lbl_status.setText(
            tr(
                f"Descargando {self.release.asset_name} desde GitHub...",
                f"Downloading {self.release.asset_name} from GitHub...",
            )
        )

        self._dl_worker = DownloadUpdateWorker(self.release, parent=self)
        self._dl_worker.progress.connect(self.progress.setValue)
        self._dl_worker.download_ready.connect(self._on_download_ready)
        self._dl_worker.download_failed.connect(self._on_download_failed)
        self._dl_worker.start()

    def _on_download_ready(self, extracted_dir: str) -> None:
        self.lbl_status.setText(
            tr(
                "Paquete verificado. Preparando reemplazo seguro y reinicio...",
                "Package verified. Preparing safe replacement and restart...",
            )
        )
        save_pending_update_summary(self.data_dir, self.current_version, self.release)
        ok, detail = launch_windows_self_update(Path(extracted_dir))
        if not ok:
            self._on_download_failed(detail)
            return
        self.restart_requested.emit()
        self.accept()

    def _on_download_failed(self, err: str) -> None:
        self.progress.setVisible(False)
        self.btn_update.setEnabled(True)
        self.btn_skip.setEnabled(True)
        self.btn_later.setText(tr("Más tarde", "Later"))
        self.lbl_status.setText(tr(f"No se pudo completar la descarga: {err}", f"Download failed: {err}"))

    def closeEvent(self, event) -> None:
        if self._dl_worker is not None:
            retire_worker(
                self._dl_worker,
                self._dl_worker.progress,
                self._dl_worker.download_ready,
                self._dl_worker.download_failed,
            )
            self._dl_worker = None
        super().closeEvent(event)


class PostUpdateSummaryDialog(QDialog):
    """Shown once after an update installs, explicitly detailing bugs fixed, features & content."""

    def __init__(self, summary: dict, parent=None) -> None:
        super().__init__(parent)
        prev_v = str(summary.get("previous_version") or tr("anterior", "previous"))
        new_v = str(summary.get("new_version") or tr("actual", "current"))
        notes = str(summary.get("notes") or "")
        html_url = str(summary.get("html_url") or "")
        installed_at = str(summary.get("installed_at") or "")

        self.setWindowTitle(
            tr(
                f"Actualización completada · Crashing-RDP v{new_v}",
                f"Update Complete · Crashing-RDP v{new_v}",
            )
        )
        self.setMinimumSize(560, 420)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(svg_icon("check", Colors.SUCCESS, 28).pixmap(28, 28))
        hdr.addWidget(ico)

        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        lbl_t = QLabel(
            tr(
                f"¡Actualización instalada con éxito!  v{prev_v} → v{new_v}",
                f"Update installed successfully!  v{prev_v} → v{new_v}",
            )
        )
        lbl_t.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.SUCCESS};")
        sub_txt = (
            tr(
                f"Novedades incluidas en esta versión ({installed_at}):",
                f"What's included in this release ({installed_at}):",
            )
            if installed_at
            else tr("Novedades incluidas en esta versión:", "What's included in this release:")
        )
        lbl_s = QLabel(sub_txt)
        lbl_s.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        tcol.addWidget(lbl_t)
        tcol.addWidget(lbl_s)
        hdr.addLayout(tcol, 1)
        root.addLayout(hdr)

        cats, notes_html = _render_categorized_html(notes)
        root.addLayout(_build_category_pills_row(cats))

        frame = QFrame()
        frame.setObjectName("MetricCard")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(10, 10, 10, 10)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(notes_html)
        fl.addWidget(browser, 1)
        root.addWidget(frame, 1)

        btns = QHBoxLayout()
        if html_url:
            btn_gh = QPushButton(tr("Ver notas en GitHub", "View Notes on GitHub"))
            btn_gh.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_gh.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(html_url)))
            btns.addWidget(btn_gh)
        btns.addStretch(1)
        btn_ok = QPushButton(tr("  ¡Entendido!", "  Got it!"))
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

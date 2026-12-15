r"""Server file search view (local & external drives) with live Local (C:\) vs Remote (\\host\C$) path toggle."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.core.models import ServerConnection
from app.core.thread_utils import retire_worker
from app.services.file_search_service import (
    FileSearchResult,
    FileSearchWorker,
    format_file_size,
    format_search_path,
)
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.flow_layout import WrapFlowLayout

_LOCAL_SEARCH_ID = "__local_pc__"


class FileSearchView(QWidget):
    """Search files across local and external drives of any configured server or local PC."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._worker: Optional[FileSearchWorker] = None
        self._results: list[FileSearchResult] = []
        self._remote_path_mode: bool = False  # False -> C:\..., True -> \\host\C$\...

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Header with right-aligned Local / Remote path format toggle
        hdr = QHBoxLayout()
        hdr.setSpacing(8)

        self.lbl_title = QLabel(tr("Búsqueda de Archivos", "File Search"))
        hdr.addWidget(self.lbl_title)

        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("Mono")
        hdr.addWidget(self.lbl_count)

        hdr.addStretch(1)

        # Toggle button on the right to switch displayed & default copied path format (C:\ vs \\host\C$\)
        self.btn_path_mode = QPushButton(tr(" Ruta: Local (C:\\)", " Path: Local (C:\\)"))
        self.btn_path_mode.setCheckable(True)
        self.btn_path_mode.setFixedHeight(28)
        self.btn_path_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_path_mode.setToolTip(
            tr(
                "Intercalá cómo se muestra la ruta en los resultados:\n"
                "• Formato Local: C:\\Carpeta\\archivo.pdf\n"
                "• Formato Remoto (C$): \\\\servidor\\C$\\Carpeta\\archivo.pdf",
                "Toggle how paths are shown in search results:\n"
                "• Local format: C:\\Folder\\file.pdf\n"
                "• Remote format (C$): \\\\server\\C$\\Folder\\file.pdf",
            )
        )
        self.btn_path_mode.toggled.connect(self._on_path_mode_toggled)
        hdr.addWidget(self.btn_path_mode)
        root.addLayout(hdr)

        # Compact search toolbar
        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        sl = WrapFlowLayout(strip, margin=10, h_spacing=8, v_spacing=8)

        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(145)
        self.cb_server.setMaximumWidth(220)
        sl.addWidget(self.cb_server)

        self.cb_scope = QComboBox()
        self.cb_scope.setMinimumWidth(145)
        self.cb_scope.addItem("Todos (Locales + Externos)", "all")
        self.cb_scope.addItem("Solo discos locales", "local")
        self.cb_scope.addItem("Solo externos / red", "external")
        for letter in ("C:", "D:", "E:", "F:", "G:"):
            self.cb_scope.addItem(f"Unidad {letter}\\", letter)
        sl.addWidget(self.cb_scope)

        self.ed_query = QLineEdit()
        self.ed_query.setMinimumWidth(160)
        self.ed_query.setPlaceholderText(
            tr(
                "Nombre o patrón (ej: factura, *.pdf, Softland, *.log)...",
                "Name or pattern (e.g. invoice, *.pdf, Softland, *.log)...",
            )
        )
        self.ed_query.setClearButtonEnabled(True)
        self.ed_query.returnPressed.connect(self.start_search)
        sl.addWidget(self.ed_query)

        self.btn_search = QPushButton(tr("  Buscar", "  Search"))
        self.btn_search.setObjectName("PrimaryBtn")
        self.btn_search.setFixedHeight(32)
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.clicked.connect(self.toggle_search)
        sl.addWidget(self.btn_search)
        root.addWidget(strip)

        # Status / feedback strip
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.lbl_status = QLabel("Elegí un servidor, escribí el archivo a buscar y presioná Enter.")
        status_row.addWidget(self.lbl_status, 1)

        self.lbl_copied = QLabel("")
        self.lbl_copied.setObjectName("Mono")
        status_row.addWidget(self.lbl_copied)
        root.addLayout(status_row)

        # Results table
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Archivo", "Disco", "Ruta", "Tamaño", "Modificado", "Copiar"])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._open_row_menu)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)

        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 210)
        self.table.setColumnWidth(5, 118)
        root.addWidget(self.table, 1)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2600)
        self._toast_timer.timeout.connect(lambda: self.lbl_copied.setText(""))

        self.refresh_theme()

    def refresh_language(self) -> None:
        self.lbl_title.setText(tr("Búsqueda de Archivos", "File Search"))
        if self.btn_path_mode.isChecked():
            self.btn_path_mode.setText(tr(" Ruta: Remota (C$)", " Path: Remote (C$)"))
        else:
            self.btn_path_mode.setText(tr(" Ruta: Local (C:\\)", " Path: Local (C:\\)"))
        self.ed_query.setPlaceholderText(
            tr(
                "Nombre o patrón (ej: factura, *.pdf, Softland, *.log)...",
                "Name or pattern (e.g. invoice, *.pdf, Softland, *.log)...",
            )
        )
        searching = getattr(self, "_worker", None) is not None and self._worker.isRunning()
        if not searching:
            self.btn_search.setText(tr("  Buscar", "  Search"))
        else:
            self.btn_search.setText(tr("  Detener", "  Stop"))

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self.lbl_count.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED};")
        self.lbl_status.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_copied.setStyleSheet(f"font-size: 11.5px; color: {Colors.SUCCESS}; font-weight: 600;")
        self._style_path_mode_btn()
        if not (self._worker and self._worker.isRunning()):
            self.btn_search.setIcon(svg_icon("search", Colors.ON_ACCENT, 14))

    def _style_path_mode_btn(self) -> None:
        if self._remote_path_mode:
            self.btn_path_mode.setText(" Ruta: Remota (C$)")
            self.btn_path_mode.setIcon(svg_icon("server", Colors.ACCENT, 14))
            self.btn_path_mode.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.ACCENT_SOFT}; color: {Colors.PILL_TEXT}; "
                f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: {Colors.RADIUS_CTRL}; "
                f"padding: 0 10px; font-size: 12px; font-weight: 600; }}"
            )
        else:
            self.btn_path_mode.setText(" Ruta: Local (C:\\)")
            self.btn_path_mode.setIcon(svg_icon("harddrive", Colors.CYAN, 14))
            self.btn_path_mode.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.BG_ELEVATED}; color: {Colors.TEXT_PRIMARY}; "
                f"border: 1px solid {Colors.BORDER_STRONG}; border-radius: {Colors.RADIUS_CTRL}; "
                f"padding: 0 10px; font-size: 12px; font-weight: 600; }}"
            )

    def _on_path_mode_toggled(self, remote: bool) -> None:
        self._remote_path_mode = bool(remote)
        self._style_path_mode_btn()
        # Live-update path column on every visible row so user can verify Local (C:\) vs Remote (\\host\C$\)
        for row_idx, res in enumerate(self._results):
            if row_idx < self.table.rowCount():
                item = self.table.item(row_idx, 2)
                if item is not None:
                    formatted = format_search_path(res.local_path, res.host, self._remote_path_mode)
                    item.setText(formatted)
                    item.setToolTip(formatted)

    def set_servers(self, servers: list[ServerConnection]) -> None:
        self._servers = list(servers)
        cur_id = self.cb_server.currentData()
        self.cb_server.blockSignals(True)
        self.cb_server.clear()
        self.cb_server.addItem("Equipo Local (localhost)", _LOCAL_SEARCH_ID)
        for s in self._servers:
            self.cb_server.addItem(f"{s.name or s.host} ({s.host})", s.id)
        if cur_id:
            idx = self.cb_server.findData(cur_id)
            if idx >= 0:
                self.cb_server.setCurrentIndex(idx)
        self.cb_server.blockSignals(False)

    def target_server(self, conn: ServerConnection) -> None:
        idx = self.cb_server.findData(conn.id)
        if idx >= 0:
            self.cb_server.setCurrentIndex(idx)
        self.ed_query.setFocus()
        self.ed_query.selectAll()

    def _selected_connection(self) -> ServerConnection:
        sid = self.cb_server.currentData()
        if sid and sid != _LOCAL_SEARCH_ID:
            found = next((s for s in self._servers if s.id == sid), None)
            if found is not None:
                return found
        return ServerConnection(id=_LOCAL_SEARCH_ID, name="Equipo Local", host="localhost")

    def toggle_search(self) -> None:
        if self._worker and self._worker.isRunning():
            self.stop_search()
        else:
            self.start_search()

    def start_search(self) -> None:
        query = self.ed_query.text().strip()
        if not query:
            self.ed_query.setFocus()
            return

        self.stop_search()
        self._results.clear()
        self.table.setRowCount(0)
        self.lbl_count.setText("")

        conn = self._selected_connection()
        scope = str(self.cb_scope.currentData() or "all")
        self.lbl_status.setText(f"Iniciando búsqueda de '{query}' en {conn.name or conn.host}...")

        self._worker = FileSearchWorker(conn=conn, query=query, scope=scope, parent=self)
        self._worker.result_found.connect(self._on_result_found)
        self._worker.status_changed.connect(self.lbl_status.setText)
        self._worker.search_error.connect(self._on_error)
        self._worker.search_finished.connect(self._on_finished)
        self._worker.start()

        self.btn_search.setText("  Detener")
        self.btn_search.setObjectName("DangerBtn")
        self.btn_search.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_search.style().unpolish(self.btn_search)
        self.btn_search.style().polish(self.btn_search)

    def stop_search(self) -> None:
        if self._worker is not None:
            retire_worker(
                self._worker,
                self._worker.result_found,
                self._worker.status_changed,
                self._worker.search_error,
                self._worker.search_finished,
            )
            self._worker = None
        self._restore_btn()

    def _restore_btn(self) -> None:
        self.btn_search.setText("  Buscar")
        self.btn_search.setObjectName("PrimaryBtn")
        self.btn_search.setIcon(svg_icon("search", Colors.ON_ACCENT, 14))
        self.btn_search.style().unpolish(self.btn_search)
        self.btn_search.style().polish(self.btn_search)

    def _on_result_found(self, res: FileSearchResult) -> None:
        self._results.append(res)
        row = self.table.rowCount()
        self.table.insertRow(row)

        name_lbl = f"📁 {res.name}" if res.is_dir else res.name
        it_name = QTableWidgetItem(name_lbl)
        it_name.setToolTip(res.name)
        self.table.setItem(row, 0, it_name)

        it_kind = QTableWidgetItem(res.drive_kind)
        it_kind.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setItem(row, 1, it_kind)

        shown_path = format_search_path(res.local_path, res.host, self._remote_path_mode)
        it_path = QTableWidgetItem(shown_path)
        it_path.setToolTip(shown_path)
        self.table.setItem(row, 2, it_path)

        it_size = QTableWidgetItem("Carpeta" if res.is_dir else format_file_size(res.size_bytes))
        it_size.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.setItem(row, 3, it_size)

        it_mod = QTableWidgetItem(res.modified_str)
        it_mod.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setItem(row, 4, it_mod)

        # Dual quick-copy cell: [C:\] (Local) and [C$] (Remote UNC)
        cell = QWidget()
        cell.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(4, 2, 4, 2)
        cl.setSpacing(4)

        b_loc = QPushButton("C:\\")
        b_loc.setFixedHeight(22)
        b_loc.setCursor(Qt.CursorShape.PointingHandCursor)
        b_loc.setToolTip(f"Copiar ruta local:\n{res.local_path}")
        b_loc.setStyleSheet("font-size: 10.5px; padding: 0 7px; font-weight: 600;")
        b_loc.clicked.connect(lambda _=False, r=res: self.copy_result_path(r, remote_mode=False))

        rem_preview = format_search_path(res.local_path, res.host, remote_mode=True)
        b_rem = QPushButton("C$")
        b_rem.setFixedHeight(22)
        b_rem.setCursor(Qt.CursorShape.PointingHandCursor)
        b_rem.setToolTip(f"Copiar ruta remota:\n{rem_preview}")
        b_rem.setStyleSheet("font-size: 10.5px; padding: 0 7px; font-weight: 600;")
        b_rem.clicked.connect(lambda _=False, r=res: self.copy_result_path(r, remote_mode=True))

        cl.addWidget(b_loc)
        cl.addWidget(b_rem)
        self.table.setCellWidget(row, 5, cell)

        self.lbl_count.setText(f"{len(self._results)} resultado(s)")

    def _on_error(self, msg: str) -> None:
        self.lbl_status.setText(msg.splitlines()[0])

    def _on_finished(self, total: int) -> None:
        self._restore_btn()
        if total == 0 and not self.lbl_status.text().startswith("No se pudo"):
            self.lbl_status.setText("Sin coincidencias para la búsqueda actual.")
        elif total > 0:
            self.lbl_status.setText(f"Búsqueda finalizada · {total} coincidencia(s) encontrada(s).")

    def copy_result_path(self, res: FileSearchResult, remote_mode: bool, folder_only: bool = False) -> str:
        raw = os.path.dirname(res.local_path) if folder_only else res.local_path
        final = format_search_path(raw, res.host, remote_mode=remote_mode)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(final)
        tag = "Remota (C$)" if remote_mode else "Local (C:\\)"
        self.lbl_copied.setText(f"Copiada [{tag}]: {final[:72]}")
        self._toast_timer.start()
        return final

    def _on_cell_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._results):
            self.copy_result_path(self._results[row], remote_mode=self._remote_path_mode)

    def _open_row_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if not (0 <= row < len(self._results)):
            return
        res = self._results[row]
        menu = QMenu(self)
        menu.addAction(
            svg_icon("copy", Colors.CYAN, 14),
            "Copiar ruta local (C:\\...)",
            lambda: self.copy_result_path(res, remote_mode=False),
        )
        menu.addAction(
            svg_icon("copy", Colors.ACCENT, 14),
            "Copiar ruta remota (\\\\servidor\\C$\\...)",
            lambda: self.copy_result_path(res, remote_mode=True),
        )
        menu.addSeparator()
        menu.addAction(
            svg_icon("harddrive", Colors.TEXT_SECONDARY, 14),
            "Copiar carpeta contenedora (modo actual)",
            lambda: self.copy_result_path(res, remote_mode=self._remote_path_mode, folder_only=True),
        )
        menu.exec(self.table.viewport().mapToGlobal(pos))

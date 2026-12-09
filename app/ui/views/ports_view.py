"""TCP Port Scanner view displaying both open and closed ports with filters."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.models import PortScanItem, ServerConnection
from app.core.thread_utils import retire_worker
from app.services.port_scanner import PORT_PRESETS, PortScanWorker, parse_ports_expression
from app.ui.theme import Colors, svg_icon


class PortsView(QWidget):
    """Port scanner workbench reporting open and closed ports."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._worker: Optional[PortScanWorker] = None
        self._results: list[PortScanItem] = []
        self._state_filter = "all"  # "all", "open", "closed"

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        self.lbl_title = QLabel("Puertos")
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        root.addWidget(self.lbl_title)

        # Controls card
        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        strip_v = QVBoxLayout(strip)
        strip_v.setContentsMargins(14, 12, 14, 12)
        strip_v.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(10)

        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(190)
        self.cb_server.currentIndexChanged.connect(self._on_server_pick)
        row1.addWidget(self.cb_server)

        self.ed_host = QLineEdit()
        self.ed_host.setPlaceholderText("IP o hostname del servidor...")
        row1.addWidget(self.ed_host, 1)

        self.cb_preset = QComboBox()
        for name in PORT_PRESETS:
            self.cb_preset.addItem(name)
        self.cb_preset.addItem("Personalizado")
        self.cb_preset.currentTextChanged.connect(self._on_preset_changed)
        self.cb_preset.setFixedWidth(165)
        row1.addWidget(self.cb_preset)

        self.btn_scan = QPushButton("  Escanear puertos")
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_scan.setIcon(svg_icon("shield", "#FFFFFF", 14))
        self.btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan.clicked.connect(self.toggle_scan)
        row1.addWidget(self.btn_scan)

        strip_v.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.lbl_ports_hdr = QLabel("Puertos:")
        self.lbl_ports_hdr.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        row2.addWidget(self.lbl_ports_hdr)

        self.ed_ports = QLineEdit()
        self.ed_ports.setObjectName("Mono")
        self.ed_ports.setPlaceholderText("Ej: 22, 80, 443, 445, 3389, 5985-5986")
        row2.addWidget(self.ed_ports, 1)
        strip_v.addLayout(row2)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        strip_v.addWidget(self.progress)

        root.addWidget(strip)

        # Summary & Filter bar
        summary_row = QHBoxLayout()
        summary_row.setSpacing(8)

        self.btn_f_all = self._make_filter_pill("Todos (0)", "all", True)
        self.btn_f_open = self._make_filter_pill("Abiertos (0)", "open", False)
        self.btn_f_closed = self._make_filter_pill("Cerrados (0)", "closed", False)
        summary_row.addWidget(self.btn_f_all)
        summary_row.addWidget(self.btn_f_open)
        summary_row.addWidget(self.btn_f_closed)
        summary_row.addStretch(1)

        self.lbl_scan_status = QLabel("Listo para escanear")
        self.lbl_scan_status.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        summary_row.addWidget(self.lbl_scan_status)

        root.addLayout(summary_row)

        # Results table
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Puerto", "Protocolo", "Servicio", "Estado", "Latencia", "Detalle / Banner"])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(2, 180)
        root.addWidget(self.table, 1)

        self._on_preset_changed(self.cb_preset.currentText())

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self.lbl_ports_hdr.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_scan_status.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        if not (self._worker and self._worker.isRunning()):
            self.btn_scan.setIcon(svg_icon("shield", Colors.ON_ACCENT, 14))
        if self._results:
            self._render_table()

    def _make_filter_pill(self, text: str, key: str, active: bool) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("PillBtn")
        btn.setProperty("active", "true" if active else "false")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda: self._set_filter(key))
        return btn

    def _set_filter(self, key: str) -> None:
        self._state_filter = key
        for btn, k in ((self.btn_f_all, "all"), (self.btn_f_open, "open"), (self.btn_f_closed, "closed")):
            btn.setProperty("active", "true" if k == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._render_table()

    def set_servers(self, servers: list[ServerConnection]) -> None:
        self._servers = list(servers)
        cur = self.cb_server.currentData()
        self.cb_server.blockSignals(True)
        self.cb_server.clear()
        self.cb_server.addItem("Host personalizado...", None)
        for s in self._servers:
            self.cb_server.addItem(f"{s.name} ({s.host})", s.id)
        if cur:
            idx = self.cb_server.findData(cur)
            if idx >= 0:
                self.cb_server.setCurrentIndex(idx)
        self.cb_server.blockSignals(False)

    def target_server(self, conn: ServerConnection, auto_start: bool = True) -> None:
        self.stop_scan()
        idx = self.cb_server.findData(conn.id)
        if idx >= 0:
            self.cb_server.blockSignals(True)
            self.cb_server.setCurrentIndex(idx)
            self.cb_server.blockSignals(False)
        self.ed_host.setText(conn.host)
        # Ensure custom RDP port is included in scan list
        ports = parse_ports_expression(self.ed_ports.text())
        if conn.port not in ports:
            ports.append(conn.port)
            ports.sort()
            self.ed_ports.setText(", ".join(str(p) for p in ports))
        if auto_start:
            self.start_scan()

    def _on_server_pick(self, index: int) -> None:
        sid = self.cb_server.itemData(index)
        srv = next((s for s in self._servers if s.id == sid), None)
        if srv:
            self.ed_host.setText(srv.host)

    def _on_preset_changed(self, name: str) -> None:
        ports = PORT_PRESETS.get(name)
        if ports:
            self.ed_ports.setText(", ".join(str(p) for p in ports))

    def toggle_scan(self) -> None:
        if self._worker and self._worker.isRunning():
            self.stop_scan()
        else:
            self.start_scan()

    def start_scan(self) -> None:
        host = self.ed_host.text().strip()
        ports = parse_ports_expression(self.ed_ports.text())
        if not host:
            self.ed_host.setFocus()
            return
        if not ports:
            self.lbl_scan_status.setText("Ingresá al menos un puerto válido (1-65535).")
            return

        self.stop_scan()
        self._results.clear()
        self.table.setRowCount(0)
        self.progress.setMaximum(len(ports))
        self.progress.setValue(0)
        self._update_counters()
        self.lbl_scan_status.setText(f"Escaneando {len(ports)} puertos en {host}...")

        self._worker = PortScanWorker(host=host, ports=ports, timeout_sec=0.6, parent=self)
        self._worker.port_scanned.connect(self._on_port_scanned)
        self._worker.progress_changed.connect(self._on_progress)
        self._worker.scan_error.connect(self._on_error)
        self._worker.scan_finished.connect(self._on_finished)
        self._worker.start()

        self.btn_scan.setText("  Detener")
        self.btn_scan.setObjectName("DangerBtn")
        self.btn_scan.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_scan.style().unpolish(self.btn_scan)
        self.btn_scan.style().polish(self.btn_scan)

    def stop_scan(self) -> None:
        if self._worker is not None:
            retire_worker(
                self._worker,
                self._worker.port_scanned,
                self._worker.progress_changed,
                self._worker.scan_error,
                self._worker.scan_finished,
            )
            self._worker = None
        self._restore_button()

    def _restore_button(self) -> None:
        self.btn_scan.setText("  Escanear puertos")
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_scan.setIcon(svg_icon("shield", "#FFFFFF", 14))
        self.btn_scan.style().unpolish(self.btn_scan)
        self.btn_scan.style().polish(self.btn_scan)

    def _on_port_scanned(self, item: PortScanItem) -> None:
        self._results.append(item)
        self._update_counters()
        if self._matches_filter(item):
            self._append_row(item)

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setValue(done)
        self.lbl_scan_status.setText(f"Escaneando... {done}/{total} puertos")

    def _on_error(self, msg: str) -> None:
        self.lbl_scan_status.setText(msg)
        self._restore_button()

    def _on_finished(self, ip: str, items: list[PortScanItem]) -> None:
        self._results = items
        self._update_counters()
        self._render_table()
        open_count = sum(1 for r in items if r.is_open)
        closed_count = len(items) - open_count
        self.lbl_scan_status.setText(
            f"Finalizado ({ip}) · {open_count} abiertos · {closed_count} cerrados"
        )
        self._restore_button()

    def _matches_filter(self, item: PortScanItem) -> bool:
        if self._state_filter == "open":
            return item.is_open
        if self._state_filter == "closed":
            return not item.is_open
        return True

    def _update_counters(self) -> None:
        total = len(self._results)
        opened = sum(1 for r in self._results if r.is_open)
        closed = total - opened
        self.btn_f_all.setText(f"Todos ({total})")
        self.btn_f_open.setText(f"Abiertos ({opened})")
        self.btn_f_closed.setText(f"Cerrados ({closed})")

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        # Open ports first when showing all
        ordered = sorted(self._results, key=lambda r: (not r.is_open, r.port))
        for item in ordered:
            if self._matches_filter(item):
                self._append_row(item)

    def _append_row(self, item: PortScanItem) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        p_item = QTableWidgetItem(str(item.port))
        p_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        proto_item = QTableWidgetItem("TCP")
        proto_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        proto_item.setForeground(QColor(Colors.TEXT_MUTED))

        svc_item = QTableWidgetItem(item.service)

        state_item = QTableWidgetItem("● ABIERTO" if item.is_open else "● CERRADO")
        state_item.setForeground(QColor(Colors.SUCCESS if item.is_open else Colors.DANGER))

        lat_txt = f"{item.latency_ms:.1f} ms" if item.latency_ms is not None else "--"
        lat_item = QTableWidgetItem(lat_txt)
        lat_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lat_item.setForeground(QColor(Colors.CYAN if item.is_open else Colors.TEXT_MUTED))

        detail = item.banner if item.banner else ("Responde conexión TCP" if item.is_open else "Conexión rechazada o filtrada")
        det_item = QTableWidgetItem(detail)
        det_item.setForeground(QColor(Colors.TEXT_SECONDARY if item.is_open else Colors.TEXT_MUTED))

        for col, cell in enumerate((p_item, proto_item, svc_item, state_item, lat_item, det_item)):
            self.table.setItem(row, col, cell)
        self.table.setRowHeight(row, 34)

"""TCP Port Scanner & 2-3 Server Port Comparison view with highlighted monitor ports."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.core.models import PortScanItem, ServerConnection
from app.core.thread_utils import retire_worker
from app.services.port_scanner import (
    CRASHING_MONITOR_PORTS,
    PORT_PRESETS,
    MultiPortCompareWorker,
    PortScanWorker,
    parse_ports_expression,
    service_name_for_port,
)
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.flow_layout import WrapFlowLayout


def _tint_bg(is_monitor_port: bool, is_diff: bool) -> Optional[QColor]:
    if is_monitor_port:
        return QColor(34, 211, 238, 34)
    if is_diff:
        return QColor(245, 158, 11, 30)
    return None


class PortsView(QWidget):
    """Port scanner workbench with single-server scan and 2-3 server comparison (including Diferencias)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._worker: Optional[PortScanWorker] = None
        self._compare_worker: Optional[MultiPortCompareWorker] = None
        self._results: list[PortScanItem] = []
        self._state_filter = "all"  # "all", "open", "closed"

        self._cmp_targets: list[tuple[str, str]] = []
        self._cmp_ports: list[int] = []
        self._cmp_results: dict[int, dict[int, PortScanItem]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Header + mode toggle
        hdr = WrapFlowLayout(None, margin=0, h_spacing=10, v_spacing=6)
        self.lbl_title = QLabel(tr("Puertos", "Ports"))
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        hdr.addWidget(self.lbl_title)

        self.btn_compare_mode = QPushButton(tr("  Comparar servidores (2-3)", "  Compare servers (2-3)"))
        self.btn_compare_mode.setObjectName("PillBtn")
        self.btn_compare_mode.setCheckable(True)
        self.btn_compare_mode.setIcon(svg_icon("server", Colors.ACCENT, 14))
        self.btn_compare_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_compare_mode.toggled.connect(self._on_compare_mode_toggled)
        hdr.addWidget(self.btn_compare_mode)
        root.addLayout(hdr)

        self.mode_stack = QStackedWidget()
        self.mode_stack.addWidget(self._build_single_page())
        self.mode_stack.addWidget(self._build_compare_page())
        root.addWidget(self.mode_stack, 1)

        self._on_preset_changed(self.cb_preset.currentText())
        self._on_cmp_preset_changed(self.cb_cmp_preset.currentText())

    # ------------------------------------------------------------------
    # Page 0: Single-Server Scanner
    # ------------------------------------------------------------------
    def _build_single_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        strip_v = QVBoxLayout(strip)
        strip_v.setContentsMargins(12, 10, 12, 10)
        strip_v.setSpacing(8)

        row1 = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=8)
        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(160)
        self.cb_server.setMaximumWidth(240)
        self.cb_server.currentIndexChanged.connect(self._on_server_pick)
        row1.addWidget(self.cb_server)

        self.ed_host = QLineEdit()
        self.ed_host.setMinimumWidth(155)
        self.ed_host.setPlaceholderText(tr("IP o hostname del servidor...", "Server IP or hostname..."))
        row1.addWidget(self.ed_host)

        self.cb_preset = QComboBox()
        for name in PORT_PRESETS:
            self.cb_preset.addItem(name)
        self.cb_preset.addItem("Personalizado")
        self.cb_preset.currentTextChanged.connect(self._on_preset_changed)
        self.cb_preset.setMinimumWidth(145)
        row1.addWidget(self.cb_preset)

        self.btn_scan = QPushButton(tr("  Escanear puertos", "  Scan ports"))
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_scan.setIcon(svg_icon("shield", "#FFFFFF", 14))
        self.btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan.clicked.connect(self.toggle_scan)
        row1.addWidget(self.btn_scan)
        strip_v.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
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
        lay.addWidget(strip)

        summary_row = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)
        self.btn_f_all = self._make_filter_pill("Todos (0)", "all", True)
        self.btn_f_open = self._make_filter_pill("Abiertos (0)", "open", False)
        self.btn_f_closed = self._make_filter_pill("Cerrados (0)", "closed", False)
        summary_row.addWidget(self.btn_f_all)
        summary_row.addWidget(self.btn_f_open)
        summary_row.addWidget(self.btn_f_closed)

        self.lbl_mon_hint = QLabel("★ 135 / 5985 / 5986 = Monitoreo Crashing-RDP")
        self.lbl_mon_hint.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")
        summary_row.addWidget(self.lbl_mon_hint)

        self.lbl_scan_status = QLabel("Listo para escanear")
        self.lbl_scan_status.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        summary_row.addWidget(self.lbl_scan_status)
        lay.addLayout(summary_row)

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
        self.table.setColumnWidth(2, 230)
        lay.addWidget(self.table, 1)
        return page

    # ------------------------------------------------------------------
    # Page 1: Multi-Server Comparison (2-3 servers + Diferencias tab)
    # ------------------------------------------------------------------
    def _build_compare_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        sv = QVBoxLayout(strip)
        sv.setContentsMargins(12, 10, 12, 10)
        sv.setSpacing(8)

        srv_row = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=8)
        self._cmp_combos: list[QComboBox] = []
        self._cmp_edits: list[QLineEdit] = []
        for idx, title in enumerate(("Servidor A:", "Servidor B:", "Servidor C (opcional):")):
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(4)
            lbl = QLabel(title)
            lbl.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY}; font-weight: 600;")
            bl.addWidget(lbl)

            cb = QComboBox()
            cb.setMinimumWidth(130)
            cb.setMaximumWidth(175)
            cb.currentIndexChanged.connect(lambda ci, i=idx: self._on_cmp_server_pick(i, ci))
            bl.addWidget(cb)

            ed = QLineEdit()
            ed.setMinimumWidth(115)
            ed.setMaximumWidth(155)
            ed.setPlaceholderText("IP / host" if idx < 2 else "Opcional...")
            bl.addWidget(ed)

            srv_row.addWidget(box)
            self._cmp_combos.append(cb)
            self._cmp_edits.append(ed)
        sv.addLayout(srv_row)

        ctrl_row = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=8)
        ctrl_row.addWidget(QLabel("Preset:"))
        self.cb_cmp_preset = QComboBox()
        for name in PORT_PRESETS:
            self.cb_cmp_preset.addItem(name)
        self.cb_cmp_preset.addItem("Personalizado")
        self.cb_cmp_preset.currentTextChanged.connect(self._on_cmp_preset_changed)
        self.cb_cmp_preset.setMinimumWidth(140)
        ctrl_row.addWidget(self.cb_cmp_preset)

        ctrl_row.addWidget(QLabel("Puertos:"))
        self.ed_cmp_ports = QLineEdit()
        self.ed_cmp_ports.setObjectName("Mono")
        self.ed_cmp_ports.setMinimumWidth(200)
        self.ed_cmp_ports.setMaximumWidth(360)
        self.ed_cmp_ports.setPlaceholderText("Ej: 22, 80, 135, 443, 445, 3389, 5985-5986")
        ctrl_row.addWidget(self.ed_cmp_ports)

        self.btn_cmp_scan = QPushButton(tr("  Comparar ahora", "  Compare now"))
        self.btn_cmp_scan.setObjectName("PrimaryBtn")
        self.btn_cmp_scan.setIcon(svg_icon("shield", "#FFFFFF", 14))
        self.btn_cmp_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cmp_scan.clicked.connect(self.toggle_compare)
        ctrl_row.addWidget(self.btn_cmp_scan)

        self.lbl_cmp_status = QLabel("Elegí 2 o 3 servidores para comparar puertos abiertos, cerrados y diferencias.")
        self.lbl_cmp_status.setWordWrap(True)
        self.lbl_cmp_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        ctrl_row.addWidget(self.lbl_cmp_status)
        sv.addLayout(ctrl_row)

        self.cmp_progress = QProgressBar()
        self.cmp_progress.setValue(0)
        self.cmp_progress.setTextVisible(False)
        sv.addWidget(self.cmp_progress)
        lay.addWidget(strip)

        self.lbl_cmp_legend = QLabel(
            "★ Azul/Cian = Puertos de monitoreo Crashing-RDP (135 WMI, 5985/5986 WinRM) · Ámbar = Diferencia entre servidores"
        )
        self.lbl_cmp_legend.setWordWrap(True)
        self.lbl_cmp_legend.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")
        lay.addWidget(self.lbl_cmp_legend)

        self.cmp_tabs = QTabWidget()
        self.tbl_cmp_all = self._make_compare_table()
        self.tbl_cmp_open = self._make_compare_table()
        self.tbl_cmp_closed = self._make_compare_table()
        self.tbl_cmp_diff = self._make_compare_table()

        self.cmp_tabs.addTab(self.tbl_cmp_all, "Todos (0)")
        self.cmp_tabs.addTab(self.tbl_cmp_open, "Abiertos (0)")
        self.cmp_tabs.addTab(self.tbl_cmp_closed, "Cerrados (0)")
        self.cmp_tabs.addTab(self.tbl_cmp_diff, "Diferencias (0)")
        lay.addWidget(self.cmp_tabs, 1)
        return page

    def _make_compare_table(self) -> QTableWidget:
        tbl = QTableWidget(0, 5)
        tbl.setHorizontalHeaderLabels(["Puerto", "Servicio", "Servidor A", "Servidor B", "Estado / Diferencia"])
        tbl.setAlternatingRowColors(True)
        tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(32)
        hdr = tbl.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(True)
        return tbl

    # ------------------------------------------------------------------
    # Mode Switch & Theme Sync
    # ------------------------------------------------------------------
    def _on_compare_mode_toggled(self, checked: bool) -> None:
        self.mode_stack.setCurrentIndex(1 if checked else 0)
        self.btn_compare_mode.setProperty("active", "true" if checked else "false")
        self.btn_compare_mode.style().unpolish(self.btn_compare_mode)
        self.btn_compare_mode.style().polish(self.btn_compare_mode)

    def refresh_language(self) -> None:
        self.lbl_title.setText(tr("Puertos", "Ports"))
        self.btn_compare_mode.setText(tr("  Comparar servidores (2-3)", "  Compare servers (2-3)"))
        self.ed_host.setPlaceholderText(tr("IP o hostname del servidor...", "Server IP or hostname..."))
        if not (self._worker and self._worker.isRunning()):
            self.btn_scan.setText(tr("  Escanear puertos", "  Scan ports"))
        else:
            self.btn_scan.setText(tr("  Detener", "  Stop"))
        if not (self._compare_worker and self._compare_worker.isRunning()):
            self.btn_cmp_scan.setText(tr("  Comparar ahora", "  Compare now"))
        else:
            self.btn_cmp_scan.setText(tr("  Detener", "  Stop"))

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self.lbl_ports_hdr.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_scan_status.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_mon_hint.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")
        self.lbl_cmp_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_cmp_legend.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")
        if not (self._worker and self._worker.isRunning()):
            self.btn_scan.setIcon(svg_icon("shield", Colors.ON_ACCENT, 14))
        if not (self._compare_worker and self._compare_worker.isRunning()):
            self.btn_cmp_scan.setIcon(svg_icon("shield", Colors.ON_ACCENT, 14))
        if self._results:
            self._render_table()
        if self._cmp_targets:
            self.apply_comparison_results(self._cmp_targets, self._cmp_results)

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

    # ------------------------------------------------------------------
    # Server Populate
    # ------------------------------------------------------------------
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

        for idx, cb in enumerate(self._cmp_combos):
            old_val = cb.currentData()
            cb.blockSignals(True)
            cb.clear()
            cb.addItem("(Ninguno)" if idx == 2 else "Personalizado...", None)
            for s in self._servers:
                cb.addItem(f"{s.name} ({s.host})", s.id)
            if old_val and cb.findData(old_val) >= 0:
                cb.setCurrentIndex(cb.findData(old_val))
            elif idx < 2 and len(self._servers) > idx and not self._cmp_edits[idx].text().strip():
                cb.setCurrentIndex(idx + 1)
                self._cmp_edits[idx].setText(self._servers[idx].host)
            cb.blockSignals(False)

    def target_server(self, conn: ServerConnection, auto_start: bool = True) -> None:
        self.stop_scan()
        self.btn_compare_mode.setChecked(False)
        idx = self.cb_server.findData(conn.id)
        if idx >= 0:
            self.cb_server.blockSignals(True)
            self.cb_server.setCurrentIndex(idx)
            self.cb_server.blockSignals(False)
        self.ed_host.setText(conn.host)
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

    def _on_cmp_server_pick(self, slot_idx: int, combo_idx: int) -> None:
        sid = self._cmp_combos[slot_idx].itemData(combo_idx)
        if sid is None:
            if slot_idx == 2:
                self._cmp_edits[slot_idx].clear()
            return
        srv = next((s for s in self._servers if s.id == sid), None)
        if srv:
            self._cmp_edits[slot_idx].setText(srv.host)

    def _on_preset_changed(self, name: str) -> None:
        ports = PORT_PRESETS.get(name)
        if ports:
            self.ed_ports.setText(", ".join(str(p) for p in ports))

    def _on_cmp_preset_changed(self, name: str) -> None:
        ports = PORT_PRESETS.get(name)
        if ports:
            self.ed_cmp_ports.setText(", ".join(str(p) for p in ports))

    # ------------------------------------------------------------------
    # Single-Server Scan Lifecycle
    # ------------------------------------------------------------------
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
        if self._compare_worker is not None:
            retire_worker(
                self._compare_worker,
                self._compare_worker.port_result,
                self._compare_worker.progress_changed,
                self._compare_worker.host_error,
                self._compare_worker.compare_finished,
            )
            self._compare_worker = None
        self._restore_button()
        self._restore_compare_button()

    def _restore_button(self) -> None:
        self.btn_scan.setText("  Escanear puertos")
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_scan.setIcon(svg_icon("shield", "#FFFFFF", 14))
        self.btn_scan.style().unpolish(self.btn_scan)
        self.btn_scan.style().polish(self.btn_scan)

    def _restore_compare_button(self) -> None:
        self.btn_cmp_scan.setText("  Comparar ahora")
        self.btn_cmp_scan.setObjectName("PrimaryBtn")
        self.btn_cmp_scan.setIcon(svg_icon("shield", "#FFFFFF", 14))
        self.btn_cmp_scan.style().unpolish(self.btn_cmp_scan)
        self.btn_cmp_scan.style().polish(self.btn_cmp_scan)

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
        ordered = sorted(self._results, key=lambda r: (not r.is_open, r.port))
        for item in ordered:
            if self._matches_filter(item):
                self._append_row(item)

    def _append_row(self, item: PortScanItem) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        mon_desc = CRASHING_MONITOR_PORTS.get(item.port)

        p_item = QTableWidgetItem(f"★ {item.port}" if mon_desc else str(item.port))
        p_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if mon_desc:
            fnt = QFont()
            fnt.setBold(True)
            p_item.setFont(fnt)
            p_item.setForeground(QColor(Colors.CYAN))

        proto_item = QTableWidgetItem("TCP")
        proto_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        proto_item.setForeground(QColor(Colors.TEXT_MUTED))

        svc_txt = f"★ {item.service} · {mon_desc}" if mon_desc else item.service
        svc_item = QTableWidgetItem(svc_txt)
        if mon_desc:
            fnt_s = QFont()
            fnt_s.setBold(True)
            svc_item.setFont(fnt_s)
            svc_item.setForeground(QColor(Colors.CYAN))

        state_item = QTableWidgetItem("● ABIERTO" if item.is_open else "● CERRADO")
        state_item.setForeground(QColor(Colors.SUCCESS if item.is_open else Colors.DANGER))

        lat_txt = f"{item.latency_ms:.1f} ms" if item.latency_ms is not None else "--"
        lat_item = QTableWidgetItem(lat_txt)
        lat_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lat_item.setForeground(QColor(Colors.CYAN if item.is_open else Colors.TEXT_MUTED))

        detail = item.banner if item.banner else ("Responde conexión TCP" if item.is_open else "Conexión rechazada o filtrada")
        det_item = QTableWidgetItem(detail)
        det_item.setForeground(QColor(Colors.TEXT_SECONDARY if item.is_open else Colors.TEXT_MUTED))

        bg = _tint_bg(bool(mon_desc), False)
        for col, cell in enumerate((p_item, proto_item, svc_item, state_item, lat_item, det_item)):
            if bg is not None:
                cell.setBackground(bg)
            self.table.setItem(row, col, cell)
        self.table.setRowHeight(row, 34)

    # ------------------------------------------------------------------
    # Multi-Server Comparison Lifecycle (2-3 servers)
    # ------------------------------------------------------------------
    def _collect_compare_targets(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        tags = ("Servidor A", "Servidor B", "Servidor C")
        for idx, ed in enumerate(self._cmp_edits):
            host = ed.text().strip()
            if not host:
                continue
            sid = self._cmp_combos[idx].currentData()
            srv = next((s for s in self._servers if s.id == sid), None)
            lbl = srv.name if (srv and srv.host.strip().lower() == host.lower() and srv.name) else host
            out.append((f"{tags[idx]}: {lbl}", host))
        return out

    def toggle_compare(self) -> None:
        if self._compare_worker and self._compare_worker.isRunning():
            self.stop_scan()
        else:
            self.start_compare()

    def start_compare(self) -> None:
        targets = self._collect_compare_targets()
        if len(targets) < 2:
            self.lbl_cmp_status.setText("Ingresá al menos 2 servidores (Servidor A y Servidor B) para comparar.")
            return
        ports = parse_ports_expression(self.ed_cmp_ports.text())
        if not ports:
            self.lbl_cmp_status.setText("Ingresá al menos un puerto válido para comparar.")
            return

        self.stop_scan()
        self._cmp_targets = targets
        self._cmp_ports = ports
        self._cmp_results = {i: {} for i in range(len(targets))}
        self.apply_comparison_results(self._cmp_targets, self._cmp_results)

        total_checks = len(targets) * len(ports)
        self.cmp_progress.setMaximum(total_checks)
        self.cmp_progress.setValue(0)
        self.lbl_cmp_status.setText(f"Comparando {len(ports)} puertos en {len(targets)} servidores...")

        self._compare_worker = MultiPortCompareWorker(targets=targets, ports=ports, timeout_sec=0.6, parent=self)
        self._compare_worker.port_result.connect(self._on_cmp_port_result)
        self._compare_worker.progress_changed.connect(self._on_cmp_progress)
        self._compare_worker.host_error.connect(self._on_cmp_host_error)
        self._compare_worker.compare_finished.connect(self._on_cmp_finished)
        self._compare_worker.start()

        self.btn_cmp_scan.setText("  Detener")
        self.btn_cmp_scan.setObjectName("DangerBtn")
        self.btn_cmp_scan.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_cmp_scan.style().unpolish(self.btn_cmp_scan)
        self.btn_cmp_scan.style().polish(self.btn_cmp_scan)

    def _on_cmp_port_result(self, srv_idx: int, item: PortScanItem) -> None:
        self._cmp_results.setdefault(srv_idx, {})[item.port] = item

    def _on_cmp_progress(self, done: int, total: int) -> None:
        self.cmp_progress.setValue(done)
        self.lbl_cmp_status.setText(f"Comparando... {done}/{total} chequeos")

    def _on_cmp_host_error(self, srv_idx: int, msg: str) -> None:
        self.lbl_cmp_status.setText(msg)

    def _on_cmp_finished(self) -> None:
        self.apply_comparison_results(self._cmp_targets, self._cmp_results)
        diff_n = self.tbl_cmp_diff.rowCount()
        self.lbl_cmp_status.setText(
            f"Comparación completa ({len(self._cmp_targets)} servidores · {len(self._cmp_ports)} puertos · {diff_n} diferencia(s))"
        )
        self._restore_compare_button()

    def apply_comparison_results(
        self,
        targets: list[tuple[str, str]],
        results_by_idx: dict[int, dict[int, PortScanItem]],
    ) -> None:
        """Populates Todos, Abiertos, Cerrados, and Diferencias comparison tables."""
        self._cmp_targets = list(targets)
        self._cmp_results = {k: dict(v) for k, v in results_by_idx.items()}

        all_ports_set: set[int] = set(self._cmp_ports)
        for m in self._cmp_results.values():
            all_ports_set.update(m.keys())
        ports_sorted = sorted(all_ports_set)
        srv_count = max(2, len(targets))

        headers = ["Puerto", "Servicio", *[t[0] for t in targets], "Estado / Diferencia"]
        tables = (self.tbl_cmp_all, self.tbl_cmp_open, self.tbl_cmp_closed, self.tbl_cmp_diff)
        for tbl in tables:
            tbl.setRowCount(0)
            tbl.setColumnCount(len(headers))
            tbl.setHorizontalHeaderLabels(headers)
            hdr = tbl.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            tbl.setColumnWidth(1, 210)
            for ci in range(2, 2 + srv_count):
                hdr.setSectionResizeMode(ci, QHeaderView.ResizeMode.Interactive)
                tbl.setColumnWidth(ci, 130)
            hdr.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)

        for port in ports_sorted:
            states: list[Optional[PortScanItem]] = [
                self._cmp_results.get(idx, {}).get(port) for idx in range(len(targets))
            ]
            bools = [it.is_open for it in states if it is not None]
            has_open = any(bools)
            has_closed = any(not b for b in bools)
            is_diff = len(set(bools)) > 1
            mon_desc = CRASHING_MONITOR_PORTS.get(port)

            svc_name = next((it.service for it in states if it is not None and it.service), None) or service_name_for_port(port)
            if is_diff:
                open_names = [targets[i][0].split(":")[0] for i, it in enumerate(states) if it and it.is_open]
                closed_names = [targets[i][0].split(":")[0] for i, it in enumerate(states) if it and not it.is_open]
                diff_txt = f"DIFERENCIA · Abierto en {', '.join(open_names)} / Cerrado en {', '.join(closed_names)}"
            elif bools and all(bools):
                diff_txt = "Igual (Abierto en todos)"
            elif bools and not any(bools):
                diff_txt = "Igual (Cerrado en todos)"
            else:
                diff_txt = "Sin datos"

            self._append_compare_row(self.tbl_cmp_all, port, svc_name, states, diff_txt, is_diff, mon_desc)
            if has_open:
                self._append_compare_row(self.tbl_cmp_open, port, svc_name, states, diff_txt, is_diff, mon_desc)
            if has_closed:
                self._append_compare_row(self.tbl_cmp_closed, port, svc_name, states, diff_txt, is_diff, mon_desc)
            if is_diff:
                self._append_compare_row(self.tbl_cmp_diff, port, svc_name, states, diff_txt, True, mon_desc)

        self.cmp_tabs.setTabText(0, f"Todos ({self.tbl_cmp_all.rowCount()})")
        self.cmp_tabs.setTabText(1, f"Abiertos ({self.tbl_cmp_open.rowCount()})")
        self.cmp_tabs.setTabText(2, f"Cerrados ({self.tbl_cmp_closed.rowCount()})")
        self.cmp_tabs.setTabText(3, f"Diferencias ({self.tbl_cmp_diff.rowCount()})")

    def _append_compare_row(
        self,
        tbl: QTableWidget,
        port: int,
        svc_name: str,
        states: list[Optional[PortScanItem]],
        diff_txt: str,
        is_diff: bool,
        mon_desc: Optional[str],
    ) -> None:
        row = tbl.rowCount()
        tbl.insertRow(row)
        bg = _tint_bg(bool(mon_desc), is_diff)

        p_item = QTableWidgetItem(f"★ {port}" if mon_desc else str(port))
        p_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if mon_desc:
            f = QFont()
            f.setBold(True)
            p_item.setFont(f)
            p_item.setForeground(QColor(Colors.CYAN))

        svc_txt = f"★ {svc_name} · {mon_desc}" if mon_desc else svc_name
        svc_item = QTableWidgetItem(svc_txt)
        if mon_desc:
            fs = QFont()
            fs.setBold(True)
            svc_item.setFont(fs)
            svc_item.setForeground(QColor(Colors.CYAN))

        cells: list[QTableWidgetItem] = [p_item, svc_item]
        for it in states:
            if it is None:
                c = QTableWidgetItem("--")
                c.setForeground(QColor(Colors.TEXT_MUTED))
            elif it.is_open:
                lat = f" ({it.latency_ms:.0f} ms)" if it.latency_ms is not None else ""
                c = QTableWidgetItem(f"● ABIERTO{lat}")
                c.setForeground(QColor(Colors.SUCCESS))
            else:
                c = QTableWidgetItem("● CERRADO")
                c.setForeground(QColor(Colors.DANGER))
            cells.append(c)

        diff_item = QTableWidgetItem(diff_txt)
        if is_diff:
            fd = QFont()
            fd.setBold(True)
            diff_item.setFont(fd)
            diff_item.setForeground(QColor(Colors.WARNING))
        else:
            diff_item.setForeground(QColor(Colors.TEXT_SECONDARY))
        cells.append(diff_item)

        for col, cell in enumerate(cells):
            if bg is not None:
                cell.setBackground(bg)
            tbl.setItem(row, col, cell)
        tbl.setRowHeight(row, 32)

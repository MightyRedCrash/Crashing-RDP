"""Real-time server resource monitor (CPU, RAM, Storage/Disks) via WMI / WinRM / Local."""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.core.models import DiskMetric, ServerConnection, SystemMetrics, format_net_rate
from app.core.thread_utils import retire_worker
from app.services.monitor_service import MonitorWorker, ProcessInfo, ProcessListWorker
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.charts import DonutGaugeWidget, SparklineWidget
from app.ui.widgets.flow_layout import WrapFlowLayout
from app.ui.widgets.timer_control import RefreshTimerControl


class _NumericTableItem(QTableWidgetItem):
    """QTableWidgetItem that sorts numerically using a float key."""

    def __init__(self, text: str, sort_value: float) -> None:
        super().__init__(text)
        self._sort_value = float(sort_value)

    def __lt__(self, other) -> bool:
        if isinstance(other, _NumericTableItem):
            return self._sort_value < other._sort_value
        return super().__lt__(other)


class MonitorView(QWidget):
    """Agentless Windows resource monitor showing CPU, RAM, Disk, and Network usage."""

    refresh_interval_changed = Signal(int)

    def __init__(self, initial_refresh_sec: int = 2, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._active_conn: Optional[ServerConnection] = None
        self._worker: Optional[MonitorWorker] = None
        self._proc_worker: Optional[ProcessListWorker] = None
        self._processes: list[ProcessInfo] = []
        self._last_proc_fetch: float = 0.0
        self._proc_source: str = "--"

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        self.lbl_title = QLabel("Monitor")
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        root.addWidget(self.lbl_title)

        # Control strip
        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        sl = WrapFlowLayout(strip, margin=12, h_spacing=10, v_spacing=8)

        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(160)
        self.cb_server.currentIndexChanged.connect(self._on_server_pick)
        sl.addWidget(self.cb_server)

        self.timer_ctrl = RefreshTimerControl(initial_sec=initial_refresh_sec, checked=True)
        self.timer_ctrl.interval_changed.connect(self._on_interval_changed)
        sl.addWidget(self.timer_ctrl)

        self.btn_monitor = QPushButton(tr("  Monitorear", "  Start Monitor"))
        self.btn_monitor.setObjectName("PrimaryBtn")
        self.btn_monitor.setIcon(svg_icon("cpu", Colors.ON_ACCENT, 14))
        self.btn_monitor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_monitor.clicked.connect(self.toggle_monitoring)
        sl.addWidget(self.btn_monitor)

        self.btn_local = QPushButton(tr("Equipo local", "Local PC"))
        self.btn_local.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_local.setToolTip(
            tr("Monitorear esta PC local para prueba rápida", "Monitor this local PC for a quick test")
        )
        self.btn_local.clicked.connect(self.monitor_localhost)
        sl.addWidget(self.btn_local)

        root.addWidget(strip)

        # Error banner
        self.err_box = QFrame()
        self.err_box.setVisible(False)
        self.err_box.setStyleSheet(
            "QFrame { background-color: rgba(239, 68, 68, 0.12); "
            "border: 1px solid rgba(239, 68, 68, 0.35); border-radius: 12px; }"
        )
        el = QVBoxLayout(self.err_box)
        el.setContentsMargins(14, 10, 14, 10)
        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        el.addWidget(self.lbl_error)
        root.addWidget(self.err_box)

        # Host identity bar
        self.meta_bar = QFrame()
        self.meta_bar.setObjectName("MetricCard")
        ml = QHBoxLayout(self.meta_bar)
        ml.setContentsMargins(16, 10, 16, 10)
        ml.setSpacing(18)

        self.lbl_hostname = QLabel("Host: --")
        self.lbl_hostname.setStyleSheet("font-weight: 600; font-size: 13px;")
        self.lbl_os = QLabel("SO: --")
        self.lbl_uptime = QLabel("Uptime: --")
        self.lbl_uptime.setObjectName("Mono")
        self.lbl_source = QLabel("Origen: --")
        ml.addWidget(self.lbl_hostname)
        ml.addWidget(self.lbl_os, 1)
        ml.addWidget(self.lbl_uptime)
        ml.addWidget(self.lbl_source)
        root.addWidget(self.meta_bar)

        # Scrollable metrics canvas
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        canvas = QWidget()
        canvas.setStyleSheet("background: transparent;")
        cl = QVBoxLayout(canvas)
        cl.setContentsMargins(0, 0, 4, 8)
        cl.setSpacing(14)

        # Row 1: 3 Donut Gauges (CPU, RAM, Storage)
        gauges_row = QHBoxLayout()
        gauges_row.setSpacing(14)

        # CPU Card
        cpu_card = QFrame()
        cpu_card.setObjectName("MetricCard")
        cpul = QVBoxLayout(cpu_card)
        cpul.setContentsMargins(16, 14, 16, 14)
        cpul.setSpacing(6)
        self.cpu_hdr = QLabel(tr("PROCESADOR (CPU)", "PROCESSOR (CPU)"))
        self.cpu_hdr.setObjectName("SectionLabel")
        self.gauge_cpu = DonutGaugeWidget("CPU", Colors.ACCENT)
        self.lbl_cpu_detail = QLabel(tr("Sin datos", "No data"))
        self.lbl_cpu_detail.setWordWrap(True)
        self.lbl_cpu_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_cpu_detail.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        cpul.addWidget(self.cpu_hdr)
        cpul.addWidget(self.gauge_cpu)
        cpul.addWidget(self.lbl_cpu_detail)
        gauges_row.addWidget(cpu_card, 1)

        # RAM Card
        ram_card = QFrame()
        ram_card.setObjectName("MetricCard")
        raml = QVBoxLayout(ram_card)
        raml.setContentsMargins(16, 14, 16, 14)
        raml.setSpacing(6)
        self.ram_hdr = QLabel(tr("MEMORIA RAM", "MEMORY (RAM)"))
        self.ram_hdr.setObjectName("SectionLabel")
        self.gauge_ram = DonutGaugeWidget("RAM", Colors.CYAN)
        self.lbl_ram_detail = QLabel(tr("Sin datos", "No data"))
        self.lbl_ram_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ram_detail.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        raml.addWidget(self.ram_hdr)
        raml.addWidget(self.gauge_ram)
        raml.addWidget(self.lbl_ram_detail)
        gauges_row.addWidget(ram_card, 1)

        # Storage summary Card
        disk_card = QFrame()
        disk_card.setObjectName("MetricCard")
        dskl = QVBoxLayout(disk_card)
        dskl.setContentsMargins(16, 14, 16, 14)
        dskl.setSpacing(6)
        dsk_hdr = QLabel("ALMACENAMIENTO")
        dsk_hdr.setObjectName("SectionLabel")
        self.gauge_disk = DonutGaugeWidget("DISCOS", Colors.SUCCESS)
        self.lbl_disk_detail = QLabel("Sin datos")
        self.lbl_disk_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_disk_detail.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        dskl.addWidget(dsk_hdr)
        dskl.addWidget(self.gauge_disk)
        dskl.addWidget(self.lbl_disk_detail)
        gauges_row.addWidget(disk_card, 1)

        cl.addLayout(gauges_row)

        # Row 2: Live CPU & RAM history sparklines
        trends_row = QHBoxLayout()
        trends_row.setSpacing(14)

        cpu_trend = QFrame()
        cpu_trend.setObjectName("MetricCard")
        ctl = QVBoxLayout(cpu_trend)
        ctl.setContentsMargins(16, 12, 16, 12)
        ctl.addWidget(self._section_lbl("USO DE CPU EN TIEMPO REAL (%)"))
        self.spark_cpu = SparklineWidget(max_points=45, line_color=Colors.ACCENT, unit="%", fixed_max=100.0)
        ctl.addWidget(self.spark_cpu)
        trends_row.addWidget(cpu_trend, 1)

        ram_trend = QFrame()
        ram_trend.setObjectName("MetricCard")
        rtl = QVBoxLayout(ram_trend)
        rtl.setContentsMargins(16, 12, 16, 12)
        rtl.addWidget(self._section_lbl("USO DE MEMORIA RAM EN TIEMPO REAL (%)"))
        self.spark_ram = SparklineWidget(max_points=45, line_color=Colors.CYAN, unit="%", fixed_max=100.0)
        rtl.addWidget(self.spark_ram)
        trends_row.addWidget(ram_trend, 1)

        cl.addLayout(trends_row)

        # Row 2b: Live Incoming & Outgoing Network sparklines
        net_row = QHBoxLayout()
        net_row.setSpacing(14)

        rx_card = QFrame()
        rx_card.setObjectName("MetricCard")
        rxl = QVBoxLayout(rx_card)
        rxl.setContentsMargins(16, 12, 16, 12)
        rxl.setSpacing(4)
        rx_hdr = QHBoxLayout()
        rx_hdr.addWidget(self._section_lbl("RED ENTRANTE (↓ RX)"))
        rx_hdr.addStretch(1)
        self.lbl_rx_val = QLabel("0.0 KB/s")
        self.lbl_rx_val.setObjectName("Mono")
        self.lbl_rx_val.setStyleSheet(f"font-size: 12px; color: {Colors.CYAN}; font-weight: 600;")
        rx_hdr.addWidget(self.lbl_rx_val)
        rxl.addLayout(rx_hdr)
        self.spark_rx = SparklineWidget(max_points=45, line_color=Colors.CYAN, unit="KB/s", fixed_max=None)
        rxl.addWidget(self.spark_rx)
        net_row.addWidget(rx_card, 1)

        tx_card = QFrame()
        tx_card.setObjectName("MetricCard")
        txl = QVBoxLayout(tx_card)
        txl.setContentsMargins(16, 12, 16, 12)
        txl.setSpacing(4)
        tx_hdr = QHBoxLayout()
        tx_hdr.addWidget(self._section_lbl("RED SALIENTE (↑ TX)"))
        tx_hdr.addStretch(1)
        self.lbl_tx_val = QLabel("0.0 KB/s")
        self.lbl_tx_val.setObjectName("Mono")
        self.lbl_tx_val.setStyleSheet(f"font-size: 12px; color: {Colors.TX_COLOR}; font-weight: 600;")
        tx_hdr.addWidget(self.lbl_tx_val)
        txl.addLayout(tx_hdr)
        self.spark_tx = SparklineWidget(max_points=45, line_color=Colors.TX_COLOR, unit="KB/s", fixed_max=None)
        txl.addWidget(self.spark_tx)
        net_row.addWidget(tx_card, 1)

        cl.addLayout(net_row)

        # Row 3: Per-volume storage breakdown
        self.disks_card = QFrame()
        self.disks_card.setObjectName("MetricCard")
        dl = QVBoxLayout(self.disks_card)
        dl.setContentsMargins(16, 14, 16, 14)
        dl.setSpacing(10)
        dl.addWidget(self._section_lbl("UNIDADES DE ALMACENAMIENTO / MEMORIA EN DISCO"))
        self.disks_list_layout = QVBoxLayout()
        self.disks_list_layout.setSpacing(10)
        self._disk_rows: dict[str, tuple[QLabel, QLabel, QProgressBar, str]] = {}
        self._disk_sig: tuple[str, ...] = ()
        placeholder = QLabel("Iniciá el monitoreo para visualizar las unidades lógicas (C:, D:, etc.).")
        placeholder.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_MUTED};")
        self.disks_list_layout.addWidget(placeholder)
        dl.addLayout(self.disks_list_layout)
        cl.addWidget(self.disks_card)

        # Row 4: Live running processes & resource consumption (Excel, Great Plains / Dynamics, SQL, etc.)
        self.proc_card = QFrame()
        self.proc_card.setObjectName("MetricCard")
        pl = QVBoxLayout(self.proc_card)
        pl.setContentsMargins(16, 14, 16, 14)
        pl.setSpacing(10)

        proc_hdr_row = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)
        self.proc_hdr = QLabel(tr("PROCESOS EN EJECUCIÓN", "RUNNING PROCESSES"))
        self.proc_hdr.setObjectName("SectionLabel")
        proc_hdr_row.addWidget(self.proc_hdr)

        self.lbl_proc_meta = QLabel(tr("0 procesos · --", "0 processes · --"))
        self.lbl_proc_meta.setObjectName("Mono")
        proc_hdr_row.addWidget(self.lbl_proc_meta)

        self.ed_proc_filter = QLineEdit()
        self.ed_proc_filter.setMinimumWidth(190)
        self.ed_proc_filter.setMaximumWidth(300)
        self.ed_proc_filter.setClearButtonEnabled(True)
        self.ed_proc_filter.setPlaceholderText(
            tr("Filtrar proceso (ej: excel, dynamics, sql)...", "Filter process (e.g. excel, dynamics, sql)...")
        )
        self.ed_proc_filter.textChanged.connect(self._apply_process_filter)
        proc_hdr_row.addWidget(self.ed_proc_filter)

        self.btn_proc_refresh = QPushButton(tr("  Actualizar", "  Refresh"))
        self.btn_proc_refresh.setIcon(svg_icon("refresh", Colors.CYAN, 13))
        self.btn_proc_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_proc_refresh.clicked.connect(lambda: self._refresh_processes(force=True))
        proc_hdr_row.addWidget(self.btn_proc_refresh)
        pl.addLayout(proc_hdr_row)

        self.proc_table = QTableWidget(0, 5)
        self.proc_table.setHorizontalHeaderLabels([
            tr("Proceso", "Process"),
            "PID",
            "CPU %",
            "RAM (MB)",
            tr("Usuario", "User"),
        ])
        self.proc_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.proc_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.proc_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.proc_table.setAlternatingRowColors(True)
        self.proc_table.setSortingEnabled(True)
        self.proc_table.verticalHeader().setVisible(False)
        self.proc_table.setMinimumHeight(250)
        hdr = self.proc_table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(True)
        self.proc_table.setColumnWidth(0, 230)
        self.proc_table.setColumnWidth(1, 78)
        self.proc_table.setColumnWidth(2, 82)
        self.proc_table.setColumnWidth(3, 102)
        self.proc_table.setColumnWidth(4, 150)
        pl.addWidget(self.proc_table)
        cl.addWidget(self.proc_card)

        cl.addStretch(1)
        scroll.setWidget(canvas)
        root.addWidget(scroll, 1)

        self.refresh_theme()

    @staticmethod
    def _section_lbl(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("SectionLabel")
        return lbl

    def set_servers(self, servers: list[ServerConnection]) -> None:
        self._servers = list(servers)
        cur_id = self.cb_server.currentData()
        self.cb_server.blockSignals(True)
        self.cb_server.clear()
        for s in self._servers:
            self.cb_server.addItem(f"{s.name} ({s.host})", s.id)
        if cur_id:
            idx = self.cb_server.findData(cur_id)
            if idx >= 0:
                self.cb_server.setCurrentIndex(idx)
        self.cb_server.blockSignals(False)

    def target_server(self, conn: ServerConnection, auto_start: bool = True) -> None:
        self.stop_monitoring()
        self._active_conn = conn
        idx = self.cb_server.findData(conn.id)
        if idx >= 0:
            self.cb_server.blockSignals(True)
            self.cb_server.setCurrentIndex(idx)
            self.cb_server.blockSignals(False)
        self.spark_cpu.clear()
        self.spark_ram.clear()
        self.spark_rx.clear()
        self.spark_tx.clear()
        if auto_start:
            self.start_monitoring(conn)

    def _on_server_pick(self, index: int) -> None:
        sid = self.cb_server.itemData(index)
        srv = next((s for s in self._servers if s.id == sid), None)
        if srv:
            self._active_conn = srv

    def monitor_localhost(self) -> None:
        local = ServerConnection(id="local-preview", name="Equipo Local", host="localhost")
        self.spark_cpu.clear()
        self.spark_ram.clear()
        self.spark_rx.clear()
        self.spark_tx.clear()
        self.start_monitoring(local)

    def toggle_monitoring(self) -> None:
        if self._worker and self._worker.isRunning():
            self.stop_monitoring()
            return
        sid = self.cb_server.currentData()
        conn = next((s for s in self._servers if s.id == sid), None) or self._active_conn
        if conn is None:
            self.monitor_localhost()
            return
        self.spark_cpu.clear()
        self.spark_ram.clear()
        self.spark_rx.clear()
        self.spark_tx.clear()
        self.start_monitoring(conn)

    def start_monitoring(self, conn: ServerConnection) -> None:
        self.stop_monitoring()
        self._active_conn = conn
        self.err_box.setVisible(False)
        self.lbl_source.setText(f"Consultando {conn.host}...")
        self._last_proc_fetch = 0.0

        self._worker = MonitorWorker(
            conn=conn,
            interval_ms=self.timer_ctrl.interval_ms,
            single_shot=not self.timer_ctrl.is_auto_enabled(),
            parent=self,
        )
        self._worker.metrics_ready.connect(self._on_metrics)
        self._worker.finished.connect(self._restore_btn)
        self._worker.start()

        self._refresh_processes(force=True)

        self.btn_monitor.setText(tr("  Detener", "  Stop"))
        self.btn_monitor.setObjectName("DangerBtn")
        self.btn_monitor.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_monitor.style().unpolish(self.btn_monitor)
        self.btn_monitor.style().polish(self.btn_monitor)

    def stop_monitoring(self) -> None:
        if self._worker is not None:
            retire_worker(self._worker, self._worker.metrics_ready)
            self._worker = None
        if self._proc_worker is not None:
            retire_worker(
                self._proc_worker,
                self._proc_worker.processes_ready,
                self._proc_worker.processes_error,
            )
            self._proc_worker = None
        self._restore_btn()

    def _refresh_processes(self, force: bool = False) -> None:
        conn = self._active_conn
        if conn is None:
            return
        if self._proc_worker is not None and self._proc_worker.isRunning():
            return
        now = time.monotonic()
        if not force and (now - self._last_proc_fetch) < 6.0:
            return
        self._last_proc_fetch = now
        self.lbl_proc_meta.setText(tr("Consultando procesos...", "Querying processes..."))
        wk = ProcessListWorker(conn=conn, limit=100, parent=self)
        self._proc_worker = wk
        wk.processes_ready.connect(self._on_processes_ready)
        wk.processes_error.connect(self._on_processes_error)
        wk.start()

    def _on_processes_ready(self, items: list, source: str) -> None:
        self._processes = list(items)
        self._proc_source = source or "--"
        self._apply_process_filter()

    def _on_processes_error(self, err: str) -> None:
        short = (err or "Error").splitlines()[0][:80]
        self.lbl_proc_meta.setText(tr(f"Error: {short}", f"Error: {short}"))

    def _apply_process_filter(self) -> None:
        query = self.ed_proc_filter.text().strip().lower()
        rows = (
            [p for p in self._processes if query in p.name.lower() or query in str(p.pid) or query in p.user.lower()]
            if query
            else self._processes
        )
        was_sorting = self.proc_table.isSortingEnabled()
        self.proc_table.setSortingEnabled(False)
        self.proc_table.setUpdatesEnabled(False)
        danger_col = QColor(Colors.DANGER)
        warn_col = QColor(Colors.WARNING)
        try:
            self.proc_table.setRowCount(len(rows))
            for r, proc in enumerate(rows):
                name_item = QTableWidgetItem(proc.name)
                pid_item = _NumericTableItem(str(proc.pid), float(proc.pid))
                pid_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                cpu_item = _NumericTableItem(f"{proc.cpu_pct:.1f}%", proc.cpu_pct)
                cpu_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                ram_item = _NumericTableItem(f"{proc.ram_mb:,.1f}", proc.ram_mb)
                ram_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                user_item = QTableWidgetItem(proc.user or "--")

                if proc.cpu_pct >= 80.0:
                    cpu_item.setForeground(danger_col)
                elif proc.cpu_pct >= 50.0:
                    cpu_item.setForeground(warn_col)
                if proc.ram_mb >= 1024.0:
                    ram_item.setForeground(warn_col)

                self.proc_table.setItem(r, 0, name_item)
                self.proc_table.setItem(r, 1, pid_item)
                self.proc_table.setItem(r, 2, cpu_item)
                self.proc_table.setItem(r, 3, ram_item)
                self.proc_table.setItem(r, 4, user_item)
        finally:
            self.proc_table.setUpdatesEnabled(True)
            self.proc_table.setSortingEnabled(was_sorting)

        if query:
            self.lbl_proc_meta.setText(
                tr(
                    f"{len(rows)}/{len(self._processes)} procesos · {self._proc_source}",
                    f"{len(rows)}/{len(self._processes)} processes · {self._proc_source}",
                )
            )
        else:
            self.lbl_proc_meta.setText(
                tr(
                    f"{len(rows)} procesos · {self._proc_source}",
                    f"{len(rows)} processes · {self._proc_source}",
                )
            )

    def hideEvent(self, event) -> None:
        # Stop background WMI/PowerShell polling when switching away from Monitor to prevent UI churn
        self.stop_monitoring()
        super().hideEvent(event)

    def set_refresh_seconds(self, sec: int) -> None:
        self.timer_ctrl.set_seconds(sec, emit=False)
        if self._worker and self._worker.isRunning():
            self._worker.interval_ms = sec * 1000

    def _on_interval_changed(self, sec: int) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.interval_ms = sec * 1000
        self.refresh_interval_changed.emit(sec)

    def refresh_language(self) -> None:
        from app.core.i18n import tr

        running = self._worker is not None and self._worker.isRunning()
        if not running:
            self.btn_monitor.setText(tr("  Monitorear", "  Start Monitor"))
        else:
            self.btn_monitor.setText(tr("  Detener", "  Stop"))
        self.btn_local.setText(tr("Equipo local", "Local PC"))
        self.btn_local.setToolTip(
            tr("Monitorear esta PC local para prueba rápida", "Monitor this local PC for a quick test")
        )
        if hasattr(self, "cpu_hdr"):
            self.cpu_hdr.setText(tr("PROCESADOR (CPU)", "PROCESSOR (CPU)"))
        if hasattr(self, "ram_hdr"):
            self.ram_hdr.setText(tr("MEMORIA RAM", "MEMORY (RAM)"))
        if hasattr(self, "proc_hdr"):
            self.proc_hdr.setText(tr("PROCESOS EN EJECUCIÓN", "RUNNING PROCESSES"))
        if hasattr(self, "ed_proc_filter"):
            self.ed_proc_filter.setPlaceholderText(
                tr("Filtrar proceso (ej: excel, dynamics, sql)...", "Filter process (e.g. excel, dynamics, sql)...")
            )
        if hasattr(self, "btn_proc_refresh"):
            self.btn_proc_refresh.setText(tr("  Actualizar", "  Refresh"))
        if hasattr(self, "proc_table"):
            self.proc_table.setHorizontalHeaderLabels([
                tr("Proceso", "Process"),
                "PID",
                "CPU %",
                "RAM (MB)",
                tr("Usuario", "User"),
            ])
        if hasattr(self, "lbl_proc_meta") and self._processes:
            self._apply_process_filter()

    def refresh_theme(self) -> None:
        self._disk_sig = ()
        self._disk_rows.clear()
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        err_fg = Colors.DANGER if Colors.IS_LIGHT else "#FCA5A5"
        self.lbl_error.setStyleSheet(f"color: {err_fg}; font-size: 12.5px;")
        self.lbl_os.setStyleSheet(f"color: {Colors.TEXT_SECONDARY}; font-size: 12.5px;")
        self.lbl_uptime.setStyleSheet(f"color: {Colors.CYAN}; font-size: 12px;")
        self.lbl_source.setStyleSheet(
            f"font-size: 11px; color: {Colors.PILL_TEXT}; background-color: {Colors.ACCENT_SOFT}; "
            f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: 6px; padding: 3px 8px; font-weight: 600;"
        )
        self.lbl_cpu_detail.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_ram_detail.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_disk_detail.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.timer_ctrl.refresh_theme()
        self.gauge_cpu.set_accent_color(Colors.ACCENT)
        self.gauge_ram.set_accent_color(Colors.CYAN)
        self.gauge_disk.set_accent_color(Colors.SUCCESS)
        self.spark_cpu.set_color(Colors.ACCENT)
        self.spark_ram.set_color(Colors.CYAN)
        self.spark_rx.set_color(Colors.CYAN)
        self.spark_tx.set_color(Colors.TX_COLOR)
        self.lbl_rx_val.setStyleSheet(f"font-size: 12px; color: {Colors.CYAN}; font-weight: 600;")
        self.lbl_tx_val.setStyleSheet(f"font-size: 12px; color: {Colors.TX_COLOR}; font-weight: 600;")
        if not (self._worker and self._worker.isRunning()):
            self.btn_monitor.setIcon(svg_icon("cpu", Colors.ON_ACCENT, 14))
        if hasattr(self, "btn_proc_refresh"):
            self.btn_proc_refresh.setIcon(svg_icon("refresh", Colors.CYAN, 13))
        if hasattr(self, "lbl_proc_meta"):
            self.lbl_proc_meta.setStyleSheet(
                f"font-size: 11px; color: {Colors.TEXT_SECONDARY}; background-color: {Colors.BG_ELEVATED}; "
                f"border: 1px solid {Colors.BORDER}; border-radius: 6px; padding: 2px 8px;"
            )
        if hasattr(self, "proc_table"):
            self.proc_table.setStyleSheet(
                f"QTableWidget {{ background-color: {Colors.BG_CONSOLE}; alternate-background-color: {Colors.BG_ELEVATED}; "
                f"color: {Colors.TEXT_PRIMARY}; border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: 8px; "
                f"gridline-color: {Colors.BORDER_SUBTLE}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 12px; }}"
                f"QHeaderView::section {{ background-color: {Colors.BG_ELEVATED}; color: {Colors.TEXT_SECONDARY}; "
                f"border: none; border-bottom: 1px solid {Colors.BORDER}; padding: 6px 8px; font-weight: 600; }}"
            )

    def _restore_btn(self) -> None:
        self.btn_monitor.setText("  Monitorear")
        self.btn_monitor.setObjectName("PrimaryBtn")
        self.btn_monitor.setIcon(svg_icon("cpu", Colors.ON_ACCENT, 14))
        self.btn_monitor.style().unpolish(self.btn_monitor)
        self.btn_monitor.style().polish(self.btn_monitor)

    def _on_metrics(self, m: SystemMetrics) -> None:
        if m.error:
            self.err_box.setVisible(True)
            self.lbl_error.setText(m.error)
            self.lbl_source.setText("Sin conexión")
            return

        self.err_box.setVisible(False)
        self.lbl_hostname.setText(f"Host: {m.hostname} ({m.host})")
        self.lbl_os.setText(f"{m.os_name}")
        srv_clock = f"Hora servidor: {m.server_time}  ·  " if m.server_time else ""
        self.lbl_uptime.setText(f"{srv_clock}Uptime: {m.uptime_str}  ·  {m.timestamp}")
        self.lbl_source.setText(m.source)

        # CPU
        cores_info = f"{m.cpu_cores}C / {m.cpu_logical}T" if m.cpu_logical else ""
        self.gauge_cpu.set_value(m.cpu_percent, cores_info)
        self.lbl_cpu_detail.setText(m.cpu_name)
        self.spark_cpu.add_point(m.cpu_percent)

        # RAM
        self.gauge_ram.set_value(m.ram_percent, f"{m.ram_used_gb:.1f} / {m.ram_total_gb:.1f} GB")
        self.lbl_ram_detail.setText(f"Libre: {m.ram_free_gb:.2f} GB  ·  Usada: {m.ram_used_gb:.2f} GB")
        self.spark_ram.add_point(m.ram_percent)

        # Network RX / TX
        self.lbl_rx_val.setText(f"↓ {format_net_rate(m.net_rx_kbps)}")
        self.lbl_tx_val.setText(f"↑ {format_net_rate(m.net_tx_kbps)}")
        self.spark_rx.add_point(m.net_rx_kbps)
        self.spark_tx.add_point(m.net_tx_kbps)

        # Disks aggregate
        tot_gb = sum(d.total_gb for d in m.disks)
        used_gb = sum(d.used_gb for d in m.disks)
        free_gb = sum(d.free_gb for d in m.disks)
        agg_pct = (used_gb / tot_gb) * 100.0 if tot_gb > 0 else 0.0
        self.gauge_disk.set_value(agg_pct, f"{used_gb:.0f} / {tot_gb:.0f} GB")
        self.lbl_disk_detail.setText(f"{len(m.disks)} unidad(es) · {free_gb:.1f} GB libres")

        self._render_disks(m.disks)
        self._refresh_processes(force=False)

    def _render_disks(self, disks: list[DiskMetric]) -> None:
        if not disks:
            if self._disk_sig != ("__empty__",):
                self._disk_sig = ("__empty__",)
                self._disk_rows.clear()
                while self.disks_list_layout.count() > 0:
                    item = self.disks_list_layout.takeAt(0)
                    w = item.widget()
                    if w:
                        w.deleteLater()
                lbl = QLabel("No se detectaron discos fijos.")
                lbl.setStyleSheet(f"color: {Colors.TEXT_MUTED}; font-size: 12px;")
                self.disks_list_layout.addWidget(lbl)
            return

        sig = tuple(d.device for d in disks)
        if sig == self._disk_sig and len(self._disk_rows) == len(disks):
            for d in disks:
                row_data = self._disk_rows.get(d.device)
                if row_data is None:
                    continue
                name_lbl, stat_lbl, bar, prev_color = row_data
                name_lbl.setText(f"Disco {d.device}  ({d.label})")
                stat_lbl.setText(
                    f"{d.used_gb:.1f} GB usados / {d.total_gb:.1f} GB totales  ·  "
                    f"Libre: {d.free_gb:.1f} GB ({d.percent:.1f}%)"
                )
                bar.setValue(int(round(d.percent)))
                color = Colors.DANGER if d.percent >= 90 else (Colors.WARNING if d.percent >= 75 else Colors.SUCCESS)
                if color != prev_color:
                    bar.setStyleSheet(
                        f"QProgressBar {{ background-color: {Colors.BG_PLOT}; border-radius: 4px; min-height: 8px; max-height: 8px; }}"
                        f"QProgressBar::chunk {{ background-color: {color}; border-radius: 4px; }}"
                    )
                    self._disk_rows[d.device] = (name_lbl, stat_lbl, bar, color)
            return

        while self.disks_list_layout.count() > 0:
            item = self.disks_list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._disk_rows.clear()
        self._disk_sig = sig

        for d in disks:
            row_box = QFrame()
            row_box.setStyleSheet(
                f"QFrame {{ background-color: {Colors.BG_ELEVATED}; border: 1px solid {Colors.BORDER}; "
                f"border-radius: 10px; }}"
            )
            rl = QVBoxLayout(row_box)
            rl.setContentsMargins(14, 10, 14, 10)
            rl.setSpacing(6)

            top = QHBoxLayout()
            name_lbl = QLabel(f"Disco {d.device}  ({d.label})")
            name_lbl.setStyleSheet("font-weight: 600; font-size: 13px; border: none;")
            stat_lbl = QLabel(
                f"{d.used_gb:.1f} GB usados / {d.total_gb:.1f} GB totales  ·  "
                f"Libre: {d.free_gb:.1f} GB ({d.percent:.1f}%)"
            )
            stat_lbl.setObjectName("Mono")
            stat_lbl.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY}; border: none;")
            top.addWidget(name_lbl)
            top.addStretch(1)
            top.addWidget(stat_lbl)
            rl.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(round(d.percent)))
            bar.setTextVisible(False)
            color = Colors.DANGER if d.percent >= 90 else (Colors.WARNING if d.percent >= 75 else Colors.SUCCESS)
            bar.setStyleSheet(
                f"QProgressBar {{ background-color: {Colors.BG_PLOT}; border-radius: 4px; min-height: 8px; max-height: 8px; }}"
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 4px; }}"
            )
            rl.addWidget(bar)
            self.disks_list_layout.addWidget(row_box)
            self._disk_rows[d.device] = (name_lbl, stat_lbl, bar, color)

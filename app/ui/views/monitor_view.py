"""Real-time server resource monitor (CPU, RAM, Storage/Disks) via WMI / WinRM / Local."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.core.models import DiskMetric, ServerConnection, SystemMetrics, format_net_rate
from app.core.thread_utils import retire_worker
from app.services.monitor_service import MonitorWorker
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.charts import DonutGaugeWidget, SparklineWidget
from app.ui.widgets.flow_layout import WrapFlowLayout
from app.ui.widgets.timer_control import RefreshTimerControl


class MonitorView(QWidget):
    """Agentless Windows resource monitor showing CPU, RAM, Disk, and Network usage."""

    refresh_interval_changed = Signal(int)

    def __init__(self, initial_refresh_sec: int = 2, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._active_conn: Optional[ServerConnection] = None
        self._worker: Optional[MonitorWorker] = None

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
        placeholder = QLabel("Iniciá el monitoreo para visualizar las unidades lógicas (C:, D:, etc.).")
        placeholder.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_MUTED};")
        self.disks_list_layout.addWidget(placeholder)
        dl.addLayout(self.disks_list_layout)
        cl.addWidget(self.disks_card)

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

        self._worker = MonitorWorker(
            conn=conn,
            interval_ms=self.timer_ctrl.interval_ms,
            single_shot=not self.timer_ctrl.is_auto_enabled(),
            parent=self,
        )
        self._worker.metrics_ready.connect(self._on_metrics)
        self._worker.finished.connect(self._restore_btn)
        self._worker.start()

        self.btn_monitor.setText("  Detener")
        self.btn_monitor.setObjectName("DangerBtn")
        self.btn_monitor.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_monitor.style().unpolish(self.btn_monitor)
        self.btn_monitor.style().polish(self.btn_monitor)

    def stop_monitoring(self) -> None:
        if self._worker is not None:
            retire_worker(self._worker, self._worker.metrics_ready)
            self._worker = None
        self._restore_btn()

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

    def refresh_theme(self) -> None:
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

    def _render_disks(self, disks: list[DiskMetric]) -> None:
        while self.disks_list_layout.count() > 0:
            item = self.disks_list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if not disks:
            lbl = QLabel("No se detectaron discos fijos.")
            lbl.setStyleSheet(f"color: {Colors.TEXT_MUTED}; font-size: 12px;")
            self.disks_list_layout.addWidget(lbl)
            return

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

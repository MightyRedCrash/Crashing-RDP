"""Interactive live Ping diagnostics view with sparkline chart and KPI stats."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.core.models import PingSample, ServerConnection
from app.core.thread_utils import retire_worker
from app.services.ping_service import ContinuousPingWorker
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.charts import SparklineWidget
from app.ui.widgets.flow_layout import WrapFlowLayout


class _StatBox(QFrame):
    def __init__(self, title: str, role: str = "primary", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self._role = role
        self._custom_color: Optional[str] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        self.lbl_t = QLabel(title)
        self.lbl_v = QLabel("--")
        self.lbl_v.setObjectName("Mono")
        self.lbl_s = QLabel("")
        lay.addWidget(self.lbl_t)
        lay.addWidget(self.lbl_v)
        lay.addWidget(self.lbl_s)
        self.refresh_theme()

    def _role_color(self) -> str:
        if self._custom_color:
            return self._custom_color
        if self._role == "cyan":
            return Colors.CYAN
        if self._role == "success":
            return Colors.SUCCESS
        if self._role == "accent":
            return Colors.ACCENT
        return Colors.TEXT_PRIMARY

    def set_status_color(self, color: Optional[str]) -> None:
        self._custom_color = color
        self.lbl_v.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {self._role_color()};")

    def refresh_language(self) -> None:
        from app.core.i18n import tr

        self.ed_host.setPlaceholderText(
            tr("IP o hostname (ej: 8.8.8.8 o 192.168.1.1)", "IP or hostname (e.g. 8.8.8.8 or 192.168.1.1)")
        )
        running = self._worker is not None and self._worker.isRunning()
        if not running:
            self.btn_toggle.setText(tr("  Iniciar Ping", "  Start Ping"))
        else:
            self.btn_toggle.setText(tr("  Detener", "  Stop"))
        self.btn_clear.setText(tr("Limpiar", "Clear"))
        self.stat_last.lbl_t.setText(tr("Última latencia", "Last latency"))
        self.stat_avg.lbl_t.setText(tr("Promedio / Mín / Máx", "Avg / Min / Max"))
        self.stat_loss.lbl_t.setText(tr("Pérdida de paquetes", "Packet loss"))
        self.stat_jitter.lbl_t.setText(tr("Jitter (variación)", "Jitter (variance)"))
        if hasattr(self, "_chart_lbl"):
            self._chart_lbl.setText(tr("HISTORIAL DE LATENCIA (ms)", "LATENCY HISTORY (ms)"))

    def refresh_theme(self) -> None:
        self.lbl_t.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY}; font-weight: 500;")
        self.lbl_v.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {self._role_color()};")
        self.lbl_s.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_MUTED};")

    def set_value(self, value: str, sub: str = "") -> None:
        self.lbl_v.setText(value)
        self.lbl_s.setText(sub)


class PingView(QWidget):
    """Live ICMP Ping workbench."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._worker: Optional[ContinuousPingWorker] = None
        self._sent = 0
        self._ok = 0
        self._rtts: list[float] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        self.lbl_title = QLabel("Ping")
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        root.addWidget(self.lbl_title)

        # Control strip
        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        sl = WrapFlowLayout(strip, margin=12, h_spacing=8, v_spacing=8)

        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(150)
        self.cb_server.setMaximumWidth(230)
        self.cb_server.currentIndexChanged.connect(self._on_server_pick)
        sl.addWidget(self.cb_server)

        self.ed_host = QLineEdit()
        self.ed_host.setMinimumWidth(150)
        self.ed_host.setPlaceholderText(
            tr("IP o hostname (ej: 8.8.8.8 o 192.168.1.1)", "IP or hostname (e.g. 8.8.8.8 or 192.168.1.1)")
        )
        self.ed_host.returnPressed.connect(self.toggle_ping)
        sl.addWidget(self.ed_host)

        self.cb_count = QComboBox()
        self.cb_count.addItem("Continuo", None)
        self.cb_count.addItem("4 pings", 4)
        self.cb_count.addItem("10 pings", 10)
        self.cb_count.addItem("25 pings", 25)
        self.cb_count.setMinimumWidth(96)
        sl.addWidget(self.cb_count)

        self.cb_interval = QComboBox()
        self.cb_interval.addItem("Cada 1s", 1000)
        self.cb_interval.addItem("Cada 0.5s", 500)
        self.cb_interval.addItem("Cada 2s", 2000)
        self.cb_interval.setMinimumWidth(92)
        sl.addWidget(self.cb_interval)

        self.btn_toggle = QPushButton(tr("  Iniciar Ping", "  Start Ping"))
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setIcon(svg_icon("play", "#FFFFFF", 14))
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.clicked.connect(self.toggle_ping)
        sl.addWidget(self.btn_toggle)

        self.btn_clear = QPushButton(tr("Limpiar", "Clear"))
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self.reset_stats)
        sl.addWidget(self.btn_clear)

        root.addWidget(strip)

        # KPI Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.stat_last = _StatBox(tr("Última latencia", "Last latency"), "cyan")
        self.stat_avg = _StatBox(tr("Promedio / Mín / Máx", "Avg / Min / Max"), "primary")
        self.stat_loss = _StatBox(tr("Pérdida de paquetes", "Packet loss"), "success")
        self.stat_jitter = _StatBox(tr("Jitter (variación)", "Jitter (variance)"), "accent")
        for w in (self.stat_last, self.stat_avg, self.stat_loss, self.stat_jitter):
            kpi_row.addWidget(w, 1)
        root.addLayout(kpi_row)

        # Sparkline card
        chart_card = QFrame()
        chart_card.setObjectName("MetricCard")
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(16, 12, 16, 12)
        cl.setSpacing(6)
        self._chart_lbl = QLabel(tr("HISTORIAL DE LATENCIA (ms)", "LATENCY HISTORY (ms)"))
        self._chart_lbl.setObjectName("SectionLabel")
        cl.addWidget(self._chart_lbl)
        self.sparkline = SparklineWidget(max_points=60, line_color=Colors.CYAN, unit="ms", fixed_max=None)
        self.sparkline.setMinimumHeight(145)
        cl.addWidget(self.sparkline)
        root.addWidget(chart_card)

        # Console output
        log_card = QFrame()
        log_card.setObjectName("MetricCard")
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(14, 10, 14, 12)
        ll.setSpacing(6)
        l_lbl = QLabel("CONSOLA DE RESPUESTAS")
        l_lbl.setObjectName("SectionLabel")
        ll.addWidget(l_lbl)

        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self._apply_console_style()
        ll.addWidget(self.console, 1)
        root.addWidget(log_card, 1)

    def _apply_console_style(self) -> None:
        self.console.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {Colors.BG_CONSOLE}; border: 1px solid {Colors.BORDER_SUBTLE}; "
            f"border-radius: 8px; font-family: 'Cascadia Mono', 'Consolas', monospace; "
            f"font-size: 12px; color: {Colors.TEXT_PRIMARY}; padding: 8px; }}"
        )

    def refresh_language(self) -> None:
        from app.core.i18n import tr

        self.ed_host.setPlaceholderText(
            tr("IP o hostname (ej: 8.8.8.8 o 192.168.1.1)", "IP or hostname (e.g. 8.8.8.8 or 192.168.1.1)")
        )
        running = self._worker is not None and self._worker.isRunning()
        if not running:
            self.btn_toggle.setText(tr("  Iniciar Ping", "  Start Ping"))
        else:
            self.btn_toggle.setText(tr("  Detener", "  Stop"))
        self.btn_clear.setText(tr("Limpiar", "Clear"))
        self.stat_last.lbl_t.setText(tr("Última latencia", "Last latency"))
        self.stat_avg.lbl_t.setText(tr("Promedio / Mín / Máx", "Avg / Min / Max"))
        self.stat_loss.lbl_t.setText(tr("Pérdida de paquetes", "Packet loss"))
        self.stat_jitter.lbl_t.setText(tr("Jitter (variación)", "Jitter (variance)"))
        if hasattr(self, "_chart_lbl"):
            self._chart_lbl.setText(tr("HISTORIAL DE LATENCIA (ms)", "LATENCY HISTORY (ms)"))

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self._apply_console_style()
        self.sparkline.set_color(Colors.CYAN)
        for w in (self.stat_last, self.stat_avg, self.stat_loss, self.stat_jitter):
            w.refresh_theme()
        if not (self._worker and self._worker.isRunning()):
            self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 14))

    def set_servers(self, servers: list[ServerConnection]) -> None:
        self._servers = list(servers)
        current_id = self.cb_server.currentData()
        self.cb_server.blockSignals(True)
        self.cb_server.clear()
        self.cb_server.addItem("Host personalizado...", None)
        for s in self._servers:
            self.cb_server.addItem(f"{s.name} ({s.host})", s.id)
        if current_id:
            idx = self.cb_server.findData(current_id)
            if idx >= 0:
                self.cb_server.setCurrentIndex(idx)
        self.cb_server.blockSignals(False)

    def target_server(self, conn: ServerConnection, auto_start: bool = True) -> None:
        self.stop_ping()
        idx = self.cb_server.findData(conn.id)
        if idx >= 0:
            self.cb_server.blockSignals(True)
            self.cb_server.setCurrentIndex(idx)
            self.cb_server.blockSignals(False)
        self.ed_host.setText(conn.host)
        if auto_start:
            self.start_ping()

    def _on_server_pick(self, index: int) -> None:
        sid = self.cb_server.itemData(index)
        if not sid:
            return
        srv = next((s for s in self._servers if s.id == sid), None)
        if srv:
            self.ed_host.setText(srv.host)

    def reset_stats(self) -> None:
        self._sent = 0
        self._ok = 0
        self._rtts.clear()
        self.sparkline.clear()
        self.console.clear()
        self.stat_last.set_value("--", "")
        self.stat_avg.set_value("--", "")
        self.stat_loss.set_status_color(None)
        self.stat_loss.set_value("--", "")
        self.stat_jitter.set_value("--", "")

    def toggle_ping(self) -> None:
        if self._worker and self._worker.isRunning():
            self.stop_ping()
        else:
            self.start_ping()

    def start_ping(self) -> None:
        host = self.ed_host.text().strip()
        if not host:
            self.ed_host.setFocus()
            return
        self.stop_ping()
        self.reset_stats()

        count = self.cb_count.currentData()
        interval_ms = int(self.cb_interval.currentData() or 1000)

        self.console.appendPlainText(f">>> Iniciando prueba ICMP hacia {host} ...")
        self._worker = ContinuousPingWorker(host=host, interval_ms=interval_ms, count=count, parent=self)
        self._worker.sample_ready.connect(self._on_sample)
        self._worker.finished_ping.connect(self._on_finished)
        self._worker.start()

        self.btn_toggle.setText("  Detener")
        self.btn_toggle.setObjectName("DangerBtn")
        self.btn_toggle.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def stop_ping(self) -> None:
        if self._worker is not None:
            retire_worker(self._worker, self._worker.sample_ready, self._worker.finished_ping)
            self._worker = None
        self._restore_start_button()

    def _on_finished(self) -> None:
        self._restore_start_button()

    def _restore_start_button(self) -> None:
        self.btn_toggle.setText("  Iniciar Ping")
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setIcon(svg_icon("play", "#FFFFFF", 14))
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def _on_sample(self, sample: PingSample) -> None:
        self._sent += 1
        if sample.success and sample.latency_ms is not None:
            self._ok += 1
            self._rtts.append(sample.latency_ms)
            self.sparkline.add_point(sample.latency_ms)
            ttl_txt = f"TTL={sample.ttl}" if sample.ttl is not None else "TTL=--"
            self.console.appendPlainText(
                f"[{sample.timestamp}] #{sample.seq:03d}  Respuesta desde {sample.ip}: "
                f"tiempo={sample.latency_ms:.1f} ms  {ttl_txt}"
            )
            self.stat_last.set_value(f"{sample.latency_ms:.1f} ms", f"IP {sample.ip}")
        else:
            self.sparkline.add_point(None)
            self.console.appendPlainText(
                f"[{sample.timestamp}] #{sample.seq:03d}  ERROR ({sample.host}): {sample.error}"
            )
            self.stat_last.set_value("Timeout", sample.error[:32])

        self.console.moveCursor(QTextCursor.MoveOperation.End)

        loss_pct = ((self._sent - self._ok) / self._sent) * 100.0 if self._sent else 0.0
        self.stat_loss.set_value(f"{loss_pct:.1f}%", f"{self._ok}/{self._sent} recibidos")
        if loss_pct == 0:
            self.stat_loss.set_status_color(Colors.SUCCESS)
        elif loss_pct < 30:
            self.stat_loss.set_status_color(Colors.WARNING)
        else:
            self.stat_loss.set_status_color(Colors.DANGER)

        if self._rtts:
            avg = sum(self._rtts) / len(self._rtts)
            mn = min(self._rtts)
            mx = max(self._rtts)
            self.stat_avg.set_value(f"{avg:.1f} ms", f"Mín {mn:.1f} · Máx {mx:.1f} ms")
            if len(self._rtts) >= 2:
                diffs = [abs(self._rtts[i] - self._rtts[i - 1]) for i in range(1, len(self._rtts))]
                jitter = sum(diffs) / len(diffs)
                self.stat_jitter.set_value(f"{jitter:.2f} ms", "Estabilidad de enlace")
            else:
                self.stat_jitter.set_value("0.00 ms", "Calculando...")

"""Interactive live Ping diagnostics view with DNS resolution and 2-3 parallel server mode."""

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
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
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


def _format_dns_badge_text(host: str, dns_name: str, resolved_ip: str) -> str:
    """Formats a readable DNS badge string from resolved hostname and IP."""
    name = (dns_name or "").strip()
    ip = (resolved_ip or "").strip()
    raw = (host or "").strip()
    if name and ip:
        if name.lower() == ip.lower():
            return f"DNS: {ip}"
        return f"DNS: {name} ({ip})"
    if name:
        return f"DNS: {name}"
    if ip:
        return f"IP: {ip}"
    if raw:
        return f"DNS: {raw}"
    return "DNS: --"


class _StatBox(QFrame):
    def __init__(self, title: str, role: str = "primary", compact: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self._role = role
        self._compact = compact
        self._custom_color: Optional[str] = None
        lay = QVBoxLayout(self)
        if compact:
            lay.setContentsMargins(10, 7, 10, 7)
            lay.setSpacing(2)
        else:
            lay.setContentsMargins(14, 10, 14, 10)
            lay.setSpacing(4)
        self.lbl_t = QLabel(title)
        self.lbl_t.setWordWrap(True)
        self.lbl_v = QLabel("--")
        self.lbl_v.setObjectName("Mono")
        self.lbl_s = QLabel("")
        self.lbl_s.setWordWrap(True)
        for lbl in (self.lbl_t, self.lbl_v, self.lbl_s):
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl.setMinimumWidth(0)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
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
        v_sz = 14 if self._compact else 19
        self.lbl_v.setStyleSheet(f"font-size: {v_sz}px; font-weight: 700; color: {self._role_color()};")

    def refresh_theme(self) -> None:
        t_sz = 10.5 if self._compact else 11.5
        v_sz = 14 if self._compact else 19
        s_sz = 10 if self._compact else 11
        self.lbl_t.setStyleSheet(f"font-size: {t_sz}px; color: {Colors.TEXT_SECONDARY}; font-weight: 500;")
        self.lbl_v.setStyleSheet(f"font-size: {v_sz}px; font-weight: 700; color: {self._role_color()};")
        self.lbl_s.setStyleSheet(f"font-size: {s_sz}px; color: {Colors.TEXT_MUTED};")

    def set_value(self, value: str, sub: str = "") -> None:
        self.lbl_v.setText(value)
        self.lbl_s.setText(sub)


class _PingSlotPanel(QFrame):
    """Independent ping monitor card used in 2-3 parallel server comparison mode."""

    def __init__(self, slot_index: int, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(220)

        self.slot_index = slot_index
        self._servers: list[ServerConnection] = []
        self._worker: Optional[ContinuousPingWorker] = None
        self._sent = 0
        self._ok = 0
        self._rtts: list[float] = []
        self._dns_name = ""
        self._dns_ip = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        # Header row: slot title + controls
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.lbl_slot = QLabel(tr(f"Servidor {slot_index}", f"Server {slot_index}"))
        self.lbl_slot.setObjectName("SectionLabel")
        top_row.addWidget(self.lbl_slot)
        top_row.addStretch(1)

        self.btn_clear = QPushButton(tr("Limpiar", "Clear"))
        self.btn_clear.setFixedHeight(26)
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self.reset_stats)
        top_row.addWidget(self.btn_clear)

        self.btn_toggle = QPushButton(tr("  Iniciar", "  Start"))
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setFixedHeight(26)
        self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 12))
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.clicked.connect(self.toggle_ping)
        top_row.addWidget(self.btn_toggle)
        lay.addLayout(top_row)

        # Server selector + manual host
        pick_lay = WrapFlowLayout(None, margin=0, h_spacing=6, v_spacing=6)
        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(110)
        self.cb_server.setMaximumWidth(210)
        self.cb_server.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_server.currentIndexChanged.connect(self._on_server_pick)
        pick_lay.addWidget(self.cb_server)

        self.ed_host = QLineEdit()
        self.ed_host.setMinimumWidth(120)
        self.ed_host.setPlaceholderText(tr("IP o hostname...", "IP or hostname..."))
        self.ed_host.returnPressed.connect(self.toggle_ping)
        pick_lay.addWidget(self.ed_host)
        lay.addLayout(pick_lay)

        # DNS Resolution Badge
        self.lbl_dns = QLabel("DNS: --")
        self.lbl_dns.setObjectName("Mono")
        self.lbl_dns.setWordWrap(True)
        self.lbl_dns.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.lbl_dns)

        # Compact KPI Row (2x2 friendly)
        kpi_grid_top = QHBoxLayout()
        kpi_grid_top.setSpacing(6)
        self.stat_last = _StatBox(tr("Última", "Last"), "cyan", compact=True)
        self.stat_avg = _StatBox(tr("Prom / Mín / Máx", "Avg / Min / Max"), "primary", compact=True)
        kpi_grid_top.addWidget(self.stat_last, 1)
        kpi_grid_top.addWidget(self.stat_avg, 1)
        lay.addLayout(kpi_grid_top)

        kpi_grid_bot = QHBoxLayout()
        kpi_grid_bot.setSpacing(6)
        self.stat_loss = _StatBox(tr("Pérdida", "Loss"), "success", compact=True)
        self.stat_jitter = _StatBox(tr("Jitter", "Jitter"), "accent", compact=True)
        kpi_grid_bot.addWidget(self.stat_loss, 1)
        kpi_grid_bot.addWidget(self.stat_jitter, 1)
        lay.addLayout(kpi_grid_bot)

        # Sparkline
        self.sparkline = SparklineWidget(max_points=50, line_color=Colors.CYAN, unit="ms", fixed_max=None)
        self.sparkline.setMinimumHeight(92)
        lay.addWidget(self.sparkline)

        # Compact Console
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMinimumHeight(88)
        lay.addWidget(self.console, 1)

        self.refresh_theme()

    def _apply_dns_style(self, resolved: bool = False) -> None:
        if resolved:
            self.lbl_dns.setStyleSheet(
                f"font-size: 11px; color: {Colors.CYAN}; background-color: {Colors.ACCENT_SOFT}; "
                f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: 6px; padding: 3px 8px; font-weight: 600;"
            )
        else:
            self.lbl_dns.setStyleSheet(
                f"font-size: 11px; color: {Colors.TEXT_MUTED}; background-color: {Colors.BG_ELEVATED}; "
                f"border: 1px solid {Colors.BORDER}; border-radius: 6px; padding: 3px 8px;"
            )

    def _apply_console_style(self) -> None:
        self.console.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {Colors.BG_CONSOLE}; border: 1px solid {Colors.BORDER_SUBTLE}; "
            f"border-radius: 8px; font-family: 'Cascadia Mono', 'Consolas', monospace; "
            f"font-size: 11px; color: {Colors.TEXT_PRIMARY}; padding: 6px; }}"
        )

    def refresh_language(self) -> None:
        self.lbl_slot.setText(tr(f"Servidor {self.slot_index}", f"Server {self.slot_index}"))
        self.ed_host.setPlaceholderText(tr("IP o hostname...", "IP or hostname..."))
        self.btn_clear.setText(tr("Limpiar", "Clear"))
        running = self._worker is not None and self._worker.isRunning()
        self.btn_toggle.setText(tr("  Detener", "  Stop") if running else tr("  Iniciar", "  Start"))
        self.stat_last.lbl_t.setText(tr("Última", "Last"))
        self.stat_avg.lbl_t.setText(tr("Prom / Mín / Máx", "Avg / Min / Max"))
        self.stat_loss.lbl_t.setText(tr("Pérdida", "Loss"))
        self.stat_jitter.lbl_t.setText(tr("Jitter", "Jitter"))
        if self.cb_server.count() > 0:
            self.cb_server.setItemText(0, tr("Personalizado...", "Custom..."))

    def refresh_theme(self) -> None:
        self._apply_console_style()
        self._apply_dns_style(bool(self._dns_name or self._dns_ip))
        self.sparkline.set_color(Colors.CYAN)
        for w in (self.stat_last, self.stat_avg, self.stat_loss, self.stat_jitter):
            w.refresh_theme()
        if not (self._worker and self._worker.isRunning()):
            self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 12))

    def set_servers(self, servers: list[ServerConnection]) -> None:
        self._servers = list(servers)
        current_id = self.cb_server.currentData()
        self.cb_server.blockSignals(True)
        self.cb_server.clear()
        self.cb_server.addItem(tr("Personalizado...", "Custom..."), None)
        for s in self._servers:
            self.cb_server.addItem(f"{s.name} ({s.host})", s.id)
        if current_id:
            idx = self.cb_server.findData(current_id)
            if idx >= 0:
                self.cb_server.setCurrentIndex(idx)
        elif not self.ed_host.text().strip() and len(self._servers) >= self.slot_index:
            srv = self._servers[self.slot_index - 1]
            self.cb_server.setCurrentIndex(self.slot_index)
            self.ed_host.setText(srv.host)
        self.cb_server.blockSignals(False)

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
        self._dns_name = ""
        self._dns_ip = ""
        self.lbl_dns.setText("DNS: --")
        self._apply_dns_style(False)
        self.sparkline.clear()
        self.console.clear()
        self.stat_last.set_value("--", "")
        self.stat_avg.set_value("--", "")
        self.stat_loss.set_status_color(None)
        self.stat_loss.set_value("--", "")
        self.stat_jitter.set_value("--", "")

    def is_running(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def toggle_ping(self) -> None:
        if self.is_running():
            self.stop_ping()
        else:
            self.start_ping()

    def start_ping(self, interval_ms: int = 1000, count: Optional[int] = None) -> None:
        host = self.ed_host.text().strip()
        if not host:
            self.ed_host.setFocus()
            return
        self.stop_ping()
        self.reset_stats()

        self.lbl_dns.setText(tr(f"DNS: resolviendo {host}...", f"DNS: resolving {host}..."))
        self.console.appendPlainText(tr(f">>> Ping ICMP → {host} ...", f">>> ICMP Ping → {host} ..."))

        self._worker = ContinuousPingWorker(host=host, interval_ms=interval_ms, count=count, parent=self)
        self._worker.dns_resolved.connect(self._on_dns_resolved)
        self._worker.sample_ready.connect(self._on_sample)
        self._worker.finished_ping.connect(self._on_finished)
        self._worker.start()

        self.btn_toggle.setText(tr("  Detener", "  Stop"))
        self.btn_toggle.setObjectName("DangerBtn")
        self.btn_toggle.setIcon(svg_icon("stop", "#FCA5A5", 12))
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def stop_ping(self) -> None:
        if self._worker is not None:
            retire_worker(
                self._worker,
                self._worker.sample_ready,
                self._worker.finished_ping,
                self._worker.dns_resolved,
            )
            self._worker = None
        self._restore_start_button()

    def _on_finished(self) -> None:
        self._restore_start_button()

    def _restore_start_button(self) -> None:
        self.btn_toggle.setText(tr("  Iniciar", "  Start"))
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 12))
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def _on_dns_resolved(self, dns_name: str, resolved_ip: str) -> None:
        self._dns_name = dns_name
        self._dns_ip = resolved_ip
        text = _format_dns_badge_text(self.ed_host.text().strip(), dns_name, resolved_ip)
        self.lbl_dns.setText(text)
        self._apply_dns_style(bool(dns_name or resolved_ip))
        if dns_name or resolved_ip:
            self.console.appendPlainText(f">>> {text}")

    def _on_sample(self, sample: PingSample) -> None:
        self._sent += 1
        if sample.success and sample.latency_ms is not None:
            self._ok += 1
            self._rtts.append(sample.latency_ms)
            self.sparkline.add_point(sample.latency_ms)
            ttl_txt = f"TTL={sample.ttl}" if sample.ttl is not None else "TTL=--"
            self.console.appendPlainText(
                f"[{sample.timestamp}] #{sample.seq:02d} {sample.ip}: {sample.latency_ms:.1f}ms {ttl_txt}"
            )
            self.stat_last.set_value(f"{sample.latency_ms:.1f} ms", sample.ip)
        else:
            self.sparkline.add_point(None)
            self.console.appendPlainText(
                f"[{sample.timestamp}] #{sample.seq:02d} ERR: {sample.error}"
            )
            self.stat_last.set_value("Timeout", sample.error[:24])

        self.console.moveCursor(QTextCursor.MoveOperation.End)

        loss_pct = ((self._sent - self._ok) / self._sent) * 100.0 if self._sent else 0.0
        self.stat_loss.set_value(f"{loss_pct:.1f}%", f"{self._ok}/{self._sent}")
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
            self.stat_avg.set_value(f"{avg:.1f} ms", f"{mn:.0f}/{mx:.0f} ms")
            if len(self._rtts) >= 2:
                diffs = [abs(self._rtts[i] - self._rtts[i - 1]) for i in range(1, len(self._rtts))]
                jitter = sum(diffs) / len(diffs)
                self.stat_jitter.set_value(f"{jitter:.2f} ms", "")
            else:
                self.stat_jitter.set_value("0.00 ms", "")


class PingView(QWidget):
    """Live ICMP Ping workbench with DNS resolution and 2-3 parallel server mode."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._worker: Optional[ContinuousPingWorker] = None
        self._sent = 0
        self._ok = 0
        self._rtts: list[float] = []
        self._dns_name = ""
        self._dns_ip = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Header + Parallel mode toggle
        hdr = WrapFlowLayout(None, margin=0, h_spacing=10, v_spacing=6)
        self.lbl_title = QLabel("Ping")
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        hdr.addWidget(self.lbl_title)

        self.btn_parallel_mode = QPushButton(tr("  Paralelo (2-3)", "  Parallel (2-3)"))
        self.btn_parallel_mode.setObjectName("PillBtn")
        self.btn_parallel_mode.setCheckable(True)
        self.btn_parallel_mode.setIcon(svg_icon("layout", Colors.ACCENT, 14))
        self.btn_parallel_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_parallel_mode.toggled.connect(self._on_parallel_mode_toggled)
        hdr.addWidget(self.btn_parallel_mode)
        root.addLayout(hdr)

        self.mode_stack = QStackedWidget()
        self.mode_stack.addWidget(self._build_single_page())
        self.mode_stack.addWidget(self._build_parallel_page())
        root.addWidget(self.mode_stack, 1)

        self._apply_slot_count(2)
        self.refresh_theme()

    # ------------------------------------------------------------------
    # Page 0: Single-server Ping
    # ------------------------------------------------------------------
    def _build_single_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # Control strip
        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        strip_v = QVBoxLayout(strip)
        strip_v.setContentsMargins(12, 10, 12, 10)
        strip_v.setSpacing(8)

        sl = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=8)

        self.cb_server = QComboBox()
        self.cb_server.setMinimumWidth(135)
        self.cb_server.setMaximumWidth(230)
        self.cb_server.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_server.currentIndexChanged.connect(self._on_server_pick)
        sl.addWidget(self.cb_server)

        self.ed_host = QLineEdit()
        self.ed_host.setMinimumWidth(145)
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
        self.cb_count.setMinimumWidth(92)
        sl.addWidget(self.cb_count)

        self.cb_interval = QComboBox()
        self.cb_interval.addItem("Cada 1s", 1000)
        self.cb_interval.addItem("Cada 0.5s", 500)
        self.cb_interval.addItem("Cada 2s", 2000)
        self.cb_interval.setMinimumWidth(92)
        sl.addWidget(self.cb_interval)

        self.btn_toggle = QPushButton(tr("  Iniciar Ping", "  Start Ping"))
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 14))
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.clicked.connect(self.toggle_ping)
        sl.addWidget(self.btn_toggle)

        self.btn_clear = QPushButton(tr("Limpiar", "Clear"))
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self.reset_stats)
        sl.addWidget(self.btn_clear)
        strip_v.addLayout(sl)

        # DNS Resolution Badge row
        dns_row = QHBoxLayout()
        dns_row.setContentsMargins(0, 0, 0, 0)
        self.lbl_dns = QLabel("DNS: --")
        self.lbl_dns.setObjectName("Mono")
        self.lbl_dns.setWordWrap(True)
        self.lbl_dns.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dns_row.addWidget(self.lbl_dns)
        dns_row.addStretch(1)
        strip_v.addLayout(dns_row)

        lay.addWidget(strip)

        # KPI Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.stat_last = _StatBox(tr("Última latencia", "Last latency"), "cyan")
        self.stat_avg = _StatBox(tr("Promedio / Mín / Máx", "Avg / Min / Max"), "primary")
        self.stat_loss = _StatBox(tr("Pérdida de paquetes", "Packet loss"), "success")
        self.stat_jitter = _StatBox(tr("Jitter (variación)", "Jitter (variance)"), "accent")
        for w in (self.stat_last, self.stat_avg, self.stat_loss, self.stat_jitter):
            kpi_row.addWidget(w, 1)
        lay.addLayout(kpi_row)

        # Sparkline card
        chart_card = QFrame()
        chart_card.setObjectName("MetricCard")
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(6)
        self._chart_lbl = QLabel(tr("HISTORIAL DE LATENCIA (ms)", "LATENCY HISTORY (ms)"))
        self._chart_lbl.setObjectName("SectionLabel")
        cl.addWidget(self._chart_lbl)
        self.sparkline = SparklineWidget(max_points=60, line_color=Colors.CYAN, unit="ms", fixed_max=None)
        self.sparkline.setMinimumHeight(130)
        cl.addWidget(self.sparkline)
        lay.addWidget(chart_card)

        # Console output
        log_card = QFrame()
        log_card.setObjectName("MetricCard")
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(14, 10, 14, 10)
        ll.setSpacing(6)
        self._log_lbl = QLabel(tr("CONSOLA DE RESPUESTAS", "RESPONSE CONSOLE"))
        self._log_lbl.setObjectName("SectionLabel")
        ll.addWidget(self._log_lbl)

        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self._apply_console_style()
        ll.addWidget(self.console, 1)
        lay.addWidget(log_card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 1: Parallel 2-3 Server Ping
    # ------------------------------------------------------------------
    def _build_parallel_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        strip = QFrame()
        strip.setObjectName("ToolbarStrip")
        sl = WrapFlowLayout(strip, margin=10, h_spacing=8, v_spacing=8)

        self.cb_slot_count = QComboBox()
        self.cb_slot_count.addItem(tr("2 servidores", "2 servers"), 2)
        self.cb_slot_count.addItem(tr("3 servidores", "3 servers"), 3)
        self.cb_slot_count.setMinimumWidth(115)
        self.cb_slot_count.currentIndexChanged.connect(self._on_slot_count_changed)
        sl.addWidget(self.cb_slot_count)

        self.cb_par_interval = QComboBox()
        self.cb_par_interval.addItem("Cada 1s", 1000)
        self.cb_par_interval.addItem("Cada 0.5s", 500)
        self.cb_par_interval.addItem("Cada 2s", 2000)
        self.cb_par_interval.setMinimumWidth(92)
        sl.addWidget(self.cb_par_interval)

        self.btn_start_all = QPushButton(tr("  Iniciar todos", "  Start all"))
        self.btn_start_all.setObjectName("PrimaryBtn")
        self.btn_start_all.setIcon(svg_icon("play", Colors.ON_ACCENT, 13))
        self.btn_start_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_all.clicked.connect(self.start_all_parallel)
        sl.addWidget(self.btn_start_all)

        self.btn_stop_all = QPushButton(tr("  Detener todos", "  Stop all"))
        self.btn_stop_all.setObjectName("DangerBtn")
        self.btn_stop_all.setIcon(svg_icon("stop", "#FCA5A5", 12))
        self.btn_stop_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_all.clicked.connect(self.stop_all_parallel)
        sl.addWidget(self.btn_stop_all)

        lay.addWidget(strip)

        self.par_scroll = QScrollArea()
        self.par_scroll.setWidgetResizable(True)
        self.par_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.par_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.par_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.par_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.par_splitter.setChildrenCollapsible(False)
        self.par_splitter.setHandleWidth(6)

        self._slots: list[_PingSlotPanel] = [
            _PingSlotPanel(1, self.par_splitter),
            _PingSlotPanel(2, self.par_splitter),
            _PingSlotPanel(3, self.par_splitter),
        ]
        for slot in self._slots:
            self.par_splitter.addWidget(slot)

        self.par_scroll.setWidget(self.par_splitter)
        lay.addWidget(self.par_scroll, 1)
        return page

    def _sync_parallel_orientation(self) -> None:
        if hasattr(self, "par_splitter"):
            want_vert = self.width() < 860
            target_orient = Qt.Orientation.Vertical if want_vert else Qt.Orientation.Horizontal
            if self.par_splitter.orientation() != target_orient:
                self.par_splitter.setOrientation(target_orient)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_parallel_orientation()

    def _on_parallel_mode_toggled(self, enabled: bool) -> None:
        self.mode_stack.setCurrentIndex(1 if enabled else 0)
        if enabled:
            self._sync_parallel_orientation()
            self.btn_parallel_mode.setIcon(svg_icon("layout", Colors.ON_ACCENT, 14))
        else:
            self.btn_parallel_mode.setIcon(svg_icon("layout", Colors.ACCENT, 14))

    def _on_slot_count_changed(self, _index: int) -> None:
        count = int(self.cb_slot_count.currentData() or 2)
        self._apply_slot_count(count)

    def _apply_slot_count(self, count: int) -> None:
        count = 3 if count >= 3 else 2
        for i, slot in enumerate(self._slots):
            visible = i < count
            if not visible:
                slot.stop_ping()
            slot.setVisible(visible)
        if count == 2:
            self.par_splitter.setSizes([500, 500, 0])
        else:
            self.par_splitter.setSizes([340, 340, 340])

    def start_all_parallel(self) -> None:
        interval_ms = int(self.cb_par_interval.currentData() or 1000)
        count = int(self.cb_slot_count.currentData() or 2)
        for slot in self._slots[:count]:
            if slot.ed_host.text().strip():
                slot.start_ping(interval_ms=interval_ms)

    def stop_all_parallel(self) -> None:
        for slot in self._slots:
            slot.stop_ping()

    def _apply_dns_style(self, resolved: bool = False) -> None:
        if resolved:
            self.lbl_dns.setStyleSheet(
                f"font-size: 11.5px; color: {Colors.CYAN}; background-color: {Colors.ACCENT_SOFT}; "
                f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: 6px; padding: 3px 9px; font-weight: 600;"
            )
        else:
            self.lbl_dns.setStyleSheet(
                f"font-size: 11.5px; color: {Colors.TEXT_MUTED}; background-color: {Colors.BG_ELEVATED}; "
                f"border: 1px solid {Colors.BORDER}; border-radius: 6px; padding: 3px 9px;"
            )

    def _apply_console_style(self) -> None:
        self.console.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {Colors.BG_CONSOLE}; border: 1px solid {Colors.BORDER_SUBTLE}; "
            f"border-radius: 8px; font-family: 'Cascadia Mono', 'Consolas', monospace; "
            f"font-size: 12px; color: {Colors.TEXT_PRIMARY}; padding: 8px; }}"
        )

    def refresh_language(self) -> None:
        self.btn_parallel_mode.setText(tr("  Paralelo (2-3)", "  Parallel (2-3)"))
        self.ed_host.setPlaceholderText(
            tr("IP o hostname (ej: 8.8.8.8 o 192.168.1.1)", "IP or hostname (e.g. 8.8.8.8 or 192.168.1.1)")
        )
        running = self._worker is not None and self._worker.isRunning()
        self.btn_toggle.setText(tr("  Detener", "  Stop") if running else tr("  Iniciar Ping", "  Start Ping"))
        self.btn_clear.setText(tr("Limpiar", "Clear"))
        self.stat_last.lbl_t.setText(tr("Última latencia", "Last latency"))
        self.stat_avg.lbl_t.setText(tr("Promedio / Mín / Máx", "Avg / Min / Max"))
        self.stat_loss.lbl_t.setText(tr("Pérdida de paquetes", "Packet loss"))
        self.stat_jitter.lbl_t.setText(tr("Jitter (variación)", "Jitter (variance)"))
        self._chart_lbl.setText(tr("HISTORIAL DE LATENCIA (ms)", "LATENCY HISTORY (ms)"))
        self._log_lbl.setText(tr("CONSOLA DE RESPUESTAS", "RESPONSE CONSOLE"))
        self.cb_slot_count.setItemText(0, tr("2 servidores", "2 servers"))
        self.cb_slot_count.setItemText(1, tr("3 servidores", "3 servers"))
        self.btn_start_all.setText(tr("  Iniciar todos", "  Start all"))
        self.btn_stop_all.setText(tr("  Detener todos", "  Stop all"))
        if self.cb_server.count() > 0:
            self.cb_server.setItemText(0, tr("Host personalizado...", "Custom host..."))
        for slot in self._slots:
            slot.refresh_language()

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self._apply_console_style()
        self._apply_dns_style(bool(self._dns_name or self._dns_ip))
        self.sparkline.set_color(Colors.CYAN)
        for w in (self.stat_last, self.stat_avg, self.stat_loss, self.stat_jitter):
            w.refresh_theme()
        if not (self._worker and self._worker.isRunning()):
            self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 14))
        self.btn_start_all.setIcon(svg_icon("play", Colors.ON_ACCENT, 13))
        par_on = self.btn_parallel_mode.isChecked()
        self.btn_parallel_mode.setIcon(svg_icon("layout", Colors.ON_ACCENT if par_on else Colors.ACCENT, 14))
        for slot in self._slots:
            slot.refresh_theme()

    def set_servers(self, servers: list[ServerConnection]) -> None:
        self._servers = list(servers)
        current_id = self.cb_server.currentData()
        self.cb_server.blockSignals(True)
        self.cb_server.clear()
        self.cb_server.addItem(tr("Host personalizado...", "Custom host..."), None)
        for s in self._servers:
            self.cb_server.addItem(f"{s.name} ({s.host})", s.id)
        if current_id:
            idx = self.cb_server.findData(current_id)
            if idx >= 0:
                self.cb_server.setCurrentIndex(idx)
        self.cb_server.blockSignals(False)
        for slot in self._slots:
            slot.set_servers(self._servers)

    def target_server(self, conn: ServerConnection, auto_start: bool = True) -> None:
        self.stop_ping()
        if self.btn_parallel_mode.isChecked():
            self.btn_parallel_mode.setChecked(False)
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
        self._dns_name = ""
        self._dns_ip = ""
        self.lbl_dns.setText("DNS: --")
        self._apply_dns_style(False)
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

        self.lbl_dns.setText(tr(f"DNS: resolviendo {host}...", f"DNS: resolving {host}..."))
        self.console.appendPlainText(tr(f">>> Iniciando prueba ICMP hacia {host} ...", f">>> Starting ICMP ping to {host} ..."))
        self._worker = ContinuousPingWorker(host=host, interval_ms=interval_ms, count=count, parent=self)
        self._worker.dns_resolved.connect(self._on_dns_resolved)
        self._worker.sample_ready.connect(self._on_sample)
        self._worker.finished_ping.connect(self._on_finished)
        self._worker.start()

        self.btn_toggle.setText(tr("  Detener", "  Stop"))
        self.btn_toggle.setObjectName("DangerBtn")
        self.btn_toggle.setIcon(svg_icon("stop", "#FCA5A5", 13))
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def stop_ping(self) -> None:
        if self._worker is not None:
            retire_worker(
                self._worker,
                self._worker.sample_ready,
                self._worker.finished_ping,
                self._worker.dns_resolved,
            )
            self._worker = None
        self.stop_all_parallel()
        self._restore_start_button()

    def _on_finished(self) -> None:
        self._restore_start_button()

    def _restore_start_button(self) -> None:
        self.btn_toggle.setText(tr("  Iniciar Ping", "  Start Ping"))
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setIcon(svg_icon("play", Colors.ON_ACCENT, 14))
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def _on_dns_resolved(self, dns_name: str, resolved_ip: str) -> None:
        self._dns_name = dns_name
        self._dns_ip = resolved_ip
        text = _format_dns_badge_text(self.ed_host.text().strip(), dns_name, resolved_ip)
        self.lbl_dns.setText(text)
        self._apply_dns_style(bool(dns_name or resolved_ip))
        if dns_name or resolved_ip:
            self.console.appendPlainText(tr(f">>> {text} (resolución DNS)", f">>> {text} (DNS lookup)"))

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
            ip_sub = f"{self._dns_name} · {sample.ip}" if (self._dns_name and self._dns_name != sample.ip) else f"IP {sample.ip}"
            self.stat_last.set_value(f"{sample.latency_ms:.1f} ms", ip_sub)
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

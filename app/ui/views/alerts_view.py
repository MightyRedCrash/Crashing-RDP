"""Embedded Crashing-Alerts! tool view: WhatsApp spike alerts & scheduled CPU/RAM summaries."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import time
from typing import Optional
import warnings

from PySide6.QtCore import Qt, QThread, QTime, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.core.storage import ConnectionStore
from app.core.thread_utils import retire_worker
from app.services.alerts_engine import (
    AlertConfig,
    ServerAlertWorker,
    ServerTarget,
    WhatsAppLine,
    load_alert_config,
    save_alert_config,
    send_whatsapp_message,
)
from app.services.alerts_metrics_store import (
    MetricsHistoryStore,
    WEEKDAY_NAMES_SHORT,
    build_scheduled_summary_messages,
    compute_summary_window,
    format_next_schedule_hint,
    should_trigger_scheduled_summary,
)
from app.ui.theme import Colors
from app.ui.widgets.flow_layout import WrapFlowLayout

ALERT_EXCL_RED = "#FF1E2D"


class _TestMessageWorker(QThread):
    finished_test = Signal(bool, str)

    def __init__(self, cfg: AlertConfig, single_line: Optional[WhatsAppLine] = None, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.single_line = single_line

    def run(self) -> None:
        msg = (
            "Mensaje automático enviado por Crashing Alerts!\n"
            "Servidor de prueba sobrepasó y las tres alertas por arriba del 90%.\n"
            "Estado actual (prueba): Procesador/CPU 94.2% | Memoria RAM 92.8%"
        )
        ok, detail = send_whatsapp_message(
            self.cfg,
            msg,
            payload_extra={"type": "test"},
            single_line=self.single_line,
        )
        self.finished_test.emit(ok, detail)


class _ExtraLineRow(QFrame):
    """Editable additional WhatsApp recipient row (e.g. boss or secondary on-call)."""

    test_requested = Signal(object)
    remove_requested = Signal(object)

    def __init__(self, line: Optional[WhatsAppLine] = None, index_hint: int = 2, parent=None) -> None:
        super().__init__(parent)
        self._line = line or WhatsAppLine(label=f"Línea {index_hint}")
        lay = WrapFlowLayout(self, margin=7, h_spacing=7, v_spacing=5)

        self.chk_enabled = QCheckBox("Activa")
        self.chk_enabled.setChecked(self._line.enabled)
        lay.addWidget(self.chk_enabled)

        self.ed_label = QLineEdit(self._line.label or f"Línea {index_hint}")
        self.ed_label.setPlaceholderText("Ej: Jefe")
        self.ed_label.setMinimumWidth(85)
        self.ed_label.setMaximumWidth(125)
        lay.addWidget(self.ed_label)

        self.cb_provider = QComboBox()
        self.cb_provider.addItem("CallMeBot", "callmebot")
        self.cb_provider.addItem("Meta Cloud", "meta_cloud")
        self.cb_provider.addItem("Webhook JSON", "webhook")
        self.cb_provider.setCurrentIndex(max(0, self.cb_provider.findData(self._line.provider)))
        self.cb_provider.currentIndexChanged.connect(self._sync_extra_field)
        self.cb_provider.setMinimumWidth(115)
        lay.addWidget(self.cb_provider)

        self.ed_phone = QLineEdit(self._line.phone)
        self.ed_phone.setPlaceholderText("+54911XXXXXXXX")
        self.ed_phone.setMinimumWidth(115)
        self.ed_phone.setMaximumWidth(165)
        lay.addWidget(self.ed_phone)

        self.lbl_secret = QLabel("API Key:")
        lay.addWidget(self.lbl_secret)
        self.ed_key = QLineEdit(self._line.api_key)
        self.ed_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_key.setPlaceholderText("API Key / Token (DPAPI)")
        self.ed_key.setMinimumWidth(125)
        self.ed_key.setMaximumWidth(210)
        lay.addWidget(self.ed_key)

        self.btn_eye = QPushButton("Ver")
        self.btn_eye.setCheckable(True)
        self.btn_eye.setMinimumWidth(42)
        self.btn_eye.setMaximumWidth(52)
        self.btn_eye.toggled.connect(
            lambda ch: self.ed_key.setEchoMode(QLineEdit.EchoMode.Normal if ch else QLineEdit.EchoMode.Password)
        )
        lay.addWidget(self.btn_eye)

        self.lbl_extra = QLabel("Config:")
        self.ed_extra = QLineEdit()
        self.ed_extra.setMinimumWidth(150)
        self.ed_extra.setMaximumWidth(260)
        lay.addWidget(self.lbl_extra)
        lay.addWidget(self.ed_extra)

        self.btn_test_line = QPushButton("Probar")
        self.btn_test_line.setMinimumWidth(68)
        self.btn_test_line.clicked.connect(lambda: self.test_requested.emit(self))
        lay.addWidget(self.btn_test_line)

        self.btn_remove = QPushButton("Quitar")
        self.btn_remove.setMinimumWidth(68)
        self.btn_remove.clicked.connect(lambda: self.remove_requested.emit(self))
        lay.addWidget(self.btn_remove)

        self._sync_extra_field()
        self.refresh_theme()

    def _sync_extra_field(self) -> None:
        prov = str(self.cb_provider.currentData() or "callmebot")
        if prov == "callmebot":
            self.lbl_secret.setText("API Key:")
            self.ed_key.setPlaceholderText("CallMeBot API Key (DPAPI)")
            self.lbl_extra.setVisible(False)
            self.ed_extra.setVisible(False)
        elif prov == "meta_cloud":
            self.lbl_secret.setText("Token:")
            self.ed_key.setPlaceholderText("Meta Cloud Bearer Token")
            self.lbl_extra.setText("Phone ID:")
            self.ed_extra.setText(self._line.meta_phone_id)
            self.ed_extra.setPlaceholderText("123456789012345")
            self.lbl_extra.setVisible(True)
            self.ed_extra.setVisible(True)
        else:
            self.lbl_secret.setText("Bearer:")
            self.ed_key.setPlaceholderText("Token opcional")
            self.lbl_extra.setText("Webhook:")
            self.ed_extra.setText(self._line.webhook_url)
            self.ed_extra.setPlaceholderText("https://tu-servidor/webhook")
            self.lbl_extra.setVisible(True)
            self.ed_extra.setVisible(True)

    def to_line(self) -> WhatsAppLine:
        prov = str(self.cb_provider.currentData() or "callmebot")
        return WhatsAppLine(
            label=self.ed_label.text().strip() or "Línea adicional",
            provider=prov,
            phone=self.ed_phone.text().strip(),
            api_key=self.ed_key.text().strip(),
            meta_phone_id=self.ed_extra.text().strip() if prov == "meta_cloud" else self._line.meta_phone_id,
            webhook_url=self.ed_extra.text().strip() if prov == "webhook" else self._line.webhook_url,
            enabled=self.chk_enabled.isChecked(),
        )

    def refresh_theme(self) -> None:
        self.setStyleSheet(
            f"_ExtraLineRow {{ background-color: {Colors.BG_ELEVATED}; "
            f"border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: 6px; }}"
        )


class _SummarySendWorker(QThread):
    finished_summary = Signal(bool, str, str)

    def __init__(
        self,
        cfg: AlertConfig,
        store: MetricsHistoryStore,
        targets: list[ServerTarget],
        slot_key: str = "",
        now_override: Optional[datetime] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.store = store
        self.targets = targets
        self.slot_key = slot_key
        self.now_override = now_override

    def run(self) -> None:
        try:
            start_dt, end_dt, wd_filter, period_label = compute_summary_window(
                self.cfg.summary_window,
                now=self.now_override,
                measure_days=self.cfg.summary_measure_days,
            )
            srv_ids = [t.id for t in self.targets]
            stats_by_id = self.store.query_summary(
                start_dt,
                end_dt,
                server_ids=srv_ids,
                filter_weekdays=wd_filter,
            )
            messages = build_scheduled_summary_messages(period_label, self.targets, stats_by_id)
            last_detail = ""
            for idx, msg in enumerate(messages):
                if idx > 0:
                    time.sleep(0.35)
                ok, detail = send_whatsapp_message(
                    self.cfg,
                    msg,
                    payload_extra={
                        "type": "scheduled_summary",
                        "period": period_label,
                        "part": idx + 1,
                        "parts": len(messages),
                    },
                )
                last_detail = detail
                if not ok:
                    self.finished_summary.emit(False, detail, self.slot_key)
                    return
            self.finished_summary.emit(
                True,
                f"Resumen ({period_label}) enviado en {len(messages)} mensaje(s): {last_detail}",
                self.slot_key,
            )
        except Exception as exc:
            self.finished_summary.emit(False, f"Error generando resumen: {exc}", self.slot_key)


class AlertsView(QWidget):
    """WhatsApp spike & scheduled summary monitoring panel integrated inside Crashing-RDP."""

    def __init__(self, store: ConnectionStore, data_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._data_dir = Path(data_dir)
        self._cfg = load_alert_config(self._data_dir)
        self._metrics_store = MetricsHistoryStore(self._data_dir / "metrics_history.db")
        self._servers: list[ServerTarget] = []
        self._all_servers: list[ServerTarget] = []
        self._row_by_id: dict[str, int] = {}
        self._workers: dict[str, ServerAlertWorker] = {}
        self._test_worker: Optional[_TestMessageWorker] = None
        self._summary_worker: Optional[_SummarySendWorker] = None
        self._monitoring = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        body_w = QWidget()
        body_w.setStyleSheet("background: transparent;")
        root = QVBoxLayout(body_w)
        root.setContentsMargins(14, 10, 14, 12)
        root.setSpacing(9)

        # --- Header with Crashing-Alerts! (immutable red '!') ---
        hdr = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=4)
        self.lbl_title = QLabel(
            f"Crashing-Alerts<span style='color:{ALERT_EXCL_RED}; font-weight:900;'>!</span>"
        )
        self.lbl_title.setTextFormat(Qt.TextFormat.RichText)
        hdr.addWidget(self.lbl_title)

        from app.core.i18n import tr

        self.lbl_sub = QLabel(
            tr(
                "Alertas WhatsApp por Picos (>5s) y Resúmenes Programados",
                "WhatsApp Spike Alerts (>5s) & Scheduled Summaries",
            )
        )
        self.lbl_sub.setWordWrap(True)
        hdr.addWidget(self.lbl_sub)

        self.lbl_state_badge = QLabel(tr("● Detenido", "● Stopped"))
        hdr.addWidget(self.lbl_state_badge)
        root.addLayout(hdr)

        # --- Card 1: WhatsApp Provider Config ---
        wa_card = QFrame()
        wa_card.setObjectName("Card")
        wl = QVBoxLayout(wa_card)
        wl.setContentsMargins(12, 9, 12, 9)
        wl.setSpacing(8)

        wrow1 = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)
        wrow1.addWidget(QLabel("Proveedor:"))
        self.cb_provider = QComboBox()
        self.cb_provider.addItem("CallMeBot (Gratis · 1 min)", "callmebot")
        self.cb_provider.addItem("WhatsApp Cloud API (Meta)", "meta_cloud")
        self.cb_provider.addItem("Webhook JSON (n8n / Evolution / WAHA)", "webhook")
        self.cb_provider.setCurrentIndex(max(0, self.cb_provider.findData(self._cfg.provider)))
        self.cb_provider.currentIndexChanged.connect(self._sync_provider_fields)
        self.cb_provider.setMinimumWidth(145)
        wrow1.addWidget(self.cb_provider)

        wrow1.addWidget(QLabel("WhatsApp:"))
        self.ed_phone = QLineEdit(self._cfg.phone)
        self.ed_phone.setPlaceholderText("+54911XXXXXXXX")
        self.ed_phone.setMinimumWidth(120)
        self.ed_phone.setMaximumWidth(170)
        wrow1.addWidget(self.ed_phone)

        self.lbl_secret = QLabel("API Key:")
        wrow1.addWidget(self.lbl_secret)
        self.ed_key = QLineEdit(self._cfg.api_key)
        self.ed_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_key.setPlaceholderText("API Key / Token (cifrado DPAPI)")
        self.ed_key.setMinimumWidth(145)
        self.ed_key.setMaximumWidth(260)
        wrow1.addWidget(self.ed_key)

        self.btn_eye = QPushButton("Ver")
        self.btn_eye.setCheckable(True)
        self.btn_eye.setMinimumWidth(46)
        self.btn_eye.setMaximumWidth(56)
        self.btn_eye.toggled.connect(
            lambda ch: self.ed_key.setEchoMode(QLineEdit.EchoMode.Normal if ch else QLineEdit.EchoMode.Password)
        )
        wrow1.addWidget(self.btn_eye)

        self.btn_save = QPushButton(tr("Guardar config", "Save config"))
        self.btn_save.clicked.connect(self._on_save_config)
        wrow1.addWidget(self.btn_save)

        self.btn_test = QPushButton(tr("Enviar prueba a WhatsApp", "Send WhatsApp Test"))
        self.btn_test.setObjectName("PrimaryBtn")
        self.btn_test.clicked.connect(self._on_send_test)
        wrow1.addWidget(self.btn_test)
        wl.addLayout(wrow1)

        wrow2 = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)
        self.lbl_extra = QLabel("Config:")
        self.ed_extra = QLineEdit()
        self.ed_extra.setMinimumWidth(180)
        self.ed_extra.setMaximumWidth(340)
        wrow2.addWidget(self.lbl_extra)
        wrow2.addWidget(self.ed_extra)

        self.lbl_tip = QLabel(
            "Tip CallMeBot: agregá el contacto oficial de CallMeBot y enviale 'I allow callmebot to send me messages'. "
            "Cualquier rechazo exacto aparecerá abajo en el registro."
        )
        self.lbl_tip.setWordWrap(True)
        wrow2.addWidget(self.lbl_tip)
        wl.addLayout(wrow2)

        # Additional WhatsApp lines section (stacked rows below primary line)
        self._lines_divider = QFrame()
        self._lines_divider.setFixedHeight(1)
        wl.addWidget(self._lines_divider)

        extra_hdr = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=4)
        self.lbl_extra_lines = QLabel("Líneas adicionales de aviso (ej. Jefe, Guardia):")
        extra_hdr.addWidget(self.lbl_extra_lines)
        self.btn_add_line = QPushButton("+ Agregar línea")
        self.btn_add_line.setMinimumWidth(120)
        self.btn_add_line.setFixedHeight(26)
        self.btn_add_line.clicked.connect(lambda: self._add_extra_line_row(None))
        extra_hdr.addWidget(self.btn_add_line)
        wl.addLayout(extra_hdr)

        self._extra_lines_host = QWidget()
        self._extra_lines_host.setStyleSheet("background: transparent;")
        self._extra_lines_layout = QVBoxLayout(self._extra_lines_host)
        self._extra_lines_layout.setContentsMargins(0, 0, 0, 0)
        self._extra_lines_layout.setSpacing(6)
        self._extra_line_rows: list[_ExtraLineRow] = []
        wl.addWidget(self._extra_lines_host)
        self._set_extra_lines(self._cfg.extra_lines)

        root.addWidget(wa_card)

        # --- Card 2: Spike Rules Strip ---
        rules_card = QFrame()
        rules_card.setObjectName("Card")
        rl = WrapFlowLayout(rules_card, margin=10, h_spacing=10, v_spacing=6)

        self.chk_cpu = QCheckBox("CPU ≥")
        self.chk_cpu.setChecked(self._cfg.cpu_enabled)
        self.sp_cpu = QSpinBox()
        self.sp_cpu.setRange(10, 100)
        self.sp_cpu.setSuffix("%")
        self.sp_cpu.setValue(self._cfg.cpu_threshold)
        rl.addWidget(self.chk_cpu)
        rl.addWidget(self.sp_cpu)

        self.chk_ram = QCheckBox("Memoria RAM ≥")
        self.chk_ram.setChecked(self._cfg.ram_enabled)
        self.sp_ram = QSpinBox()
        self.sp_ram.setRange(10, 100)
        self.sp_ram.setSuffix("%")
        self.sp_ram.setValue(self._cfg.ram_threshold)
        rl.addWidget(self.chk_ram)
        rl.addWidget(self.sp_ram)

        rl.addWidget(QLabel("Sostenido >"))
        self.sp_dur = QSpinBox()
        self.sp_dur.setRange(1, 600)
        self.sp_dur.setSuffix(" s")
        self.sp_dur.setValue(self._cfg.duration_sec)
        rl.addWidget(self.sp_dur)

        rl.addWidget(QLabel("Muestreo:"))
        self.cb_poll = QComboBox()
        self.cb_poll.addItem("Cada 1 s", 1)
        self.cb_poll.addItem("Cada 2 s", 2)
        self.cb_poll.setCurrentIndex(0 if self._cfg.poll_sec <= 1 else 1)
        rl.addWidget(self.cb_poll)

        rl.addWidget(QLabel("Cooldown:"))
        self.sp_cool = QSpinBox()
        self.sp_cool.setRange(10, 3600)
        self.sp_cool.setSuffix(" s")
        self.sp_cool.setValue(self._cfg.cooldown_sec)
        rl.addWidget(self.sp_cool)

        self.chk_rec = QCheckBox("Avisar recuperación")
        self.chk_rec.setChecked(self._cfg.notify_recovery)
        rl.addWidget(self.chk_rec)

        self.btn_toggle_mon = QPushButton("Iniciar monitoreo")
        self.btn_toggle_mon.setObjectName("PrimaryBtn")
        self.btn_toggle_mon.setMinimumWidth(130)
        self.btn_toggle_mon.setFixedHeight(30)
        self.btn_toggle_mon.clicked.connect(self.toggle_monitoring)
        rl.addWidget(self.btn_toggle_mon)
        root.addWidget(rules_card)

        # --- Card 3: Scheduled Summary Reports ---
        sched_card = QFrame()
        sched_card.setObjectName("Card")
        sl = QVBoxLayout(sched_card)
        sl.setContentsMargins(12, 8, 12, 8)
        sl.setSpacing(6)

        srow1 = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)
        self.chk_sum_enabled = QCheckBox("Resumen programado")
        self.chk_sum_enabled.setChecked(self._cfg.summary_enabled)
        self.chk_sum_enabled.toggled.connect(self._update_schedule_hint)
        srow1.addWidget(self.chk_sum_enabled)

        srow1.addWidget(QLabel("Enviar días:"))
        self._send_day_checks: list[QCheckBox] = []
        send_days_set = set(self._cfg.summary_send_days)
        for idx_d, d_lbl in enumerate(WEEKDAY_NAMES_SHORT):
            cb = QCheckBox(d_lbl)
            cb.setChecked(idx_d in send_days_set)
            cb.toggled.connect(self._update_schedule_hint)
            srow1.addWidget(cb)
            self._send_day_checks.append(cb)

        srow1.addWidget(QLabel("Hora:"))
        self.te_sum_time = QTimeEdit()
        self.te_sum_time.setDisplayFormat("HH:mm")
        try:
            hh_s, mm_s = (self._cfg.summary_time or "09:00").split(":", 1)
            self.te_sum_time.setTime(QTime(int(hh_s), int(mm_s)))
        except Exception:
            self.te_sum_time.setTime(QTime(9, 0))
        self.te_sum_time.setMinimumWidth(68)
        self.te_sum_time.setMaximumWidth(82)
        self.te_sum_time.timeChanged.connect(self._update_schedule_hint)
        srow1.addWidget(self.te_sum_time)

        self.btn_send_summary = QPushButton("Enviar resumen ahora")
        self.btn_send_summary.clicked.connect(self._on_send_summary_now)
        srow1.addWidget(self.btn_send_summary)
        sl.addLayout(srow1)

        srow2 = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)
        srow2.addWidget(QLabel("Medir período:"))
        self.cb_sum_window = QComboBox()
        self.cb_sum_window.addItem("Fin de semana (Sáb y Dom)", "weekend")
        self.cb_sum_window.addItem("Últimas 24 horas", "last_24h")
        self.cb_sum_window.addItem("Últimas 48 horas", "last_48h")
        self.cb_sum_window.addItem("Últimos 7 días", "last_7d")
        self.cb_sum_window.addItem("Semana laboral (Lun a Vie)", "workweek")
        self.cb_sum_window.addItem("Días específicos (últimos 7 días)", "custom_days")
        self.cb_sum_window.setCurrentIndex(max(0, self.cb_sum_window.findData(self._cfg.summary_window)))
        self.cb_sum_window.currentIndexChanged.connect(self._update_schedule_hint)
        srow2.addWidget(self.cb_sum_window)

        self.custom_days_box = QWidget()
        cd_lay = WrapFlowLayout(self.custom_days_box, margin=0, h_spacing=6, v_spacing=4)
        cd_lay.addWidget(QLabel("Días medidos:"))
        self._measure_day_checks: list[QCheckBox] = []
        meas_set = set(self._cfg.summary_measure_days)
        for idx_d, d_lbl in enumerate(WEEKDAY_NAMES_SHORT):
            cb = QCheckBox(d_lbl)
            cb.setChecked(idx_d in meas_set)
            cb.toggled.connect(self._update_schedule_hint)
            cd_lay.addWidget(cb)
            self._measure_day_checks.append(cb)
        srow2.addWidget(self.custom_days_box)

        self.lbl_sum_next = QLabel()
        self.lbl_sum_next.setWordWrap(True)
        srow2.addWidget(self.lbl_sum_next)
        sl.addLayout(srow2)
        root.addWidget(sched_card)

        # --- Server Selection & Live Table ---
        sel_bar = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=4)
        sel_bar.addWidget(QLabel("Servidores a vigilar en paralelo:"))
        btn_all = QPushButton("Marcar todos")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_none = QPushButton("Desmarcar")
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        sel_bar.addWidget(btn_all)
        sel_bar.addWidget(btn_none)
        root.addLayout(sel_bar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Vigilar", "Servidor", "Host / IP", "CPU %", "RAM %", "Pico sostenido", "Estado", "Última alerta"]
        )
        self.table.setMinimumHeight(180)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 62)
        self.table.setColumnWidth(1, 180)
        self.table.setColumnWidth(2, 160)
        self.table.setColumnWidth(3, 75)
        self.table.setColumnWidth(4, 75)
        self.table.setColumnWidth(5, 118)
        self.table.setColumnWidth(6, 155)
        hh.setStretchLastSection(True)
        root.addWidget(self.table, 3)

        # --- Live Event & Delivery Log ---
        root.addWidget(QLabel("Registro en vivo de alertas y envíos a WhatsApp:"))
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(500)
        self.log_box.setMinimumHeight(95)
        self.log_box.setMaximumHeight(160)
        root.addWidget(self.log_box, 1)

        self._scroll.setWidget(body_w)
        outer.addWidget(self._scroll, 1)

        self._sync_provider_fields()
        self._update_schedule_hint()
        self.refresh_theme()

    def reload_config(self) -> None:
        """Reloads persisted AlertConfig (e.g. after profile import) into UI controls."""
        self._cfg = load_alert_config(self._data_dir, allow_legacy_fallback=False)
        self.cb_provider.setCurrentIndex(max(0, self.cb_provider.findData(self._cfg.provider)))
        self.ed_phone.setText(self._cfg.phone)
        self.ed_key.setText(self._cfg.api_key)
        self.chk_cpu.setChecked(self._cfg.cpu_enabled)
        self.sp_cpu.setValue(self._cfg.cpu_threshold)
        self.chk_ram.setChecked(self._cfg.ram_enabled)
        self.sp_ram.setValue(self._cfg.ram_threshold)
        self.sp_dur.setValue(self._cfg.duration_sec)
        self.cb_poll.setCurrentIndex(0 if self._cfg.poll_sec <= 1 else 1)
        self.sp_cool.setValue(self._cfg.cooldown_sec)
        self.chk_rec.setChecked(self._cfg.notify_recovery)
        self.chk_sum_enabled.setChecked(self._cfg.summary_enabled)
        send_set = set(self._cfg.summary_send_days)
        for idx_d, cb in enumerate(self._send_day_checks):
            cb.setChecked(idx_d in send_set)
        try:
            hh_s, mm_s = (self._cfg.summary_time or "09:00").split(":", 1)
            self.te_sum_time.setTime(QTime(int(hh_s), int(mm_s)))
        except Exception:
            self.te_sum_time.setTime(QTime(9, 0))
        self.cb_sum_window.setCurrentIndex(max(0, self.cb_sum_window.findData(self._cfg.summary_window)))
        meas_set = set(self._cfg.summary_measure_days)
        for idx_d, cb in enumerate(self._measure_day_checks):
            cb.setChecked(idx_d in meas_set)
        self._set_extra_lines(self._cfg.extra_lines)
        self._sync_provider_fields()
        self._update_schedule_hint()

    def _set_extra_lines(self, lines: list[WhatsAppLine]) -> None:
        while self._extra_lines_layout.count() > 0:
            item = self._extra_lines_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._extra_line_rows.clear()
        for ln in lines:
            self._add_extra_line_row(ln)

    def _add_extra_line_row(self, line: Optional[WhatsAppLine]) -> None:
        idx_hint = len(self._extra_line_rows) + 2
        row = _ExtraLineRow(line=line, index_hint=idx_hint, parent=self._extra_lines_host)
        row.test_requested.connect(self._on_test_single_line)
        row.remove_requested.connect(self._on_remove_extra_line)
        self._extra_lines_layout.addWidget(row)
        self._extra_line_rows.append(row)

    def _on_remove_extra_line(self, row: object) -> None:
        if isinstance(row, _ExtraLineRow) and row in self._extra_line_rows:
            self._extra_line_rows.remove(row)
            self._extra_lines_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()

    def _on_test_single_line(self, row: object) -> None:
        if not isinstance(row, _ExtraLineRow):
            return
        if self._test_worker is not None and self._test_worker.isRunning():
            return
        self._cfg = self._build_config_from_ui()
        save_alert_config(self._cfg, self._data_dir)
        ln = row.to_line()
        self.btn_test.setEnabled(False)
        row.btn_test_line.setEnabled(False)
        lbl = ln.label.strip() or "Línea adicional"
        self._append_log(f"Enviando mensaje de prueba a WhatsApp ({lbl})...")
        tw = _TestMessageWorker(self._cfg, single_line=ln, parent=self)
        self._test_worker = tw
        tw.finished_test.connect(self._on_test_done)
        tw.start()

        self._sched_timer = QTimer(self)
        self._sched_timer.setInterval(20_000)
        self._sched_timer.timeout.connect(self._check_scheduled_summary)
        self._sched_timer.start()

        self._boot_sched_timer = QTimer(self)
        self._boot_sched_timer.setSingleShot(True)
        self._boot_sched_timer.timeout.connect(self._check_scheduled_summary)
        self._boot_sched_timer.start(4_000)

    def _style_state_badge(self, active_count: int = 0) -> None:
        if self._monitoring:
            self.lbl_state_badge.setText(f"● Monitoreando {active_count} servidor(es)")
            self.lbl_state_badge.setStyleSheet(
                f"background-color: {Colors.ACCENT_SOFT}; color: {Colors.SUCCESS}; "
                f"border: 1px solid {Colors.SUCCESS}; border-radius: 6px; "
                f"padding: 4px 10px; font-size: 11.5px; font-weight: 600;"
            )
        else:
            self.lbl_state_badge.setText("● Detenido")
            self.lbl_state_badge.setStyleSheet(
                f"background-color: {Colors.BG_ELEVATED}; color: {Colors.TEXT_SECONDARY}; "
                f"border: 1px solid {Colors.BORDER_STRONG}; border-radius: 6px; "
                f"padding: 4px 10px; font-size: 11.5px; font-weight: 600;"
            )

    def refresh_language(self) -> None:
        from app.core.i18n import tr

        self.lbl_sub.setText(
            tr(
                "Alertas WhatsApp por Picos (>5s) y Resúmenes Programados",
                "WhatsApp Spike Alerts (>5s) & Scheduled Summaries",
            )
        )
        if hasattr(self, "btn_save"):
            self.btn_save.setText(tr("Guardar config", "Save config"))
        if hasattr(self, "btn_test"):
            self.btn_test.setText(tr("Enviar prueba a WhatsApp", "Send WhatsApp Test"))
        if hasattr(self, "btn_add_line"):
            self.btn_add_line.setText(tr("+ Agregar línea", "+ Add line"))
        if hasattr(self, "btn_send_summary"):
            self.btn_send_summary.setText(tr("Enviar resumen ahora", "Send Summary Now"))
        if hasattr(self, "btn_toggle_mon"):
            running = bool(getattr(self, "_worker", None) and self._worker.isRunning())
            self.btn_toggle_mon.setText(
                tr("Detener monitoreo", "Stop Monitoring")
                if running
                else tr("Iniciar monitoreo", "Start Monitoring")
            )
        if hasattr(self, "lbl_state_badge"):
            running = bool(getattr(self, "_worker", None) and self._worker.isRunning())
            self.lbl_state_badge.setText(
                tr("● Activo", "● Active") if running else tr("● Detenido", "● Stopped")
            )

    def refresh_theme(self) -> None:
        tid = Colors.CURRENT_THEME
        if tid == "matrix":
            title_css = f"font-family: {Colors.FONT_FAMILY}; font-size: 16px; font-weight: 700; letter-spacing: 0.7px; color: {Colors.TEXT_PRIMARY};"
        elif tid == "vapewave":
            title_css = f"font-family: {Colors.FONT_FAMILY}; font-size: 16.5px; font-weight: 700; font-style: italic; letter-spacing: 0.8px; color: {Colors.CYAN};"
        elif tid == "black_mesa":
            title_css = f"font-family: {Colors.FONT_FAMILY}; font-size: 16.5px; font-weight: 700; letter-spacing: 0.8px; color: {Colors.ACCENT_BORDER};"
        elif tid == "older_brother":
            title_css = f"font-family: {Colors.FONT_FAMILY}; font-size: 16px; font-weight: 700; color: {Colors.ACCENT_BORDER};"
        elif tid == "frost_throne":
            title_css = f"font-family: {Colors.FONT_FAMILY}; font-size: 16.5px; font-weight: 700; letter-spacing: 0.9px; color: {Colors.PILL_TEXT};"
        else:
            title_css = f"font-family: {Colors.FONT_FAMILY}; font-size: 16px; font-weight: 700; color: {Colors.TEXT_PRIMARY};"
        self.lbl_title.setStyleSheet(title_css)
        self.lbl_sub.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_tip.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_sum_next.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY};")
        self.log_box.setStyleSheet(
            f"font-family: Consolas, 'Cascadia Mono', monospace; font-size: 11.5px; color: {Colors.TEXT_PRIMARY};"
        )
        self._lines_divider.setStyleSheet(f"background-color: {Colors.BORDER_SUBTLE};")
        self.lbl_extra_lines.setStyleSheet(f"font-size: 11.5px; font-weight: 600; color: {Colors.TEXT_SECONDARY};")
        for row in self._extra_line_rows:
            row.refresh_theme()
        self._style_state_badge(len(self._workers))

    def _sync_provider_fields(self) -> None:
        prov = str(self.cb_provider.currentData() or "callmebot")
        if prov == "callmebot":
            self.lbl_secret.setText("API Key:")
            self.ed_key.setPlaceholderText("CallMeBot API Key (cifrada DPAPI)")
            self.lbl_extra.setVisible(False)
            self.ed_extra.setVisible(False)
            self.lbl_tip.setVisible(True)
        elif prov == "meta_cloud":
            self.lbl_secret.setText("Access Token:")
            self.ed_key.setPlaceholderText("Meta Cloud API Bearer Token")
            self.lbl_extra.setText("Phone Number ID:")
            self.ed_extra.setText(self._cfg.meta_phone_id)
            self.ed_extra.setPlaceholderText("Ej: 123456789012345")
            self.lbl_extra.setVisible(True)
            self.ed_extra.setVisible(True)
            self.lbl_tip.setVisible(False)
        else:
            self.lbl_secret.setText("Bearer (opcional):")
            self.ed_key.setPlaceholderText("Token opcional para Authorization header")
            self.lbl_extra.setText("Webhook URL:")
            self.ed_extra.setText(self._cfg.webhook_url)
            self.ed_extra.setPlaceholderText("https://tu-servidor/webhook/whatsapp")
            self.lbl_extra.setVisible(True)
            self.ed_extra.setVisible(True)
            self.lbl_tip.setVisible(False)

    def _selected_send_days(self) -> list[int]:
        return [i for i, cb in enumerate(self._send_day_checks) if cb.isChecked()]

    def _selected_measure_days(self) -> list[int]:
        return [i for i, cb in enumerate(self._measure_day_checks) if cb.isChecked()]

    def _update_schedule_hint(self) -> None:
        win_kind = str(self.cb_sum_window.currentData() or "weekend")
        self.custom_days_box.setVisible(win_kind == "custom_days")
        hint = format_next_schedule_hint(
            self.chk_sum_enabled.isChecked(),
            self._selected_send_days(),
            self.te_sum_time.time().toString("HH:mm"),
            win_kind,
            self._selected_measure_days(),
        )
        self.lbl_sum_next.setText(hint)

    def set_servers(self, connections: list[ServerConnection]) -> None:
        prev_checked = {s.id for s in self._checked_servers()} if self.table.rowCount() > 0 else set(self._cfg.selected_server_ids)
        targets: list[ServerTarget] = []
        for conn in connections:
            host = (conn.host or "").strip()
            if not host:
                continue
            pwd = (conn.password or "") if getattr(conn, "remember_credentials", True) else ""
            targets.append(
                ServerTarget(
                    id=conn.id,
                    name=conn.name or host,
                    host=host,
                    username=conn.username or "",
                    domain=conn.domain or "",
                    password=pwd,
                )
            )
        self._servers = targets
        local_srv = ServerTarget(id="__local__", name="Equipo Local (esta PC)", host="localhost")
        self._all_servers = [*self._servers, local_srv]

        self.table.setRowCount(0)
        self._row_by_id.clear()
        for srv in self._all_servers:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self._row_by_id[srv.id] = row

            it_chk = QTableWidgetItem()
            it_chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            checked = srv.id in prev_checked if prev_checked else (srv.id != "__local__")
            it_chk.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            it_chk.setData(Qt.ItemDataRole.UserRole, srv)
            self.table.setItem(row, 0, it_chk)

            self.table.setItem(row, 1, QTableWidgetItem(srv.name))
            self.table.setItem(row, 2, QTableWidgetItem(srv.host))
            for col, txt in ((3, "--"), (4, "--"), (5, "--"), (6, "En espera"), (7, "Nunca")):
                it = QTableWidgetItem(txt)
                if col in (3, 4, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, it)

    def _set_all_checked(self, checked: bool) -> None:
        st = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it is not None:
                it.setCheckState(st)

    def _checked_servers(self) -> list[ServerTarget]:
        out: list[ServerTarget] = []
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it is not None and it.checkState() == Qt.CheckState.Checked:
                srv = it.data(Qt.ItemDataRole.UserRole)
                if isinstance(srv, ServerTarget):
                    out.append(srv)
        return out

    def _build_config_from_ui(self) -> AlertConfig:
        prov = str(self.cb_provider.currentData() or "callmebot")
        meta_id = self.ed_extra.text().strip() if prov == "meta_cloud" else self._cfg.meta_phone_id
        wh_url = self.ed_extra.text().strip() if prov == "webhook" else self._cfg.webhook_url
        return AlertConfig(
            provider=prov,
            phone=self.ed_phone.text().strip(),
            api_key=self.ed_key.text().strip(),
            meta_phone_id=meta_id,
            webhook_url=wh_url,
            extra_lines=[row.to_line() for row in self._extra_line_rows],
            cpu_enabled=self.chk_cpu.isChecked(),
            cpu_threshold=self.sp_cpu.value(),
            ram_enabled=self.chk_ram.isChecked(),
            ram_threshold=self.sp_ram.value(),
            duration_sec=self.sp_dur.value(),
            poll_sec=int(self.cb_poll.currentData() or 1),
            cooldown_sec=self.sp_cool.value(),
            notify_recovery=self.chk_rec.isChecked(),
            selected_server_ids=[s.id for s in self._checked_servers()],
            theme=Colors.CURRENT_THEME,
            accent=Colors.CURRENT_ACCENT,
            summary_enabled=self.chk_sum_enabled.isChecked(),
            summary_send_days=self._selected_send_days(),
            summary_time=self.te_sum_time.time().toString("HH:mm"),
            summary_window=str(self.cb_sum_window.currentData() or "weekend"),
            summary_measure_days=self._selected_measure_days(),
            summary_last_sent_slot=self._cfg.summary_last_sent_slot,
        )

    def _append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_box.appendPlainText(f"[{ts}] {msg}")

    def _on_save_config(self) -> None:
        self._cfg = self._build_config_from_ui()
        if save_alert_config(self._cfg, self._data_dir):
            self._append_log("Configuración guardada (clave/token cifrado con Windows DPAPI).")
        else:
            self._append_log("[ERROR] No se pudo guardar alerts_config.json.")

    def _on_send_test(self) -> None:
        self._cfg = self._build_config_from_ui()
        save_alert_config(self._cfg, self._data_dir)
        self.btn_test.setEnabled(False)
        self.btn_test.setText("Enviando...")
        self._append_log("Enviando mensaje de prueba a WhatsApp...")

        tw = _TestMessageWorker(self._cfg, parent=self)
        self._test_worker = tw
        tw.finished_test.connect(self._on_test_done)
        tw.start()

    def _on_test_done(self, ok: bool, detail: str) -> None:
        self.btn_test.setEnabled(True)
        self.btn_test.setText("Enviar prueba a WhatsApp")
        for row in self._extra_line_rows:
            row.btn_test_line.setEnabled(True)
        self._append_log(f"{'PRUEBA OK' if ok else 'PRUEBA FALLO'}: {detail}")

    def _start_summary_dispatch(self, slot_key: str = "") -> None:
        if self._summary_worker is not None and self._summary_worker.isRunning():
            return
        self._cfg = self._build_config_from_ui()
        save_alert_config(self._cfg, self._data_dir)
        targets = self._checked_servers() or list(self._all_servers)
        self.btn_send_summary.setEnabled(False)
        self.btn_send_summary.setText("Enviando resumen...")
        prefix = f"Envío programado ({slot_key})" if slot_key else "Envío manual"
        self._append_log(f"{prefix}: preparando resumen de CPU/RAM para {len(targets)} servidor(es)...")
        sw = _SummarySendWorker(self._cfg, self._metrics_store, targets, slot_key=slot_key, parent=self)
        self._summary_worker = sw
        sw.finished_summary.connect(self._on_summary_done)
        sw.start()

    def _on_send_summary_now(self) -> None:
        self._start_summary_dispatch(slot_key="")

    def _check_scheduled_summary(self) -> None:
        if not self.chk_sum_enabled.isChecked():
            return
        if self._summary_worker is not None and self._summary_worker.isRunning():
            return
        due, slot_key = should_trigger_scheduled_summary(
            self.chk_sum_enabled.isChecked(),
            self._selected_send_days(),
            self.te_sum_time.time().toString("HH:mm"),
            self._cfg.summary_last_sent_slot,
        )
        if due:
            self._start_summary_dispatch(slot_key=slot_key)

    def _on_summary_done(self, ok: bool, detail: str, slot_key: str) -> None:
        self.btn_send_summary.setEnabled(True)
        self.btn_send_summary.setText("Enviar resumen ahora")
        if ok and slot_key:
            self._cfg.summary_last_sent_slot = slot_key
            save_alert_config(self._cfg, self._data_dir)
        self._append_log(f"{'RESUMEN OK' if ok else 'RESUMEN FALLO'}: {detail}")

    def toggle_monitoring(self) -> None:
        if self._monitoring:
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def start_monitoring(self) -> None:
        targets = self._checked_servers()
        if not targets:
            self._append_log("Marcá al menos un servidor en la tabla para iniciar el monitoreo.")
            return
        self.stop_monitoring()
        self._cfg = self._build_config_from_ui()
        save_alert_config(self._cfg, self._data_dir)
        self._monitoring = True

        self.btn_toggle_mon.setText("Detener monitoreo")
        self.btn_toggle_mon.setObjectName("DangerBtn")
        self.btn_toggle_mon.style().unpolish(self.btn_toggle_mon)
        self.btn_toggle_mon.style().polish(self.btn_toggle_mon)

        for srv in targets:
            worker = ServerAlertWorker(srv, self._cfg, metrics_store=self._metrics_store, parent=self)
            worker.sample_ready.connect(self._on_sample)
            worker.alert_event.connect(self._on_alert_event)
            self._workers[srv.id] = worker
            worker.start()

        self._style_state_badge(len(targets))
        self._append_log(
            f"Monitoreo iniciado sobre {len(targets)} servidor(es) · "
            f"CPU≥{self._cfg.cpu_threshold}% / RAM≥{self._cfg.ram_threshold}% por >{self._cfg.duration_sec}s."
        )

    def stop_monitoring(self) -> None:
        self._monitoring = False
        for _sid, wk in list(self._workers.items()):
            retire_worker(wk, wk.sample_ready, wk.alert_event)
        self._workers.clear()

        self.btn_toggle_mon.setText("Iniciar monitoreo")
        self.btn_toggle_mon.setObjectName("PrimaryBtn")
        self.btn_toggle_mon.style().unpolish(self.btn_toggle_mon)
        self.btn_toggle_mon.style().polish(self.btn_toggle_mon)
        self._style_state_badge(0)

    def _on_sample(
        self,
        server_id: str,
        cpu_pct: float,
        ram_pct: float,
        cpu_el: float,
        ram_el: float,
        status_text: str,
    ) -> None:
        row = self._row_by_id.get(server_id)
        if row is None or not (0 <= row < self.table.rowCount()):
            return
        if cpu_pct < 0:
            self.table.item(row, 3).setText("--")
            self.table.item(row, 4).setText("--")
            self.table.item(row, 5).setText("--")
            it_st = self.table.item(row, 6)
            it_st.setText(status_text)
            it_st.setForeground(QColor(Colors.DANGER))
            return

        it_cpu = self.table.item(row, 3)
        it_ram = self.table.item(row, 4)
        it_dur = self.table.item(row, 5)
        it_st = self.table.item(row, 6)

        it_cpu.setText(f"{cpu_pct:.1f}%")
        it_ram.setText(f"{ram_pct:.1f}%")
        it_cpu.setForeground(
            QColor(Colors.DANGER if (self._cfg.cpu_enabled and cpu_pct >= self._cfg.cpu_threshold) else Colors.TEXT_PRIMARY)
        )
        it_ram.setForeground(
            QColor(Colors.DANGER if (self._cfg.ram_enabled and ram_pct >= self._cfg.ram_threshold) else Colors.TEXT_PRIMARY)
        )

        max_el = max(cpu_el, ram_el)
        it_dur.setText(f"{max_el:.1f}s / {self._cfg.duration_sec}s" if max_el > 0 else "0.0s")
        it_st.setText(status_text)
        if "ALERTA" in status_text:
            it_st.setForeground(QColor(Colors.DANGER))
        elif "Pico" in status_text:
            it_st.setForeground(QColor(Colors.WARNING))
        else:
            it_st.setForeground(QColor(Colors.SUCCESS))

    def _on_alert_event(self, server_id: str, level: str, message: str) -> None:
        self._append_log(message)
        if level == "alert":
            row = self._row_by_id.get(server_id)
            if row is not None and 0 <= row < self.table.rowCount():
                self.table.item(row, 7).setText(datetime.now().strftime("%H:%M:%S"))

    def shutdown(self) -> None:
        for tmr_attr in ("_boot_sched_timer", "_sched_timer"):
            tmr = getattr(self, tmr_attr, None)
            if tmr is not None:
                tmr.stop()
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        tmr.timeout.disconnect()
                    except Exception:
                        pass
        self.stop_monitoring()
        if self._test_worker is not None:
            retire_worker(self._test_worker, self._test_worker.finished_test)
            self._test_worker = None
        if self._summary_worker is not None:
            retire_worker(self._summary_worker, self._summary_worker.finished_summary)
            self._summary_worker = None
        if hasattr(self, "_metrics_store") and self._metrics_store is not None:
            self._metrics_store.close()

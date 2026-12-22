"""Compact themed dialog to send Task-Manager-style pop-up messages to RDP users."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.core.models import ServerConnection
from app.core.thread_utils import retire_worker
from app.services.rdp_user_message import (
    ListRdpSessionsWorker,
    RdpUserSession,
    SendRdpMessageWorker,
)
from app.ui.theme import Colors, svg_icon


class SendUserMessageDialog(QDialog):
    """Minimal dialog: pick connected user, enter title & message, click Enviar."""

    def __init__(self, conn: ServerConnection, on_open_remote_taskmgr=None, parent=None) -> None:
        super().__init__(parent)
        self.conn = conn
        self._on_open_remote_taskmgr = on_open_remote_taskmgr
        self._sessions: list[RdpUserSession] = []
        self._list_worker: Optional[ListRdpSessionsWorker] = None
        self._send_worker: Optional[SendRdpMessageWorker] = None

        self.setWindowTitle("Enviar mensaje a usuario")
        self.setMinimumWidth(440)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(svg_icon("message", Colors.CYAN, 20).pixmap(20, 20))
        hdr.addWidget(icon_lbl)

        title_lbl = QLabel(f"Enviar mensaje · {conn.name or conn.host}")
        title_lbl.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        hdr.addWidget(title_lbl, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("IconBtn")
        self.btn_refresh.setFixedSize(28, 28)
        self.btn_refresh.setIcon(svg_icon("refresh", Colors.CYAN, 14))
        self.btn_refresh.setToolTip("Actualizar lista de usuarios conectados")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.refresh_sessions)
        hdr.addWidget(self.btn_refresh)
        root.addLayout(hdr)

        # Minimal 3-field form
        form = QFormLayout()
        form.setSpacing(10)

        self.cb_user = QComboBox()
        self.cb_user.setEditable(False)
        self.cb_user.setMaxVisibleItems(18)
        self.cb_user.setMinimumWidth(280)
        self.cb_user.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cb_user.setStyleSheet(
            f"QComboBox {{ background-color: {Colors.BG_ELEVATED}; color: {Colors.TEXT_PRIMARY}; "
            f"border: 1px solid {Colors.BORDER}; border-radius: 8px; padding: 6px 28px 6px 10px; "
            f"font-size: 12.5px; }}"
            f"QComboBox:hover {{ border-color: {Colors.CYAN}; }}"
            f"QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; "
            f"width: 26px; border-left: 1px solid {Colors.BORDER}; }}"
            f"QComboBox QAbstractItemView {{ background-color: {Colors.BG_SURFACE}; color: {Colors.TEXT_PRIMARY}; "
            f"border: 1px solid {Colors.BORDER}; selection-background-color: {Colors.ACCENT_SOFT}; "
            f"selection-color: {Colors.TEXT_PRIMARY}; outline: none; padding: 4px; }}"
            f"QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 22px; }}"
        )
        self.cb_user.currentIndexChanged.connect(self._on_user_selection_changed)
        form.addRow("Usuario:", self.cb_user)

        self.ed_manual_user = QLineEdit()
        self.ed_manual_user.setPlaceholderText("Ej: jperez, DOMINIO\\jperez o * para todos")
        self.ed_manual_user.setVisible(False)
        form.addRow("Manual:", self.ed_manual_user)

        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("Ej: Aviso de mantenimiento")
        form.addRow("Título:", self.ed_title)

        self.ed_message = QPlainTextEdit()
        self.ed_message.setPlaceholderText("Escribí el mensaje para el usuario...")
        self.ed_message.setMinimumHeight(110)
        self.ed_message.setMaximumHeight(160)
        self.ed_message.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {Colors.BG_CONSOLE}; color: {Colors.TEXT_PRIMARY}; "
            f"border: 1px solid {Colors.BORDER}; border-radius: 8px; padding: 8px; font-size: 12.5px; }}"
        )
        form.addRow("Mensaje:", self.ed_message)
        root.addLayout(form)

        self.lbl_status = QLabel("Consultando usuarios conectados...")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        root.addWidget(self.lbl_status)

        # Footer buttons
        btns = QHBoxLayout()
        if callable(self._on_open_remote_taskmgr):
            self.btn_remote_taskmgr = QPushButton("  Abrir en servidor (TaskMgr)")
            self.btn_remote_taskmgr.setIcon(svg_icon("external", Colors.CYAN, 13))
            self.btn_remote_taskmgr.setToolTip(
                "Abre el Administrador de tareas directamente dentro de la sesión RDP (Ctrl+Shift+Esc) "
                "para ir a Usuarios → Enviar mensaje"
            )
            self.btn_remote_taskmgr.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_remote_taskmgr.clicked.connect(self._on_open_taskmgr_clicked)
            btns.addWidget(self.btn_remote_taskmgr)
        btns.addStretch(1)
        self.btn_close = QPushButton("Cerrar")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.reject)
        btns.addWidget(self.btn_close)

        self.btn_send = QPushButton("  Enviar")
        self.btn_send.setObjectName("PrimaryBtn")
        self.btn_send.setIcon(svg_icon("message", Colors.ON_ACCENT, 14))
        self.btn_send.setDefault(True)
        self.btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send.clicked.connect(self._on_send_clicked)
        btns.addWidget(self.btn_send)
        root.addLayout(btns)

        self._populate_sessions([], "")
        self.refresh_sessions()

    def refresh_sessions(self) -> None:
        if self._list_worker is not None:
            retire_worker(
                self._list_worker,
                self._list_worker.sessions_ready,
                self._list_worker.sessions_error,
            )
            self._list_worker = None
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.lbl_status.setText(f"Consultando usuarios conectados en {self.conn.host}...")
        wk = ListRdpSessionsWorker(self.conn, parent=self)
        self._list_worker = wk
        wk.sessions_ready.connect(self._on_sessions_ready)
        wk.sessions_error.connect(self._on_sessions_error)
        wk.start()

    def _on_user_selection_changed(self, _index: int) -> None:
        data = self.cb_user.currentData()
        is_manual = isinstance(data, tuple) and len(data) == 3 and data[0] == "manual"
        self.ed_manual_user.setVisible(is_manual)
        if is_manual:
            self.ed_manual_user.setFocus()

    def _populate_sessions(self, sessions: list[RdpUserSession], source: str) -> None:
        self._sessions = list(sessions)
        prev_manual = self.ed_manual_user.text().strip()
        self.cb_user.blockSignals(True)
        self.cb_user.clear()
        for s in self._sessions:
            self.cb_user.addItem(s.display_label, ("single", [s.session_id], s.username))
        self.cb_user.addItem("* Todos los usuarios conectados", ("all", [s.session_id for s in self._sessions], "*"))
        self.cb_user.addItem("Escribir usuario manualmente...", ("manual", [], ""))
        if self._sessions:
            self.cb_user.setCurrentIndex(0)
            self.ed_manual_user.setVisible(False)
        else:
            # No active sessions listed: default to manual input when source resolved
            manual_idx = self.cb_user.count() - 1
            self.cb_user.setCurrentIndex(manual_idx if source else 0)
            self.ed_manual_user.setVisible(bool(source))
            if prev_manual:
                self.ed_manual_user.setText(prev_manual)
        self.cb_user.blockSignals(False)

        if source:
            if self._sessions:
                self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.SUCCESS};")
                self.lbl_status.setText(f"{len(self._sessions)} usuario(s) conectado(s) · {source}")
            else:
                self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.WARNING};")
                self.lbl_status.setText("No se detectaron sesiones activas; podés escribir el usuario manualmente.")

    def _on_sessions_ready(self, sessions: list, source: str) -> None:
        self._populate_sessions(list(sessions), source)

    def _on_open_taskmgr_clicked(self) -> None:
        cb = self._on_open_remote_taskmgr
        self.reject()
        if callable(cb):
            cb()

    def _on_sessions_error(self, err: str) -> None:
        self._populate_sessions([], "")
        manual_idx = self.cb_user.count() - 1
        if manual_idx >= 0:
            self.cb_user.setCurrentIndex(manual_idx)
        self.ed_manual_user.setVisible(True)
        short = (err or "Error").splitlines()[0][:120]
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.WARNING};")
        self.lbl_status.setText(
            f"No se pudo listar automáticamente ({short}). Podés escribir el usuario igual o usar "
            "'Abrir en servidor (TaskMgr)' para enviarlo directo en el servidor."
        )

    def _resolve_target(self) -> tuple[list[int], str]:
        data = self.cb_user.currentData()
        if isinstance(data, tuple) and len(data) == 3:
            mode, sids, uname = data
            if mode in ("single", "all"):
                return list(sids), str(uname)
            # Manual mode
            cur_txt = self.ed_manual_user.text().strip()
            if not cur_txt or cur_txt == "*":
                return ([s.session_id for s in self._sessions], "*")
            low = cur_txt.split("\\")[-1].lower()
            matched = [
                s.session_id for s in self._sessions
                if s.username.lower() == low or s.full_user.lower() == cur_txt.lower()
            ]
            return (matched, cur_txt)
        return ([s.session_id for s in self._sessions], "*")

    def _on_send_clicked(self) -> None:
        msg = self.ed_message.toPlainText().strip()
        if not msg:
            self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.DANGER};")
            self.lbl_status.setText("Escribí el mensaje antes de enviar.")
            self.ed_message.setFocus()
            return
        title = self.ed_title.text().strip() or "Mensaje del Administrador"
        session_ids, target_user = self._resolve_target()

        self.btn_send.setEnabled(False)
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")
        self.lbl_status.setText("Enviando mensaje...")

        if self._send_worker is not None:
            retire_worker(self._send_worker, self._send_worker.send_done)
            self._send_worker = None
        wk = SendRdpMessageWorker(
            conn=self.conn,
            session_ids=session_ids,
            target_username=target_user,
            title=title,
            message=msg,
            parent=self,
        )
        self._send_worker = wk
        wk.send_done.connect(self._on_send_done)
        wk.start()

    def _on_send_done(self, ok: bool, detail: str) -> None:
        self.btn_send.setEnabled(True)
        if ok:
            self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.SUCCESS};")
            self.lbl_status.setText(detail)
            self.ed_message.clear()
        else:
            self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.DANGER};")
            self.lbl_status.setText(detail)

    def closeEvent(self, event) -> None:
        if self._list_worker is not None:
            retire_worker(
                self._list_worker,
                self._list_worker.sessions_ready,
                self._list_worker.sessions_error,
            )
            self._list_worker = None
        if self._send_worker is not None:
            retire_worker(self._send_worker, self._send_worker.send_done)
            self._send_worker = None
        super().closeEvent(event)

    def reject(self) -> None:
        if self._list_worker is not None:
            retire_worker(
                self._list_worker,
                self._list_worker.sessions_ready,
                self._list_worker.sessions_error,
            )
            self._list_worker = None
        if self._send_worker is not None:
            retire_worker(self._send_worker, self._send_worker.send_done)
            self._send_worker = None
        super().reject()

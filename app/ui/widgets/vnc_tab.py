"""In-app VNC (RFB) tab with Smart Sizing, Clipboard Sync, Thumbnail Capture & Shared Notepad."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.core.storage import ConnectionStore
from app.services.vnc_client import VncClient, qt_key_to_keysym
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.shared_notes_panel import SharedNotesPanel


class _VncPasswordDialog(QDialog):
    """Prompt for VNC password when authentication fails or is missing."""

    def __init__(self, conn: ServerConnection, reason: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Clave VNC · {conn.name or conn.host}")
        self.setMinimumWidth(400)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)

        lbl = QLabel(reason or "Ingresá la clave de acceso VNC.")
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {Colors.TEXT_SECONDARY}; font-size: 12.5px;")
        lay.addWidget(lbl)

        form = QFormLayout()
        form.setSpacing(8)
        self.ed_pass = QLineEdit(conn.password)
        self.ed_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pass.setPlaceholderText("Clave VNC")
        form.addRow("Clave:", self.ed_pass)
        lay.addLayout(form)

        self.chk_save = QCheckBox("Guardar clave en la conexión")
        self.chk_save.setChecked(True)
        lay.addWidget(self.chk_save)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("Conectar")
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)
        self.ed_pass.setFocus()


class _VncCanvas(QWidget):
    """Interactive VNC framebuffer surface with Smart Sizing and mouse/keyboard forwarding."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._client: Optional[VncClient] = None
        self._cached_image: Optional[QImage] = None
        self._frame_dirty: bool = False
        self._smart_sizing: bool = True
        self._btn_mask: int = 0
        self._target_rect: QRect = QRect()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_client(self, client: Optional[VncClient]) -> None:
        self._client = client
        self._cached_image = None
        self._frame_dirty = client is not None
        self.update()

    def on_frame_updated(self) -> None:
        self._frame_dirty = True
        self.update()

    def set_smart_sizing(self, enabled: bool) -> None:
        self._smart_sizing = enabled
        self.update()

    def _compute_target_rect(self, img_w: int, img_h: int) -> QRect:
        if img_w <= 0 or img_h <= 0 or self.width() <= 0 or self.height() <= 0:
            return QRect()
        if not self._smart_sizing:
            x = max(0, (self.width() - img_w) // 2)
            y = max(0, (self.height() - img_h) // 2)
            return QRect(x, y, img_w, img_h)
        scale = min(self.width() / img_w, self.height() / img_h)
        dw = max(1, int(img_w * scale))
        dh = max(1, int(img_h * scale))
        x = (self.width() - dw) // 2
        y = (self.height() - dh) // 2
        return QRect(x, y, dw, dh)

    def _map_to_remote(self, pos: QPoint) -> tuple[int, int]:
        if self._client is None or self._client.width <= 0 or self._client.height <= 0:
            return 0, 0
        r = self._target_rect
        if r.isEmpty():
            return 0, 0
        rx = int((pos.x() - r.x()) * self._client.width / max(1, r.width()))
        ry = int((pos.y() - r.y()) * self._client.height / max(1, r.height()))
        rx = max(0, min(self._client.width - 1, rx))
        ry = max(0, min(self._client.height - 1, ry))
        return rx, ry

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(Colors.BG_BASE))
        if self._client is not None:
            if self._frame_dirty or self._cached_image is None:
                snap = self._client.snapshot_image()
                if snap is not None and not snap.isNull():
                    self._cached_image = snap
                self._frame_dirty = False
            img = self._cached_image
            if img is not None and not img.isNull():
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self._smart_sizing)
                self._target_rect = self._compute_target_rect(img.width(), img.height())
                p.drawImage(self._target_rect, img)
        p.end()

    def event(self, ev: QEvent) -> bool:
        # Forward Tab / Shift+Tab to the remote VNC session instead of moving Qt focus
        if ev.type() == QEvent.Type.KeyPress and self._client is not None:
            if ev.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                ks = 0xFE20 if ev.key() == Qt.Key.Key_Backtab else 0xFF09
                self._client.send_key_event(ks, True)
                return True
        if ev.type() == QEvent.Type.KeyRelease and self._client is not None:
            if ev.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                ks = 0xFE20 if ev.key() == Qt.Key.Key_Backtab else 0xFF09
                self._client.send_key_event(ks, False)
                return True
        return super().event(ev)

    def keyPressEvent(self, event) -> None:
        if self._client is not None:
            ks = qt_key_to_keysym(event.key(), event.text())
            if ks is not None:
                self._client.send_key_event(ks, True)
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if self._client is not None:
            ks = qt_key_to_keysym(event.key(), event.text())
            if ks is not None:
                self._client.send_key_event(ks, False)
                event.accept()
                return
        super().keyReleaseEvent(event)

    @staticmethod
    def _qt_buttons_to_mask(buttons: Qt.MouseButton) -> int:
        mask = 0
        if buttons & Qt.MouseButton.LeftButton:
            mask |= 1
        if buttons & Qt.MouseButton.MiddleButton:
            mask |= 2
        if buttons & Qt.MouseButton.RightButton:
            mask |= 4
        return mask

    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self._client is not None:
            self._btn_mask = self._qt_buttons_to_mask(event.buttons())
            rx, ry = self._map_to_remote(event.position().toPoint())
            self._client.send_pointer_event(rx, ry, self._btn_mask)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._client is not None:
            self._btn_mask = self._qt_buttons_to_mask(event.buttons())
            rx, ry = self._map_to_remote(event.position().toPoint())
            self._client.send_pointer_event(rx, ry, self._btn_mask)
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._client is not None:
            self._btn_mask = self._qt_buttons_to_mask(event.buttons())
            rx, ry = self._map_to_remote(event.position().toPoint())
            self._client.send_pointer_event(rx, ry, self._btn_mask)
        super().mouseMoveEvent(event)

    def wheelEvent(self, event) -> None:
        if self._client is not None:
            delta = event.angleDelta().y()
            rx, ry = self._map_to_remote(event.position().toPoint())
            bit = 8 if delta > 0 else 16
            self._client.send_pointer_event(rx, ry, self._btn_mask | bit)
            self._client.send_pointer_event(rx, ry, self._btn_mask)
        super().wheelEvent(event)


class EmbeddedVncTab(QWidget):
    """In-app VNC tab with native Qt RFB rendering and shared notepad drawer."""

    thumbnail_captured = Signal(str)
    ping_requested = Signal(str)
    ports_requested = Signal(str)
    monitor_requested = Signal(str)
    search_requested = Signal(str)
    credentials_updated = Signal(str)
    rename_requested = Signal(str)
    session_closed = Signal(str)

    def __init__(self, conn: ServerConnection, store: ConnectionStore, parent=None) -> None:
        super().__init__(parent)
        self.conn = conn
        self.store = store
        self._client: Optional[VncClient] = None
        self._connected = False
        self._shutting_down = False
        self._last_clip_text = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 34px session strip matching EmbeddedRdpTab
        self._session_bar = QFrame()
        self._session_bar.setFixedHeight(34)
        bl = QHBoxLayout(self._session_bar)
        bl.setContentsMargins(12, 0, 8, 0)
        bl.setSpacing(7)

        self.lbl_dot = QLabel("●")
        self.lbl_dot.setStyleSheet(f"color: {Colors.WARNING}; font-size: 11px;")
        bl.addWidget(self.lbl_dot)

        self.lbl_proto = QLabel("VNC")
        self.lbl_proto.setStyleSheet(
            "background-color: rgba(168, 85, 247, 0.22); color: #D8B4FE; "
            "border: 1px solid rgba(168, 85, 247, 0.50); border-radius: 4px; "
            "padding: 1px 6px; font-size: 10px; font-weight: 700;"
        )
        bl.addWidget(self.lbl_proto)

        self.lbl_status = QLabel(f"{conn.display_address} · Conectando VNC...")
        self.lbl_status.setObjectName("Mono")
        bl.addWidget(self.lbl_status, 1)

        self.btn_fit = QPushButton(" Ajustar")
        self.btn_fit.setCheckable(True)
        self.btn_fit.setChecked(conn.smart_sizing)
        self.btn_fit.setFixedHeight(24)
        self.btn_fit.setToolTip("Ajustar pantalla VNC a la ventana (Smart Sizing)")
        self.btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fit.toggled.connect(self._on_toggle_fit)
        bl.addWidget(self.btn_fit)

        self.btn_cad = QPushButton("Ctrl+Alt+Del")
        self.btn_cad.setFixedHeight(24)
        self.btn_cad.setToolTip("Enviar Ctrl+Alt+Del al equipo remoto")
        self.btn_cad.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cad.clicked.connect(self._send_cad)
        bl.addWidget(self.btn_cad)

        self.btn_notes = QPushButton(" Notas")
        self.btn_notes.setCheckable(True)
        self.btn_notes.setFixedHeight(24)
        self.btn_notes.setToolTip("Abrir bloc de notas compartido")
        self.btn_notes.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_notes.toggled.connect(self._toggle_notes)
        bl.addWidget(self.btn_notes)

        self.btn_shot = QPushButton()
        self.btn_shot.setFixedSize(26, 24)
        self.btn_shot.setToolTip("Capturar miniatura")
        self.btn_shot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_shot.clicked.connect(self._capture_thumbnail)
        bl.addWidget(self.btn_shot)

        self.btn_tools = QPushButton(" Herramientas")
        self.btn_tools.setFixedHeight(24)
        self.btn_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tools.clicked.connect(self._open_tools_menu)
        bl.addWidget(self.btn_tools)

        self.btn_reconnect = QPushButton()
        self.btn_reconnect.setFixedSize(26, 24)
        self.btn_reconnect.setToolTip("Reconectar VNC")
        self.btn_reconnect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reconnect.clicked.connect(self.reconnect)
        bl.addWidget(self.btn_reconnect)

        self.btn_close = QPushButton()
        self.btn_close.setFixedSize(26, 24)
        self.btn_close.setToolTip("Cerrar sesión VNC")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(lambda: self.session_closed.emit(self.conn.id))
        bl.addWidget(self.btn_close)

        root.addWidget(self._session_bar)

        # Splitter: VNC canvas + SharedNotesPanel
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setHandleWidth(3)
        self.canvas = _VncCanvas(self)
        self.canvas.set_smart_sizing(conn.smart_sizing)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._splitter.addWidget(self.canvas)

        self.notes_panel = SharedNotesPanel(conn.id, conn.name or conn.host, self)
        self.notes_panel.setVisible(False)
        self._splitter.addWidget(self.notes_panel)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)
        root.addWidget(self._splitter, 1)

        # Clipboard sync
        cb = QGuiApplication.clipboard()
        if cb is not None and conn.redirect_clipboard:
            cb.dataChanged.connect(self._on_local_clipboard_changed)

        self.refresh_theme()
        QTimer.singleShot(50, self._start_client)

    def refresh_theme(self) -> None:
        self._session_bar.setStyleSheet(
            f"QFrame {{ background-color: {Colors.BG_SURFACE}; border-bottom: 1px solid {Colors.BORDER}; }}"
        )
        self.lbl_status.setStyleSheet(f"color: {Colors.TEXT_SECONDARY}; font-size: 11.5px;")
        btn_style = (
            f"QPushButton {{ background: {Colors.BG_ELEVATED}; color: {Colors.TEXT_PRIMARY}; "
            f"border: 1px solid {Colors.BORDER}; border-radius: 5px; padding: 2px 8px; font-size: 11px; }}"
            f"QPushButton:hover {{ border-color: {Colors.ACCENT}; }}"
            f"QPushButton:checked {{ background: {Colors.ACCENT_SOFT}; border-color: {Colors.ACCENT}; color: {Colors.ACCENT}; }}"
        )
        for b in (self.btn_fit, self.btn_cad, self.btn_notes, self.btn_shot, self.btn_tools, self.btn_reconnect, self.btn_close):
            b.setStyleSheet(btn_style)
        self.btn_notes.setIcon(svg_icon("edit", Colors.TEXT_SECONDARY, 12))
        self.btn_shot.setIcon(svg_icon("camera", Colors.TEXT_SECONDARY, 12))
        self.btn_tools.setIcon(svg_icon("wrench", Colors.TEXT_SECONDARY, 12))
        self.btn_reconnect.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 12))
        self.btn_close.setIcon(svg_icon("close", Colors.DANGER, 12))

    def _start_client(self) -> None:
        if self._shutting_down:
            return
        if self._client is not None:
            self._client.stop()
            self._client = None

        self.lbl_dot.setStyleSheet(f"color: {Colors.WARNING}; font-size: 11px;")
        self.lbl_status.setText(f"{self.conn.display_address} · Conectando VNC...")
        client = VncClient(self.conn.host, int(self.conn.port or 5900), self.conn.password, self)
        client.connected.connect(self._on_connected)
        client.disconnected.connect(self._on_disconnected)
        client.framebuffer_resized.connect(self._on_fb_resized)
        client.frame_updated.connect(self.canvas.on_frame_updated)
        client.clipboard_received.connect(self._on_remote_clipboard)
        client.auth_failed.connect(self._on_auth_failed)
        self._client = client
        self.canvas.set_client(client)
        client.start()

    def _on_connected(self, w: int, h: int, desktop_name: str) -> None:
        self._connected = True
        self.store.mark_connected(self.conn.id)
        self.lbl_dot.setStyleSheet(f"color: {Colors.SUCCESS}; font-size: 11px;")
        extra = f" · {desktop_name}" if desktop_name else ""
        self.lbl_status.setText(f"{self.conn.display_address} · VNC {w}x{h}{extra}")
        self.canvas.setFocus()
        QTimer.singleShot(1800, self._capture_thumbnail)

    def _on_fb_resized(self, w: int, h: int) -> None:
        self.lbl_status.setText(f"{self.conn.display_address} · VNC {w}x{h}")
        self.canvas.update()

    def _on_disconnected(self, reason: str) -> None:
        self._connected = False
        if self._shutting_down:
            return
        self.lbl_dot.setStyleSheet(f"color: {Colors.DANGER}; font-size: 11px;")
        self.lbl_status.setText(f"{self.conn.display_address} · {reason}")

    def _on_auth_failed(self, reason: str) -> None:
        if self._shutting_down:
            return
        dlg = _VncPasswordDialog(self.conn, reason, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.conn.password = dlg.ed_pass.text()
            if dlg.chk_save.isChecked():
                self.store.upsert(self.conn)
                self.credentials_updated.emit(self.conn.id)
            self._start_client()

    def _on_toggle_fit(self, checked: bool) -> None:
        self.canvas.set_smart_sizing(checked)

    def _send_cad(self) -> None:
        if self._client is not None and self._connected:
            self._client.send_ctrl_alt_del()
            self.canvas.setFocus()

    def _toggle_notes(self, checked: bool) -> None:
        self.notes_panel.setVisible(checked)

    def _capture_thumbnail(self) -> None:
        if self._client is None or not self._connected:
            return
        img: Optional[QImage] = self._client.snapshot_image()
        if img is None or img.isNull():
            return
        thumb_path = self.store.thumbnail_path(self.conn)
        if img.save(str(thumb_path), "PNG"):
            self.store.set_thumbnail_saved(self.conn.id)
            self.thumbnail_captured.emit(self.conn.id)

    def _on_local_clipboard_changed(self) -> None:
        if not self._connected or self._client is None or not self.conn.redirect_clipboard:
            return
        cb = QGuiApplication.clipboard()
        if cb is None:
            return
        txt = cb.text()
        if txt and txt != self._last_clip_text:
            self._last_clip_text = txt
            self._client.send_cut_text(txt)

    def _on_remote_clipboard(self, text: str) -> None:
        if not self.conn.redirect_clipboard or not text:
            return
        self._last_clip_text = text
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)

    def _open_tools_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction(svg_icon("activity", Colors.CYAN, 14), "Prueba de Ping", lambda: self.ping_requested.emit(self.conn.id))
        menu.addAction(svg_icon("shield", Colors.SUCCESS, 14), "Escaneo de Puertos", lambda: self.ports_requested.emit(self.conn.id))
        menu.addAction(svg_icon("cpu", Colors.WARNING, 14), "Monitor CPU / RAM / Disco", lambda: self.monitor_requested.emit(self.conn.id))
        menu.addAction(svg_icon("search", Colors.ACCENT, 14), "Buscar archivos", lambda: self.search_requested.emit(self.conn.id))
        menu.addSeparator()
        menu.addAction(svg_icon("tag", Colors.ACCENT, 14), "Renombrar alias...", lambda: self.rename_requested.emit(self.conn.id))
        menu.exec(self.btn_tools.mapToGlobal(QPoint(0, self.btn_tools.height() + 4)))

    def set_ax_visible(self, visible: bool) -> None:
        """No-op compatibility method for MainWindow (VNC uses a pure Qt canvas)."""
        return None

    def suspend_for_background(self) -> None:
        """No-op compatibility method when window is minimized."""
        return None

    def resume_from_background(self, is_active: bool) -> None:
        if is_active:
            self.canvas.update()

    def update_connection_alias(self, new_alias: str) -> None:
        self.conn.name = new_alias
        if hasattr(self.notes_panel, "set_server_name"):
            try:
                self.notes_panel.set_server_name(new_alias)
            except Exception:
                pass

    def focus_shared_notes_filter(self) -> None:
        self.notes_panel.setVisible(True)
        self.btn_notes.setChecked(True)
        for attr in ("ed_search", "ed_filter", "search_edit", "txt_filter"):
            w = getattr(self.notes_panel, attr, None)
            if w is not None:
                w.setFocus()
                break

    def reconnect(self) -> None:
        self._start_client()

    def shutdown(self) -> None:
        self._shutting_down = True
        if self._connected:
            try:
                self._capture_thumbnail()
            except Exception:
                pass
        try:
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.dataChanged.disconnect(self._on_local_clipboard_changed)
        except Exception:
            pass
        if self._client is not None:
            client = self._client
            self._client = None
            for sig_name, slot in (
                ("connected", self._on_connected),
                ("disconnected", self._on_disconnected),
                ("framebuffer_resized", self._on_fb_resized),
                ("frame_updated", self.canvas.on_frame_updated),
                ("clipboard_received", self._on_remote_clipboard),
                ("auth_failed", self._on_auth_failed),
            ):
                try:
                    getattr(client, sig_name).disconnect(slot)
                except Exception:
                    pass
            self.canvas.set_client(None)
            client.stop()
        return None

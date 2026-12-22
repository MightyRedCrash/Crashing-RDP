"""Cross-platform in-app RDP tab with Smart Click-In/Click-Out Keyboard Focus & Shared Notepad.

- Windows: true WS_CHILD embedding via native WinForms AxHost (RdpHost.exe) with
  KeyboardHookMode=1 + GrabFocusOnConnect=false + click-outside RELEASE_FOCUS.
- Linux (X11 / XWayland): true X11 in-tab embedding via FreeRDP (/parent-window:<wid>).
- macOS / Wayland fallback: integrated managed session tab launching FreeRDP / Windows App.
- Shared Notepad + per-server Copy/Paste Clipboard History drawer toggled from top bar.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.core.paths import resource_path
from app.core.storage import ConnectionStore
from app.core.thread_utils import retire_worker
from app.services.rdp_file_transfer import RdpFileTransferWorker
from app.services.rdp_launcher import (
    build_freerdp_command,
    detect_unix_rdp_client,
    launch_native_rdp,
    register_windows_credential,
    split_rdp_user,
)
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.send_message_dialog import SendUserMessageDialog
from app.ui.widgets.shared_notes_panel import SharedNotesPanel

_IS_WINDOWS = sys.platform == "win32"
_IS_MACOS = sys.platform == "darwin"
_IS_LINUX = sys.platform.startswith("linux")

if _IS_WINDOWS:
    import win32con
    import win32gui

_RDP_HOST_EXE = resource_path("app", "native", "RdpHost.exe")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if _IS_WINDOWS else 0
_VALID_SCALES = (100, 125, 150, 175, 200, 225, 250, 300)
_AUTH_CODES = {2055, 2056, 2825, 3078, 768, 10}

_DISCONNECT_REASONS: dict[int, str] = {
    1: "Desconectado por el usuario.",
    2: "Sesión cerrada en el equipo remoto.",
    3: "Sesión finalizada por el servidor.",
    260: "No se pudo resolver el nombre del servidor.",
    264: "Tiempo de espera de conexión agotado.",
    516: "No se pudo conectar al servidor (verificá dirección, puerto 3389 y red).",
    520: "Host no encontrado.",
    1028: "Error de red durante la sesión.",
    1800: "El servidor rechazó la conexión.",
    2055: "Error de autenticación: verificá usuario y clave.",
    2056: "Credenciales rechazadas o sin licencia RDP.",
    2308: "Se perdió la conexión de red.",
    2825: "El servidor requiere NLA/CredSSP: verificá usuario y clave.",
    3078: "Error de seguridad RDP.",
}


def _nearest_scale(dpr: float) -> int:
    pct = int(round(max(1.0, dpr) * 100))
    return min(_VALID_SCALES, key=lambda v: abs(v - pct))


def _x11_resize_children(parent_wid: int, width: int, height: int) -> None:
    """Resizes X11 child windows embedded by xfreerdp /parent-window: on Linux."""
    if not _IS_LINUX or parent_wid <= 0 or width < 80 or height < 80:
        return
    try:
        x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XFree.argtypes = [ctypes.c_void_p]
        x11.XQueryTree.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        x11.XMoveResizeWindow.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_uint,
        ]
        x11.XFlush.argtypes = [ctypes.c_void_p]

        dpy = x11.XOpenDisplay(None)
        if not dpy:
            return
        try:
            root = ctypes.c_ulong(0)
            parent = ctypes.c_ulong(0)
            children = ctypes.POINTER(ctypes.c_ulong)()
            nchildren = ctypes.c_uint(0)
            if x11.XQueryTree(
                dpy,
                ctypes.c_ulong(parent_wid),
                ctypes.byref(root),
                ctypes.byref(parent),
                ctypes.byref(children),
                ctypes.byref(nchildren),
            ):
                for idx in range(nchildren.value):
                    x11.XMoveResizeWindow(dpy, children[idx], 0, 0, int(width), int(height))
                if children:
                    x11.XFree(children)
                x11.XFlush(dpy)
        finally:
            x11.XCloseDisplay(dpy)
    except Exception:
        pass


class _QuickCredentialsDialog(QDialog):
    """Minimal credential prompt (User + Password) when needed."""

    def __init__(self, conn: ServerConnection, reason: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Credenciales RDP")
        self.setMinimumWidth(400)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        t = QLabel(conn.display_address)
        t.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        root.addWidget(t)

        sub = QLabel(reason or "Ingresá tu usuario y clave para conectar.")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        root.addWidget(sub)

        form = QFormLayout()
        form.setSpacing(8)
        self.ed_user = QLineEdit(conn.full_username)
        self.ed_user.setPlaceholderText("usuario, DOMINIO\\usuario o usuario@dominio")
        form.addRow("Usuario:", self.ed_user)

        self.ed_pass = QLineEdit(conn.password)
        self.ed_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pass.setPlaceholderText("Clave")
        form.addRow("Clave:", self.ed_pass)
        root.addLayout(form)

        self.chk_save = QCheckBox("Recordar credenciales")
        self.chk_save.setChecked(conn.remember_credentials)
        root.addWidget(self.chk_save)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton("Cancelar")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton(" Conectar")
        b_ok.setObjectName("PrimaryBtn")
        b_ok.setDefault(True)
        b_ok.clicked.connect(self.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        root.addLayout(btns)

        if self.ed_user.text().strip():
            self.ed_pass.setFocus()
            self.ed_pass.selectAll()
        else:
            self.ed_user.setFocus()


class EmbeddedRdpTab(QWidget):
    """In-app RDP tab with smart click-in/click-out keyboard focus and shared notepad drawer."""

    thumbnail_captured = Signal(str)
    ping_requested = Signal(str)
    ports_requested = Signal(str)
    monitor_requested = Signal(str)
    search_requested = Signal(str)
    credentials_updated = Signal(str)
    rename_requested = Signal(str)
    session_closed = Signal(str)
    _host_event = Signal(dict)

    def __init__(self, conn: ServerConnection, store: ConnectionStore, parent=None) -> None:
        super().__init__(parent)
        self.conn = conn
        self.store = store
        self._proc: Optional[subprocess.Popen] = None
        self._cmd_queue: Optional[queue.Queue[Optional[str]]] = None
        self._last_sent_rect: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0)
        self._last_clip_seq: int = -1
        self._child_hwnd: int = 0
        self._unix_embedded: bool = False
        self._unix_engine: str = ""
        self._temp_rdp_file: Optional[Path] = None
        self._connected = False
        self._connected_once = False
        self._remote_focused = False
        self._transfer_worker: Optional[RdpFileTransferWorker] = None
        self._pending_clipboard_paths: list[str] = []
        self._drag_highlight = False
        self._pre_drag_status_text = ""
        self._transfer_hide_timer = QTimer(self)
        self._transfer_hide_timer.setSingleShot(True)
        self._transfer_hide_timer.setInterval(4500)
        self._transfer_hide_timer.timeout.connect(self._hide_transfer_bar)
        self.setAcceptDrops(True)
        self._manual_capture_pending = False
        self._last_clip_text: str = ""
        self._filter_installed = False
        self._shutting_down = False
        self._suspended_hidden = False
        self._offscreen_minimized = False

        self._host_event.connect(self._on_host_event)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Ultra-minimalist 34px session strip
        self._session_bar = QFrame()
        self._session_bar.setFixedHeight(34)
        bl = QHBoxLayout(self._session_bar)
        bl.setContentsMargins(12, 0, 8, 0)
        bl.setSpacing(7)

        self.lbl_dot = QLabel("●")
        self.lbl_dot.setStyleSheet(f"color: {Colors.WARNING}; font-size: 11px;")
        bl.addWidget(self.lbl_dot)

        self.lbl_status = QLabel(f"{conn.display_address} · Conectando...")
        self.lbl_status.setObjectName("Mono")
        bl.addWidget(self.lbl_status, 1)

        # Subtle live keyboard-focus indicator (Local vs Remoto) — click to toggle/release
        self.btn_kbd_mode = QPushButton(" Local")
        self.btn_kbd_mode.setFixedHeight(24)
        self.btn_kbd_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_kbd_mode.setToolTip(
            "Destino de teclas especiales (Win, Alt, Ctrl):\n"
            "• Clic dentro de la sesión remota → Teclas asignadas al servidor (Remoto)\n"
            "• Clic fuera de la sesión remota → Teclas vuelven a tu PC (Local)\n"
            "• Hacé clic en este indicador para alternar manualmente"
        )
        self.btn_kbd_mode.clicked.connect(self._toggle_keyboard_focus)
        bl.addWidget(self.btn_kbd_mode)

        # Quick Ctrl+Alt+Supr (Ctrl+Alt+Del) button for the connected server
        if _IS_WINDOWS:
            self.btn_cad = QPushButton("Ctrl+Alt+Supr")
            self.btn_cad.setFixedHeight(24)
            self.btn_cad.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_cad.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_cad.setToolTip("Enviar Ctrl+Alt+Supr (Ctrl+Alt+Del) al servidor conectado")
            self.btn_cad.clicked.connect(self._send_cad)
            bl.addWidget(self.btn_cad)

        # Anti-inactivity (Keep-Alive Zz crossed) toggle button
        self.btn_keepalive = QPushButton()
        self.btn_keepalive.setObjectName("IconBtn")
        self.btn_keepalive.setCheckable(True)
        self.btn_keepalive.setFixedSize(26, 26)
        self.btn_keepalive.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_keepalive.setToolTip(
            "Evitar desconexión por inactividad (Zz tachado):\n"
            "Al activarlo, envía un micro-movimiento de 1 px cada 45s en este servidor "
            "para mantener la sesión viva sin afectar tu trabajo."
        )
        self.btn_keepalive.toggled.connect(self._on_keepalive_toggled)
        bl.addWidget(self.btn_keepalive)

        # Optional "Suspend / hide RDP host on minimize" toggle (disabled by default so minimizing keeps sessions alive)
        self.btn_suspend_min = QPushButton()
        self.btn_suspend_min.setObjectName("IconBtn")
        self.btn_suspend_min.setCheckable(True)
        self.btn_suspend_min.setChecked(False)
        self.btn_suspend_min.setFixedSize(26, 26)
        self.btn_suspend_min.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suspend_min.toggled.connect(self._on_suspend_min_toggled)
        bl.addWidget(self.btn_suspend_min)

        # Right-side action buttons in exact order:
        # [Enviar mensaje] -> [Capturar miniatura] -> [Bloc de notas compartido] -> [Refrescar conexión] -> [Opciones]
        if _IS_WINDOWS:
            self.btn_send_msg = QPushButton()
            self.btn_send_msg.setObjectName("IconBtn")
            self.btn_send_msg.setFixedSize(26, 26)
            self.btn_send_msg.setToolTip("Enviar mensaje a usuario del servidor")
            self.btn_send_msg.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_send_msg.clicked.connect(self._open_send_message_dialog)
            bl.addWidget(self.btn_send_msg)

        self.btn_capture = QPushButton()
        self.btn_capture.setObjectName("IconBtn")
        self.btn_capture.setFixedSize(26, 26)
        self.btn_capture.setToolTip("Capturar miniatura")
        self.btn_capture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_capture.clicked.connect(lambda: self.capture_thumbnail(manual=True))
        bl.addWidget(self.btn_capture)

        self.btn_notes = QPushButton()
        self.btn_notes.setObjectName("IconBtn")
        self.btn_notes.setCheckable(True)
        self.btn_notes.setFixedSize(26, 26)
        self.btn_notes.setToolTip("Bloc de notas compartido e historial de portapapeles de este servidor")
        self.btn_notes.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_notes.toggled.connect(self._toggle_notes_panel)
        bl.addWidget(self.btn_notes)

        self.btn_reconnect = QPushButton()
        self.btn_reconnect.setObjectName("IconBtn")
        self.btn_reconnect.setFixedSize(26, 26)
        self.btn_reconnect.setToolTip("Reconectar")
        self.btn_reconnect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reconnect.clicked.connect(lambda: self.connect_rdp(prompt_if_empty=False))
        bl.addWidget(self.btn_reconnect)

        self.btn_more = QPushButton()
        self.btn_more.setObjectName("IconBtn")
        self.btn_more.setFixedSize(26, 26)
        self.btn_more.setToolTip("Opciones")
        self.btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more.clicked.connect(self._open_menu)
        bl.addWidget(self.btn_more)

        root.addWidget(self._session_bar)

        # Compact inline error bar
        self.error_bar = QFrame()
        self.error_bar.setVisible(False)
        self.error_bar.setStyleSheet(
            "QFrame { background-color: rgba(239, 68, 68, 0.12); "
            "border-bottom: 1px solid rgba(239, 68, 68, 0.32); }"
        )
        el = QHBoxLayout(self.error_bar)
        el.setContentsMargins(12, 6, 10, 6)
        el.setSpacing(8)
        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setStyleSheet("color: #FCA5A5; font-size: 12px;")
        el.addWidget(self.lbl_error, 1)

        btn_retry_creds = QPushButton("Cambiar credenciales")
        btn_retry_creds.setObjectName("PrimaryBtn")
        btn_retry_creds.setFixedHeight(26)
        btn_retry_creds.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_retry_creds.clicked.connect(lambda: self._prompt_and_reconnect(""))
        el.addWidget(btn_retry_creds)
        root.addWidget(self.error_bar)

        # Inline non-blocking Drag & Drop file transfer progress bar (placed above splitter so RdpHost never covers it)
        self.transfer_bar = QFrame()
        self.transfer_bar.setFixedHeight(34)
        self.transfer_bar.setVisible(False)
        tl = QHBoxLayout(self.transfer_bar)
        tl.setContentsMargins(12, 3, 10, 3)
        tl.setSpacing(10)

        self.lbl_transfer = QLabel("")
        self.lbl_transfer.setMinimumWidth(140)
        tl.addWidget(self.lbl_transfer, 2)

        self.pb_transfer = QProgressBar()
        self.pb_transfer.setRange(0, 100)
        self.pb_transfer.setValue(0)
        self.pb_transfer.setFixedHeight(12)
        self.pb_transfer.setTextVisible(True)
        tl.addWidget(self.pb_transfer, 2)

        self.lbl_transfer_speed = QLabel("")
        self.lbl_transfer_speed.setObjectName("Mono")
        self.lbl_transfer_speed.setFixedWidth(74)
        self.lbl_transfer_speed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        tl.addWidget(self.lbl_transfer_speed)

        self.btn_transfer_cancel = QPushButton("Cancelar")
        self.btn_transfer_cancel.setFixedHeight(22)
        self.btn_transfer_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_transfer_cancel.clicked.connect(self._cancel_or_hide_transfer)
        tl.addWidget(self.btn_transfer_cancel)

        root.addWidget(self.transfer_bar)

        # Horizontal splitter: [RDP Canvas / Info] | [Collapsible Shared Notes & Clipboard History Drawer]
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(2)
        self._splitter.splitterMoved.connect(lambda _pos, _idx: QTimer.singleShot(20, self._sync_size))

        self._body_stack = QStackedWidget()

        self.rdp_host = QWidget()
        self.rdp_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._body_stack.addWidget(self.rdp_host)

        self._info_panel = self._build_info_panel()
        self._body_stack.addWidget(self._info_panel)

        self._splitter.addWidget(self._body_stack)

        self.notes_panel = SharedNotesPanel(self.conn.id, self.conn.name or self.conn.host, self)
        self.notes_panel.seed_initial_notes_if_empty(self.conn.notes)
        self.notes_panel.setVisible(False)
        self.notes_panel.close_requested.connect(lambda: self.btn_notes.setChecked(False))
        self.notes_panel.clipboard_pushed.connect(self._on_panel_pushed_clipboard)
        self.notes_panel.notes_saved.connect(self._on_notes_saved)
        self._splitter.addWidget(self.notes_panel)

        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)
        root.addWidget(self._splitter, 1)

        # Periodic thumbnail capture while connected, visible, and window active (60s so mstscax stays smooth)
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setInterval(60_000)
        self._thumb_timer.timeout.connect(lambda: self.capture_thumbnail(manual=False))

        # Optional per-session Anti-Inactivity timer (45s gentle F15 + 1px nudge)
        self._keepalive_timer = QTimer(self)
        self._keepalive_timer.setInterval(45_000)
        self._keepalive_timer.timeout.connect(self._send_keepalive_tick)

        # Debounced resize sync timer to avoid flooding RdpHost.exe during window drag/maximize
        self._resize_sync_timer = QTimer(self)
        self._resize_sync_timer.setSingleShot(True)
        self._resize_sync_timer.setInterval(45)
        self._resize_sync_timer.timeout.connect(self._sync_size)

        # Per-server clipboard history watcher (also seeds current clipboard item if non-empty)
        cb = QApplication.clipboard()
        if cb is not None:
            try:
                initial_clip = cb.text() or ""
            except Exception:
                initial_clip = ""
            self._last_clip_text = initial_clip
            if initial_clip.strip():
                self.notes_panel.record_clipboard_text(initial_clip, source="Local")
            cb.dataChanged.connect(self._on_clipboard_changed)

        self._clip_poll_timer = QTimer(self)
        self._clip_poll_timer.setInterval(850)
        self._clip_poll_timer.timeout.connect(self._poll_clipboard_backup)
        self._clip_poll_timer.start()

        # App-wide click-outside filter so clicking anywhere outside rdp_host releases Win/Alt/Ctrl to local PC
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            self._filter_installed = True

        self.refresh_theme()
        QTimer.singleShot(140, lambda: self.connect_rdp(prompt_if_empty=True))

    def refresh_theme(self) -> None:
        self._apply_session_bar_style(self._drag_highlight)
        self.transfer_bar.setStyleSheet(
            f"QFrame {{ background-color: {Colors.BG_ELEVATED}; "
            f"border-bottom: 1px solid {Colors.CYAN}; }}"
        )
        self.lbl_transfer.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_PRIMARY}; font-weight: 500;")
        self.lbl_transfer_speed.setStyleSheet(f"font-size: 11px; color: {Colors.CYAN};")
        self.pb_transfer.setStyleSheet(
            f"QProgressBar {{ background-color: {Colors.BG_BASE}; border: 1px solid {Colors.BORDER}; "
            f"border-radius: 5px; text-align: center; font-size: 9.5px; color: {Colors.TEXT_PRIMARY}; }}"
            f"QProgressBar::chunk {{ background-color: {Colors.CYAN}; border-radius: 4px; }}"
        )
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        self.rdp_host.setStyleSheet(f"background-color: {Colors.BG_BASE};")
        err_fg = Colors.DANGER if Colors.IS_LIGHT else "#FCA5A5"
        self.lbl_error.setStyleSheet(f"color: {err_fg}; font-size: 12px;")
        self.btn_capture.setIcon(svg_icon("camera", Colors.TEXT_SECONDARY, 14))
        if hasattr(self, "btn_send_msg"):
            self.btn_send_msg.setIcon(svg_icon("message", Colors.CYAN, 14))
        if hasattr(self, "btn_cad"):
            self.btn_cad.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.BG_ELEVATED}; color: {Colors.TEXT_PRIMARY}; "
                f"border: 1px solid {Colors.BORDER}; border-radius: 5px; font-size: 11px; font-weight: 600; "
                f"padding: 0px 8px; }}"
                f"QPushButton:hover {{ background-color: {Colors.BG_HOVER}; border-color: {Colors.CYAN}; }}"
            )
        self.btn_reconnect.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 14))
        self.btn_more.setIcon(svg_icon("dots", Colors.TEXT_SECONDARY, 14))
        self._style_notes_button()
        self._style_kbd_button()
        self._style_keepalive_button()
        self._style_suspend_min_button()
        self.notes_panel.refresh_theme()

    def _apply_session_bar_style(self, highlight: bool) -> None:
        if highlight:
            self._session_bar.setStyleSheet(
                f"QFrame {{ background-color: {Colors.BG_ELEVATED}; "
                f"border: 1px solid {Colors.CYAN}; border-bottom: 2px solid {Colors.CYAN}; }}"
            )
        else:
            self._session_bar.setStyleSheet(
                f"QFrame {{ background-color: {Colors.BG_TITLEBAR}; "
                f"border-bottom: 1px solid {Colors.BORDER_SUBTLE}; }}"
            )

    def _set_drag_visual(self, active: bool, count: int = 0) -> None:
        if active == self._drag_highlight:
            if active and count > 0:
                self.lbl_status.setText(f"⬇ Soltá para transferir {count} archivo(s) a {self.conn.host}...")
            return
        self._drag_highlight = active
        self._apply_session_bar_style(active)
        if active:
            self._pre_drag_status_text = self.lbl_status.text()
            cnt = max(1, count)
            self.lbl_status.setText(f"⬇ Soltá para transferir {cnt} archivo(s) a {self.conn.host}...")
            self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN}; font-weight: 700;")
        else:
            if self._pre_drag_status_text:
                self.lbl_status.setText(self._pre_drag_status_text)
                self._pre_drag_status_text = ""
            self.lbl_status.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")

    def dragEnterEvent(self, event) -> None:
        md = event.mimeData()
        if md is not None and md.hasUrls():
            local_paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and u.toLocalFile()]
            if local_paths:
                event.acceptProposedAction()
                self._set_drag_visual(True, len(local_paths))
                if _IS_WINDOWS and self._child_hwnd:
                    self._send_cmd(f"SHOW_DROP_OVERLAY:{len(local_paths)}")
                return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_drag_visual(False)
        if _IS_WINDOWS and self._child_hwnd:
            self._send_cmd("HIDE_DROP_OVERLAY")
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drag_visual(False)
        if _IS_WINDOWS and self._child_hwnd:
            self._send_cmd("HIDE_DROP_OVERLAY")
        md = event.mimeData()
        if md is not None and md.hasUrls():
            local_paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and u.toLocalFile()]
            if local_paths:
                event.acceptProposedAction()
                self._start_file_transfer(local_paths)
                return
        event.ignore()

    def _start_file_transfer(
        self,
        paths: list[str],
        override_dest_dir: Optional[Path] = None,
        smb_port_override: Optional[bool] = None,
    ) -> None:
        clean_paths = [str(p) for p in paths if p and os.path.exists(p)]
        if not clean_paths:
            return
        if self._transfer_worker is not None:
            retire_worker(
                self._transfer_worker,
                self._transfer_worker.progress_updated,
                self._transfer_worker.transfer_finished,
            )
            self._transfer_worker = None

        self._transfer_hide_timer.stop()
        self._pending_clipboard_paths = list(clean_paths)
        self.lbl_transfer.setText(f"Preparando transferencia de {len(clean_paths)} elemento(s)...")
        self.pb_transfer.setRange(0, 100)
        self.pb_transfer.setValue(0)
        self.lbl_transfer_speed.setText("")
        self.btn_transfer_cancel.setText("Cancelar")
        self.transfer_bar.setVisible(True)
        QTimer.singleShot(20, self._sync_size)

        wk = RdpFileTransferWorker(
            self.conn,
            clean_paths,
            override_dest_dir=override_dest_dir,
            smb_port_override=smb_port_override,
            parent=self,
        )
        self._transfer_worker = wk
        wk.progress_updated.connect(self._on_transfer_progress)
        wk.transfer_finished.connect(self._on_transfer_finished)
        wk.start()

    def _on_transfer_progress(self, pct: int, name: str, speed: str) -> None:
        if self._shutting_down:
            return
        self.pb_transfer.setValue(max(0, min(100, pct)))
        if name:
            self.lbl_transfer.setText(f"Transfiriendo: {name}")
        if speed:
            self.lbl_transfer_speed.setText(speed)

    def _on_transfer_finished(self, ok: bool, mode: str, msg: str) -> None:
        if self._shutting_down:
            return
        self._transfer_worker = None
        if mode == "clipboard_fallback" and self._pending_clipboard_paths:
            payload = "\n".join(self._pending_clipboard_paths).encode("utf-8")
            b64 = base64.b64encode(payload).decode("ascii")
            self._send_cmd(f"SET_CLIPBOARD_FILES:{b64}")
            self.pb_transfer.setValue(100)
            self.lbl_transfer.setText("✓ Archivo(s) enviado(s) por portapapeles RDP (Ctrl+V)")
            self.lbl_transfer_speed.setText("RDP")
        elif ok:
            self.pb_transfer.setValue(100)
            self.lbl_transfer.setText(msg)
            self.lbl_transfer_speed.setText("OK")
        else:
            self.lbl_transfer.setText(msg)
            self.lbl_transfer_speed.setText("ERR" if mode == "error" else "")
        self.btn_transfer_cancel.setText("Cerrar")
        self._pending_clipboard_paths = []
        self._transfer_hide_timer.start()

    def _cancel_or_hide_transfer(self) -> None:
        if self._transfer_worker is not None and self._transfer_worker.isRunning():
            self._transfer_worker.stop()
            self.lbl_transfer.setText("Cancelando transferencia...")
            return
        self._hide_transfer_bar()

    def _hide_transfer_bar(self) -> None:
        self._transfer_hide_timer.stop()
        if self.transfer_bar.isVisible():
            self.transfer_bar.setVisible(False)
            QTimer.singleShot(20, self._sync_size)

    def _style_keepalive_button(self) -> None:
        active = self.btn_keepalive.isChecked()
        col = Colors.SUCCESS if active else Colors.TEXT_SECONDARY
        self.btn_keepalive.setIcon(svg_icon("zzz_off", col, 14))
        if active:
            self.btn_keepalive.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.SUCCESS_SOFT}; "
                f"border: 1px solid {Colors.SUCCESS}; border-radius: 6px; padding: 3px; }}"
            )
            self.btn_keepalive.setToolTip(
                "Anti-inactividad ACTIVO (Zzz tachado)\n"
                "Enviando micro-movimiento silencioso cada 45s para evitar desconexión por inactividad."
            )
        else:
            self.btn_keepalive.setStyleSheet("")
            self.btn_keepalive.setToolTip(
                "Evitar desconexión por inactividad (Zzz tachado):\n"
                "Al activarlo, envía un micro-movimiento de 1 px cada 45s en este servidor "
                "para mantener la sesión viva sin afectar tu trabajo."
            )

    def _on_keepalive_toggled(self, enabled: bool) -> None:
        self._style_keepalive_button()
        if enabled:
            if not self._keepalive_timer.isActive():
                self._keepalive_timer.start()
            self._send_keepalive_tick()
        else:
            self._keepalive_timer.stop()

    def _send_keepalive_tick(self) -> None:
        if not self.btn_keepalive.isChecked() or not self._connected:
            return
        if _IS_WINDOWS:
            self._send_cmd("KEEPALIVE_TICK")

    def _style_suspend_min_button(self) -> None:
        active = self.btn_suspend_min.isChecked()
        col = Colors.WARNING if active else Colors.TEXT_SECONDARY
        self.btn_suspend_min.setIcon(svg_icon("minimize_suspend", col, 14))
        if active:
            self.btn_suspend_min.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.WARNING_SOFT}; "
                f"border: 1px solid {Colors.WARNING}; border-radius: 6px; padding: 3px; }}"
            )
            self.btn_suspend_min.setToolTip(
                "Suspender conexión RDP al minimizar ACTIVO:\n"
                "Al minimizar Crashing-RDP, suspende únicamente la vista local de esta conexión RDP "
                "(nunca suspende el equipo remoto) para ahorrar red o recursos.\n"
                "Hacé clic para desactivarlo y mantener la conexión RDP sin interrupciones al minimizar."
            )
        else:
            self.btn_suspend_min.setStyleSheet("")
            self.btn_suspend_min.setToolTip(
                "Suspender conexión RDP al minimizar (desactivado):\n"
                "Al minimizar Crashing-RDP, la conexión RDP sigue activa sin interrupciones.\n"
                "Activalo solo si querés suspender la conexión RDP local al minimizar (nunca suspende el equipo remoto)."
            )

    def _on_suspend_min_toggled(self, _enabled: bool) -> None:
        self._style_suspend_min_button()

    def update_connection_alias(self, new_name: str) -> None:
        self.conn.name = new_name
        self.notes_panel.lbl_title.setText(f"Bloc · {new_name or self.conn.host}")

    def _on_notes_saved(self, text: str) -> None:
        if self.conn.notes != text:
            self.conn.notes = text
            self.store.upsert(self.conn)

    def focus_shared_notes_filter(self) -> None:
        if not self.btn_notes.isChecked():
            self.btn_notes.setChecked(True)
        self.release_remote_keyboard()
        self.notes_panel.ed_filter.setFocus()
        self.notes_panel.ed_filter.selectAll()

    def _style_notes_button(self) -> None:
        active = self.btn_notes.isChecked()
        col = Colors.ACCENT if active else Colors.TEXT_SECONDARY
        self.btn_notes.setIcon(svg_icon("notepad", col, 14))
        if active:
            self.btn_notes.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.ACCENT_SOFT}; "
                f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: 6px; padding: 4px; }}"
            )
        else:
            self.btn_notes.setStyleSheet("")

    def _style_kbd_button(self) -> None:
        if self._remote_focused:
            self.btn_kbd_mode.setText(" Remoto")
            self.btn_kbd_mode.setIcon(svg_icon("keyboard", Colors.ACCENT, 13))
            self.btn_kbd_mode.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.ACCENT_SOFT}; color: {Colors.PILL_TEXT}; "
                f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: 6px; "
                f"padding: 0 8px; font-size: 11px; font-weight: 600; }}"
                f"QPushButton:hover {{ border-color: {Colors.ACCENT}; }}"
            )
        else:
            self.btn_kbd_mode.setText(" Local")
            self.btn_kbd_mode.setIcon(svg_icon("keyboard", Colors.TEXT_MUTED, 13))
            self.btn_kbd_mode.setStyleSheet(
                f"QPushButton {{ background-color: transparent; color: {Colors.TEXT_MUTED}; "
                f"border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: 6px; "
                f"padding: 0 8px; font-size: 11px; font-weight: 500; }}"
                f"QPushButton:hover {{ background-color: {Colors.BG_ELEVATED}; color: {Colors.TEXT_PRIMARY}; }}"
            )

    def _toggle_notes_panel(self, checked: bool) -> None:
        self.notes_panel.setVisible(checked)
        self._style_notes_button()
        if checked:
            self.release_remote_keyboard()
            total_w = max(800, self.width())
            drawer_w = min(360, max(300, int(total_w * 0.28)))
            self._splitter.setSizes([max(400, total_w - drawer_w), drawer_w])
        QTimer.singleShot(35, self._sync_size)

    def _toggle_keyboard_focus(self) -> None:
        if self._remote_focused:
            self.release_remote_keyboard()
        else:
            self.grab_remote_keyboard()

    def release_remote_keyboard(self) -> None:
        """Releases Win/Alt/Ctrl special keys from the RDP control back to the local PC."""
        was_remote = self._remote_focused
        self._remote_focused = False
        if _IS_WINDOWS:
            self._send_cmd("RELEASE_FOCUS")
        if was_remote and not self._shutting_down:
            try:
                self._style_kbd_button()
            except RuntimeError:
                pass

    def grab_remote_keyboard(self) -> None:
        """Assigns Win/Alt/Ctrl special keys to the active RDP session."""
        if not self._proc or self._proc.poll() is not None:
            return
        if _IS_WINDOWS:
            self._send_cmd("GRAB_FOCUS")
        self._remote_focused = True
        self._style_kbd_button()

    def eventFilter(self, obj, event) -> bool:
        """Releases RDP keyboard capture when the user clicks a Qt widget outside the RDP canvas.

        Note: NEVER release on ApplicationDeactivate / WindowDeactivate, because clicking INSIDE
        the WS_CHILD RdpHost.exe process naturally deactivates Qt's top-level event focus!
        RdpHost.exe's own WH_MOUSE_LL + foreground guard handles desktop/taskbar clicks cleanly.
        """
        if self._shutting_down or not self._remote_focused or event.type() != QEvent.Type.MouseButtonPress:
            return False
        if not self.isVisible():
            return False
        if isinstance(obj, QWidget):
            if obj is not self.rdp_host and not self.rdp_host.isAncestorOf(obj):
                self.release_remote_keyboard()
        return False

    def _on_panel_pushed_clipboard(self, text: str) -> None:
        self._last_clip_text = text

    def _on_clipboard_changed(self) -> None:
        if not self.isVisible():
            return
        self._capture_current_clipboard()

    def _poll_clipboard_backup(self) -> None:
        if not self.isVisible():
            return
        if _IS_WINDOWS:
            try:
                user32 = ctypes.windll.user32
                if not user32.IsClipboardFormatAvailable(13):  # CF_UNICODETEXT
                    return
                seq = int(user32.GetClipboardSequenceNumber())
                if seq == self._last_clip_seq:
                    return
                self._last_clip_seq = seq
            except Exception:
                pass
        self._capture_current_clipboard()

    def _capture_current_clipboard(self) -> None:
        cb = QApplication.clipboard()
        if cb is None:
            return
        try:
            txt = cb.text() or ""
        except Exception:
            return
        if not txt.strip() or txt == self._last_clip_text:
            return
        self._last_clip_text = txt
        src = "Remoto" if self._remote_focused else "Local"
        self.notes_panel.record_clipboard_text(txt, source=src)

    def _build_info_panel(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(36, 32, 36, 32)
        lay.setSpacing(14)

        card = QFrame()
        card.setObjectName("MetricCard")
        card.setMaximumWidth(560)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(28, 24, 28, 24)
        cl.setSpacing(12)

        ico = QLabel()
        ico.setPixmap(svg_icon("monitor", Colors.ACCENT, 38).pixmap(38, 38))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(ico)

        self.lbl_info_title = QLabel(f"Sesión RDP · {self.conn.name or self.conn.host}")
        self.lbl_info_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_info_title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        cl.addWidget(self.lbl_info_title)

        self.lbl_info_body = QLabel("")
        self.lbl_info_body.setWordWrap(True)
        self.lbl_info_body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_info_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_info_body.setStyleSheet(f"font-size: 12.5px; color: {Colors.TEXT_SECONDARY}; line-height: 1.45;")
        cl.addWidget(self.lbl_info_body)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        b_reconn = QPushButton("  Reconectar")
        b_reconn.setObjectName("PrimaryBtn")
        b_reconn.setIcon(svg_icon("refresh", Colors.ON_ACCENT, 14))
        b_reconn.setCursor(Qt.CursorShape.PointingHandCursor)
        b_reconn.clicked.connect(lambda: self.connect_rdp(prompt_if_empty=False))
        btn_row.addWidget(b_reconn)

        b_ping = QPushButton(" Ping")
        b_ping.setIcon(svg_icon("activity", Colors.CYAN, 14))
        b_ping.setCursor(Qt.CursorShape.PointingHandCursor)
        b_ping.clicked.connect(lambda: self.ping_requested.emit(self.conn.id))
        btn_row.addWidget(b_ping)

        b_mon = QPushButton(" Monitor")
        b_mon.setIcon(svg_icon("cpu", Colors.WARNING, 14))
        b_mon.setCursor(Qt.CursorShape.PointingHandCursor)
        b_mon.clicked.connect(lambda: self.monitor_requested.emit(self.conn.id))
        btn_row.addWidget(b_mon)

        btn_row.addStretch(1)
        cl.addLayout(btn_row)

        lay.addWidget(card)
        return wrap

    def connect_rdp(self, prompt_if_empty: bool = True) -> None:
        if self._shutting_down:
            return
        self.error_bar.setVisible(False)

        if prompt_if_empty and (not self.conn.full_username or not self.conn.password):
            if not self._prompt_credentials("Ingresá tu usuario y clave para conectar."):
                self._set_state("Cancelado", Colors.TEXT_MUTED)
                return

        self._stop_host()
        self._connected = False
        self._remote_focused = False
        self._style_kbd_button()
        self._child_hwnd = 0
        self._unix_embedded = False

        if _IS_WINDOWS:
            self._connect_windows()
        else:
            self._connect_unix()

    def _compute_screen_rect(self) -> tuple[int, int, int, int, int]:
        """Returns physical screen (x, y, w, h, scale_pct) matching rdp_host on Windows."""
        dpr = float(self.devicePixelRatioF() or 1.0)
        scale = _nearest_scale(dpr)
        w = max(200, int(round(self.rdp_host.width() * dpr)))
        h = max(150, int(round(self.rdp_host.height() * dpr)))
        win = self.window()
        if _IS_WINDOWS and win is not None:
            try:
                main_hwnd = int(win.winId())
                cx0, cy0 = win32gui.ClientToScreen(main_hwnd, (0, 0))
                rel = self.rdp_host.mapTo(win, QPoint(0, 0))
                sx = int(round(cx0 + rel.x() * dpr))
                sy = int(round(cy0 + rel.y() * dpr))
                return (sx, sy, w, h, scale)
            except Exception:
                pass
        g = self.rdp_host.mapToGlobal(QPoint(0, 0))
        return (int(round(g.x() * dpr)), int(round(g.y() * dpr)), w, h, scale)

    def _connect_windows(self) -> None:
        self._body_stack.setCurrentWidget(self.rdp_host)
        if not _RDP_HOST_EXE.exists():
            self._set_state("Falta RdpHost.exe", Colors.DANGER)
            self._show_error(f"No se encontró el motor embebido: {_RDP_HOST_EXE}")
            return

        domain, username = split_rdp_user(self.conn)
        if self.conn.full_username and self.conn.password:
            threading.Thread(
                target=register_windows_credential,
                args=(self.conn.host, self.conn.full_username, self.conn.password),
                daemon=True,
            ).start()

        env = os.environ.copy()
        env["CRDP_HOST"] = self.conn.host.strip()
        env["CRDP_PORT"] = str(int(self.conn.port or 3389))
        env["CRDP_USER"] = username
        env["CRDP_DOMAIN"] = domain
        env["CRDP_PASS"] = self.conn.password or ""
        env["CRDP_CLIPBOARD"] = "1" if self.conn.redirect_clipboard else "0"
        env["CRDP_DRIVES"] = "1" if self.conn.redirect_drives else "0"
        env["CRDP_SMART_SIZING"] = "1"

        win = self.window()
        owner_hwnd = int(win.winId()) if win is not None else int(self.rdp_host.winId())
        init_x, init_y, init_w, init_h, init_scale = self._compute_screen_rect()
        if init_w < 300 or init_h < 240:
            init_w, init_h = 1024, 700
        env["CRDP_INIT_X"] = str(init_x)
        env["CRDP_INIT_Y"] = str(init_y)
        env["CRDP_INIT_W"] = str(init_w)
        env["CRDP_INIT_H"] = str(init_h)
        env["CRDP_INIT_SCALE"] = str(init_scale)

        self._set_state("Conectando...", Colors.WARNING)
        self.store.mark_connected(self.conn.id)

        try:
            self._proc = subprocess.Popen(
                [str(_RDP_HOST_EXE), "--owner", str(owner_hwnd)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=_CREATE_NO_WINDOW,
            )
            self._last_sent_rect = (0, 0, 0, 0, 0)
            q: queue.Queue[Optional[str]] = queue.Queue(maxsize=128)
            self._cmd_queue = q
            threading.Thread(target=self._write_stdin_loop, args=(self._proc, q), daemon=True).start()
            threading.Thread(target=self._read_stdout, args=(self._proc,), daemon=True).start()
        except Exception as exc:
            self._set_state("Error", Colors.DANGER)
            self._show_error(f"No se pudo iniciar la sesión embebida: {exc}")

    def _connect_unix(self) -> None:
        platform_name = (QGuiApplication.platformName() or "").lower()
        can_embed_x11 = _IS_LINUX and platform_name in ("xcb", "x11") and bool(os.environ.get("DISPLAY"))
        kind, binary = detect_unix_rdp_client(prefer_embeddable=can_embed_x11)
        self._unix_engine = kind

        if kind == "none":
            self._body_stack.setCurrentWidget(self._info_panel)
            self._set_state("Falta cliente RDP", Colors.DANGER)
            if _IS_MACOS:
                self.lbl_info_title.setText("Instalá un motor RDP en macOS")
                self.lbl_info_body.setText(
                    "Crashing-RDP usa FreeRDP o Microsoft Windows App en macOS.\n\n"
                    "Opción 1 (recomendada, login automático y resolución dinámica):\n"
                    "  brew install freerdp\n\n"
                    "Opción 2: instalá 'Windows App' (Microsoft) gratis desde la Mac App Store.\n\n"
                    "Cuando termines, hacé clic en Reconectar."
                )
            else:
                self.lbl_info_title.setText("Instalá FreeRDP para escritorio embebido en Linux")
                self.lbl_info_body.setText(
                    "Para abrir escritorios RDP embebidos dentro de esta pestaña, instalá FreeRDP:\n\n"
                    "• Ubuntu / Debian:  sudo apt install freerdp2-x11   (o freerdp3-x11)\n"
                    "• Fedora / RHEL:    sudo dnf install freerdp\n"
                    "• Arch / Manjaro:   sudo pacman -S freerdp\n\n"
                    "Cuando termines, hacé clic en Reconectar."
                )
            return

        dpr = self.devicePixelRatioF() or 1.0
        init_w = max(640, int(self.rdp_host.width() * dpr)) if self.rdp_host.width() > 200 else 1280
        init_h = max(480, int(self.rdp_host.height() * dpr)) if self.rdp_host.height() > 200 else 760

        self._set_state("Conectando...", Colors.WARNING)
        self.store.mark_connected(self.conn.id)

        if kind == "xfreerdp" and can_embed_x11:
            self._unix_embedded = True
            self._body_stack.setCurrentWidget(self.rdp_host)
            parent_wid = int(self.rdp_host.winId())
            cmd = build_freerdp_command(
                binary, self.conn, width=init_w, height=init_h, dpr=dpr, parent_wid=parent_wid
            )
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self._connected = True
                self._connected_once = True
                self._set_state("Conectado (FreeRDP embebido)", Colors.SUCCESS)
                self._thumb_timer.start()
                QTimer.singleShot(900, self._sync_size)
                QTimer.singleShot(4500, lambda: self.capture_thumbnail(manual=False))
                threading.Thread(target=self._watch_unix_proc, args=(self._proc,), daemon=True).start()
            except Exception as exc:
                self._set_state("Error", Colors.DANGER)
                self._show_error(f"No se pudo iniciar FreeRDP embebido: {exc}")
            return

        self._body_stack.setCurrentWidget(self._info_panel)
        if kind in ("sdl-freerdp", "xfreerdp", "wlfreerdp"):
            cmd = build_freerdp_command(binary, self.conn, width=init_w, height=init_h, dpr=dpr)
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self._connected = True
                self._connected_once = True
                engine_lbl = Path(binary).name
                self._set_state(f"Conectado ({engine_lbl})", Colors.SUCCESS)
                self.lbl_info_title.setText(f"Sesión activa · {self.conn.name or self.conn.host}")
                self.lbl_info_body.setText(
                    f"Conectado a {self.conn.display_address} usando {engine_lbl} "
                    f"con resolución dinámica y portapapeles.\n"
                    f"Cerrá esta pestaña o presioná Desconectar en el menú para finalizar la sesión."
                )
                threading.Thread(target=self._watch_unix_proc, args=(self._proc,), daemon=True).start()
            except Exception as exc:
                self._set_state("Error", Colors.DANGER)
                self._show_error(f"No se pudo iniciar {Path(binary).name}: {exc}")
            return

        try:
            sess = launch_native_rdp(self.conn, embedded=False, width=init_w, height=init_h)
            self._proc = sess.process
            self._temp_rdp_file = sess.rdp_file
            self._connected = True
            self._connected_once = True
            app_name = Path(binary).stem if binary else "Cliente RDP"
            self._set_state(f"Abierto en {app_name}", Colors.SUCCESS)
            self.lbl_info_title.setText(f"Sesión abierta en {app_name}")
            self.lbl_info_body.setText(
                f"Se lanzó la conexión a {self.conn.display_address} en {app_name}.\n"
                f"Podés usar el Bloc compartido, Ping, Puertos y Monitor desde esta misma pestaña."
            )
        except Exception as exc:
            self._set_state("Error", Colors.DANGER)
            self._show_error(f"No se pudo lanzar el cliente RDP: {exc}")

    def _watch_unix_proc(self, proc: subprocess.Popen) -> None:
        tail_lines: list[str] = []
        try:
            if proc.stdout:
                for line in proc.stdout:
                    txt = line.strip()
                    if txt:
                        tail_lines.append(txt)
                        if len(tail_lines) > 12:
                            tail_lines.pop(0)
            rc = proc.wait()
        except Exception:
            rc = 0
        if proc is not self._proc:
            return
        try:
            self._host_event.emit(
                {
                    "event": "unix_exit",
                    "code": rc,
                    "tail": "\n".join(tail_lines[-4:]),
                }
            )
        except RuntimeError:
            pass

    def _read_stdout(self, proc: subprocess.Popen) -> None:
        if not proc.stdout:
            return
        try:
            for line in proc.stdout:
                if proc is not self._proc:
                    break
                txt = line.strip()
                if not txt:
                    continue
                try:
                    payload = json.loads(txt)
                    if proc is self._proc:
                        self._host_event.emit(payload)
                except json.JSONDecodeError:
                    continue
                except RuntimeError:
                    break
        except Exception:
            pass

    def _write_stdin_loop(self, proc: subprocess.Popen, q: queue.Queue[Optional[str]]) -> None:
        """Background writer so Qt's GUI thread NEVER blocks on a full RdpHost stdin pipe."""
        if not proc.stdin:
            return
        try:
            while True:
                cmd = q.get()
                if cmd is None:
                    break
                if proc.poll() is not None:
                    break
                proc.stdin.write(cmd + "\n")
                proc.stdin.flush()
        except Exception:
            pass

    def _send_cmd(self, cmd: str) -> None:
        if not _IS_WINDOWS or not self._proc or self._proc.poll() is not None:
            return
        q = self._cmd_queue
        if q is not None:
            try:
                q.put_nowait(cmd)
            except queue.Full:
                pass

    def _on_host_event(self, ev: dict) -> None:
        if self._shutting_down:
            return
        kind = ev.get("event", "")
        if kind == "ready":
            self._child_hwnd = int(ev.get("hwnd") or 0)
            win = self.window()
            if win is not None and win.isMinimized():
                self.suspend_for_background()
            else:
                self._sync_size()
        elif kind == "focus_changed":
            self._remote_focused = bool(ev.get("remote"))
            self._style_kbd_button()
        elif kind == "drag_enter":
            self._set_drag_visual(True, int(ev.get("count") or 1))
        elif kind == "drag_leave":
            self._set_drag_visual(False)
        elif kind == "files_dropped":
            self._set_drag_visual(False)
            raw_paths = ev.get("paths") or []
            if isinstance(raw_paths, list) and raw_paths:
                self._start_file_transfer([str(p) for p in raw_paths])
        elif kind == "connecting":
            self._set_state("Conectando...", Colors.WARNING)
        elif kind == "connected":
            self._connected = True
            self._connected_once = True
            self.error_bar.setVisible(False)
            self._set_state("Conectado", Colors.SUCCESS)
            self._thumb_timer.start()
            QTimer.singleShot(800, self._sync_size)
            QTimer.singleShot(4500, lambda: self.capture_thumbnail(manual=False))
        elif kind == "login_complete":
            self._connected = True
            self._set_state("Conectado", Colors.SUCCESS)
            QTimer.singleShot(900, self._sync_size)
            QTimer.singleShot(2500, lambda: self.capture_thumbnail(manual=False))
        elif kind == "captured":
            self.store.set_thumbnail_saved(self.conn.id)
            self.thumbnail_captured.emit(self.conn.id)
            if self._manual_capture_pending:
                self._manual_capture_pending = False
                self._set_state("Miniatura guardada", Colors.CYAN)
                QTimer.singleShot(1500, lambda: self._set_state("Conectado", Colors.SUCCESS))
        elif kind == "disconnected":
            self._connected = False
            self._remote_focused = False
            self._style_kbd_button()
            self._thumb_timer.stop()
            reason = int(ev.get("reason") or 0)
            self._stop_host()
            self._set_state("Desconectado", Colors.TEXT_MUTED)
            # Sign Off inside server (reason 2 = remote logoff, 3 = server ended session, 1 = local close)
            # closes the RDP tab automatically when a live session had been established.
            if self._connected_once and reason in (1, 2, 3):
                QTimer.singleShot(
                    0,
                    lambda sid=self.conn.id: self.session_closed.emit(sid) if not self._shutting_down else None,
                )
                return
            self._body_stack.setCurrentWidget(self._info_panel)
            self.lbl_info_title.setText(f"Sesión desconectada · {self.conn.name or self.conn.host}")
            if reason not in (1, 2):
                msg = _DISCONNECT_REASONS.get(reason, f"Sesión finalizada (código {reason}).")
                self.lbl_info_body.setText(f"{msg}\n\nPodés usar Reconectar o abrir las herramientas del panel lateral.")
                self._show_error(msg)
                if reason in _AUTH_CODES and not self._connected_once:
                    QTimer.singleShot(150, lambda m=msg: self._prompt_and_reconnect(m))
            else:
                self.lbl_info_body.setText(
                    f"La sesión RDP con {self.conn.display_address} finalizó.\n\n"
                    "Hacé clic en Reconectar para volver a conectar o cambiá a otra herramienta."
                )
        elif kind == "unix_exit":
            self._connected = False
            self._remote_focused = False
            self._style_kbd_button()
            self._thumb_timer.stop()
            rc = int(ev.get("code") or 0)
            tail = str(ev.get("tail") or "")
            tail_low = tail.lower()
            self._set_state("Desconectado", Colors.TEXT_MUTED)
            if rc not in (0, 12, 13, 15, -15):
                if "logon_failure" in tail_low or "authentication" in tail_low or "credssp" in tail_low or rc in (131, 132):
                    msg = "Error de autenticación RDP: verificá usuario y clave."
                    self._show_error(msg)
                    QTimer.singleShot(150, lambda: self._prompt_and_reconnect(msg))
                elif tail:
                    self._show_error(f"Sesión RDP finalizada (código {rc}): {tail.splitlines()[-1][:160]}")
        elif kind == "fatal":
            self._connected = False
            self._thumb_timer.stop()
            self._set_state("Error RDP", Colors.DANGER)
            self._show_error(f"Error crítico RDP (código {ev.get('code')}).")
        elif kind == "error":
            self._connected = False
            self._set_state("Error", Colors.DANGER)
            self._show_error(str(ev.get("message") or "Error al conectar."))

    def _sync_size(self) -> None:
        if self._shutting_down or not self._proc or self._proc.poll() is not None:
            return
        if not self.isVisible():
            return
        win = self.window()
        if win is not None and win.isMinimized():
            return
        if self._offscreen_minimized:
            self._offscreen_minimized = False
            if _IS_WINDOWS:
                self._send_cmd("RESTORE_ONSCREEN")
        if _IS_WINDOWS:
            try:
                sig = self._compute_screen_rect()
                sx, sy, sw, sh, _scale = sig
                if sx <= -20000 or sy <= -20000:
                    return
                if sw > 80 and sh > 80 and sig != self._last_sent_rect:
                    self._last_sent_rect = sig
                    if self._child_hwnd:
                        try:
                            ctypes.windll.user32.SetWindowPos(
                                ctypes.c_void_p(self._child_hwnd),
                                None,
                                sx,
                                sy,
                                sw,
                                sh,
                                0x0004 | 0x0010 | 0x4000,
                            )
                        except Exception:
                            pass
                    self._send_cmd(f"RECT:{sx},{sy},{sw},{sh},{_scale}")
            except Exception:
                pass
        elif self._unix_embedded:
            dpr = self.devicePixelRatioF() or 1.0
            w = int(self.rdp_host.width() * dpr)
            h = int(self.rdp_host.height() * dpr)
            if w > 80 and h > 80:
                _x11_resize_children(int(self.rdp_host.winId()), w, h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._resize_sync_timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._last_sent_rect = (0, 0, 0, 0, 0)
        self._resize_sync_timer.start()

    def set_ax_visible(self, visible: bool) -> None:
        if not visible:
            self.release_remote_keyboard()
            self._clip_poll_timer.stop()
            self._thumb_timer.stop()
        else:
            if not self._clip_poll_timer.isActive():
                self._clip_poll_timer.start()
            if self._connected and not self._thumb_timer.isActive():
                self._thumb_timer.start()
        if not self._proc or self._proc.poll() is not None:
            return
        if _IS_WINDOWS:
            # ShowWindowAsync NEVER blocks Qt's GUI thread (SW_SHOWNA=8 avoids focus tug-of-war)
            if self._child_hwnd:
                try:
                    ctypes.windll.user32.ShowWindowAsync(
                        ctypes.c_void_p(self._child_hwnd),
                        8 if visible else win32con.SW_HIDE,
                    )
                except Exception:
                    pass
            self._send_cmd("SHOW" if visible else "HIDE")
        if visible:
            self._last_sent_rect = (0, 0, 0, 0, 0)
            self._resize_sync_timer.start()

    def capture_thumbnail(self, manual: bool = False) -> bool:
        if self._shutting_down or not self._proc or self._proc.poll() is not None or not self.isVisible():
            return False
        win = self.window()
        if not manual and win is not None:
            # Never invoke PrintWindow on a minimized DirectX RDP surface
            if win.isMinimized():
                return False
        target = self.store.thumbnail_path(self.conn)
        if _IS_WINDOWS:
            self._manual_capture_pending = manual
            self._send_cmd(f"CAPTURE:{target}")
            return True

        if self._unix_embedded:
            try:
                screen = self.screen() or QGuiApplication.primaryScreen()
                if screen is not None:
                    pm = screen.grabWindow(int(self.rdp_host.winId()))
                    if not pm.isNull() and pm.width() >= 100 and pm.height() >= 80:
                        scaled = pm.scaled(
                            640,
                            360,
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                        if scaled.save(str(target), "PNG"):
                            self.store.set_thumbnail_saved(self.conn.id)
                            self.thumbnail_captured.emit(self.conn.id)
                            if manual:
                                self._set_state("Miniatura guardada", Colors.CYAN)
                                QTimer.singleShot(
                                    1500, lambda: self._set_state("Conectado (FreeRDP embebido)", Colors.SUCCESS)
                                )
                            return True
            except Exception:
                pass
        return False

    def _prompt_credentials(self, reason: str) -> bool:
        self.release_remote_keyboard()
        was_ax = bool(self._child_hwnd) and self.isVisible()
        if was_ax:
            self.set_ax_visible(False)
        dlg = _QuickCredentialsDialog(self.conn, reason=reason, parent=self)
        if not dlg.exec():
            if was_ax and self._proc and self._proc.poll() is None:
                self.set_ax_visible(True)
            return False
        self.conn.username = dlg.ed_user.text().strip()
        self.conn.domain = ""
        self.conn.password = dlg.ed_pass.text()
        self.conn.remember_credentials = dlg.chk_save.isChecked()
        self.store.upsert(self.conn)
        self.credentials_updated.emit(self.conn.id)
        return True

    def _prompt_and_reconnect(self, reason: str) -> None:
        if self._shutting_down:
            return
        if self._prompt_credentials(reason):
            self.connect_rdp(prompt_if_empty=False)

    def _allow_host_foreground(self) -> None:
        if not _IS_WINDOWS or not self._proc or self._proc.poll() is not None:
            return
        try:
            ctypes.windll.user32.AllowSetForegroundWindow(int(self._proc.pid))
        except Exception:
            pass

    def _dispatch_cad(self) -> None:
        if self._shutting_down:
            return
        self._allow_host_foreground()
        self._send_cmd("SEND_CAD")

    def _send_cad(self) -> None:
        if self._shutting_down:
            return
        self._allow_host_foreground()
        QTimer.singleShot(20, self._dispatch_cad)

    def _open_remote_taskmgr(self) -> None:
        if self._shutting_down:
            return
        if self._child_hwnd and self.isVisible():
            self.set_ax_visible(True)
        self._allow_host_foreground()
        QTimer.singleShot(120, lambda: self._send_cmd("SEND_TASKMGR") if not self._shutting_down else None)

    def _open_send_message_dialog(self) -> None:
        if self._shutting_down:
            return
        self.release_remote_keyboard()
        was_ax = bool(self._child_hwnd) and self.isVisible()
        if was_ax:
            self.set_ax_visible(False)
        try:
            dlg = SendUserMessageDialog(
                self.conn,
                on_open_remote_taskmgr=self._open_remote_taskmgr,
                parent=self.window(),
            )
            dlg.exec()
            dlg.deleteLater()
        finally:
            if was_ax and not self._shutting_down and self._proc and self._proc.poll() is None:
                self.set_ax_visible(True)

    def _open_menu(self) -> None:
        self.release_remote_keyboard()
        menu = QMenu(self)

        def _add(icon_obj, text: str, cb) -> None:
            act = menu.addAction(icon_obj, text)
            act.setData(cb)

        _add(svg_icon("activity", Colors.CYAN, 14), "Ping", lambda: self.ping_requested.emit(self.conn.id))
        _add(svg_icon("shield", Colors.SUCCESS, 14), "Puertos", lambda: self.ports_requested.emit(self.conn.id))
        _add(svg_icon("cpu", Colors.WARNING, 14), "Monitor", lambda: self.monitor_requested.emit(self.conn.id))
        _add(svg_icon("search", Colors.ACCENT, 14), "Buscar archivos", lambda: self.search_requested.emit(self.conn.id))
        menu.addSeparator()
        if _IS_WINDOWS:
            _add(svg_icon("keyboard", Colors.ACCENT, 14), "Menú Inicio remoto (Tecla Windows)", lambda: self._send_cmd("SEND_WIN_KEY"))
            _add(svg_icon("maximize", Colors.TEXT_PRIMARY, 14), "Ajustar resolución", lambda: self._send_cmd("FIT"))
            _add(svg_icon("monitor", Colors.TEXT_PRIMARY, 14), "Pantalla completa", lambda: self._send_cmd("FULLSCREEN"))
        else:
            _add(svg_icon("maximize", Colors.TEXT_PRIMARY, 14), "Ajustar resolución", self._sync_size)
        _add(svg_icon("tag", Colors.ACCENT, 14), "Renombrar alias...", lambda: self.rename_requested.emit(self.conn.id))
        _add(svg_icon("edit", Colors.TEXT_SECONDARY, 14), "Cambiar credenciales", lambda: self._prompt_and_reconnect(""))
        ext_lbl = "Abrir en mstsc.exe aparte" if _IS_WINDOWS else "Abrir en ventana RDP aparte"
        _add(svg_icon("external", Colors.TEXT_SECONDARY, 14), ext_lbl, lambda: launch_native_rdp(self.conn, embedded=False))
        menu.addSeparator()
        _add(svg_icon("plug", Colors.DANGER, 14), "Desconectar", self.disconnect_rdp)
        chosen = menu.exec(self.btn_more.mapToGlobal(QPoint(0, self.btn_more.height() + 4)))
        cb = chosen.data() if chosen is not None else None
        menu.deleteLater()
        if callable(cb):
            QTimer.singleShot(0, lambda f=cb: f() if not self._shutting_down else None)

    def disconnect_rdp(self) -> None:
        self.release_remote_keyboard()
        self._stop_host()
        self._thumb_timer.stop()
        self._connected = False
        self._set_state("Desconectado", Colors.TEXT_MUTED)
        self.lbl_info_title.setText(f"Sesión desconectada · {self.conn.name or self.conn.host}")
        self.lbl_info_body.setText(
            f"Se desconectó la sesión RDP de {self.conn.display_address}.\n\n"
            "Hacé clic en Reconectar para volver a abrirla."
        )
        self._body_stack.setCurrentWidget(self._info_panel)

    def _stop_host(self) -> Optional[subprocess.Popen]:
        self._thumb_timer.stop()
        self._resize_sync_timer.stop()
        proc = self._proc
        q = self._cmd_queue
        rdp_file = self._temp_rdp_file
        child_hwnd = self._child_hwnd
        self._proc = None
        self._cmd_queue = None
        self._temp_rdp_file = None
        self._child_hwnd = 0

        if _IS_WINDOWS and child_hwnd:
            try:
                ctypes.windll.user32.ShowWindowAsync(
                    ctypes.c_void_p(child_hwnd),
                    win32con.SW_HIDE,
                )
            except Exception:
                pass

        if q is not None:
            while q.qsize() >= 120:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
            for item in ("QUIT", None):
                try:
                    q.put_nowait(item)
                except queue.Full:
                    pass

        if proc and proc.poll() is None:
            if not _IS_WINDOWS:
                try:
                    proc.terminate()
                except Exception:
                    pass

            def _reap_async(p: subprocess.Popen, tmp_file: Optional[Path]) -> None:
                try:
                    p.wait(timeout=1.5)
                except Exception:
                    try:
                        p.terminate()
                    except Exception:
                        pass
                    try:
                        p.wait(timeout=0.5)
                    except Exception:
                        try:
                            p.kill()
                        except Exception:
                            pass
                if tmp_file and tmp_file.exists():
                    try:
                        tmp_file.unlink()
                    except OSError:
                        pass

            threading.Thread(target=_reap_async, args=(proc, rdp_file), daemon=True).start()
        elif rdp_file and rdp_file.exists():
            try:
                rdp_file.unlink()
            except OSError:
                pass
        return proc

    def _set_state(self, text: str, color: str) -> None:
        if self._shutting_down:
            return
        try:
            self.lbl_dot.setStyleSheet(f"color: {color}; font-size: 11px;")
            self.lbl_status.setText(f"{self.conn.display_address} · {text}")
        except RuntimeError:
            pass

    def _show_error(self, msg: str) -> None:
        if self._shutting_down:
            return
        try:
            self.lbl_error.setText(msg)
            self.error_bar.setVisible(True)
        except RuntimeError:
            pass

    def suspend_for_background(self) -> None:
        """Unloads Win32 hooks and pauses timers while minimized; keeps RDP alive off-screen unless suspend toggle is checked."""
        self.release_remote_keyboard()
        self._thumb_timer.stop()
        self._clip_poll_timer.stop()
        if self.btn_suspend_min.isChecked():
            self._suspended_hidden = True
            self._offscreen_minimized = False
            if _IS_WINDOWS:
                if self._child_hwnd:
                    try:
                        ctypes.windll.user32.ShowWindowAsync(
                            ctypes.c_void_p(self._child_hwnd),
                            win32con.SW_HIDE,
                        )
                    except Exception:
                        pass
                self._send_cmd("HIDE")
        else:
            self._suspended_hidden = False
            self._offscreen_minimized = True
            if _IS_WINDOWS:
                if self._child_hwnd:
                    try:
                        ctypes.windll.user32.SetWindowPos(
                            ctypes.c_void_p(self._child_hwnd),
                            None,
                            -32000,
                            -32000,
                            0,
                            0,
                            0x0001 | 0x0004 | 0x0010 | 0x4000,
                        )
                    except Exception:
                        pass
                self._send_cmd("MINIMIZE_OFFSCREEN")

    def resume_from_background(self, is_active_tab: bool) -> None:
        """Restores owned RdpHost overlay, timers, and hooks cleanly when restored from minimized."""
        if not self._clip_poll_timer.isActive():
            self._clip_poll_timer.start()
        was_hidden = self._suspended_hidden
        was_offscreen = self._offscreen_minimized
        self._suspended_hidden = False
        self._offscreen_minimized = False
        if is_active_tab:
            if self._proc and self._proc.poll() is None:
                if was_hidden:
                    self.set_ax_visible(True)
                else:
                    if was_offscreen and _IS_WINDOWS:
                        self._send_cmd("RESTORE_ONSCREEN")
                    if self._connected and not self._thumb_timer.isActive():
                        self._thumb_timer.start()
                    self._last_sent_rect = (0, 0, 0, 0, 0)
                    self._sync_size()
                    self._resize_sync_timer.start()
                if self._connected and _IS_WINDOWS:
                    self._send_cmd("RESUME_HOOKS")
        elif _IS_WINDOWS and self._child_hwnd:
            try:
                ctypes.windll.user32.ShowWindowAsync(
                    ctypes.c_void_p(self._child_hwnd),
                    win32con.SW_HIDE,
                )
            except Exception:
                pass

    def shutdown(self) -> Optional[subprocess.Popen]:
        self._shutting_down = True
        try:
            self.release_remote_keyboard()
        except Exception:
            pass
        self._keepalive_timer.stop()
        self._clip_poll_timer.stop()
        self._thumb_timer.stop()
        self._resize_sync_timer.stop()
        self._transfer_hide_timer.stop()
        if self._transfer_worker is not None:
            retire_worker(
                self._transfer_worker,
                self._transfer_worker.progress_updated,
                self._transfer_worker.transfer_finished,
            )
            self._transfer_worker = None
        if self._filter_installed:
            app = QApplication.instance()
            if app is not None:
                try:
                    app.removeEventFilter(self)
                except Exception:
                    pass
            self._filter_installed = False
        try:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.dataChanged.disconnect(self._on_clipboard_changed)
        except Exception:
            pass
        return self._stop_host()

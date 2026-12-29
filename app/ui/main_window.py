"""Main frameless Antigravity-styled window with pinned Inicio tab + embedded RDP tabs."""

from __future__ import annotations

from copy import deepcopy
import ctypes
import logging
from pathlib import Path
import sys
import threading
import time
from typing import Optional
import uuid

from PySide6.QtCore import QEvent, QRect, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut

_IS_WINDOWS = sys.platform == "win32"
if _IS_WINDOWS:
    from ctypes import wintypes
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizeGrip,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import set_language, tr
from app.core.models import ServerConnection
from app.core.settings import AppSettings
from app.core.storage import ConnectionStore
from app.core.thread_utils import retire_worker
from app.core.version import APP_VERSION
from app.services.app_updater import (
    CheckUpdateWorker,
    ReleaseInfo,
    consume_pending_update_summary,
)
from app.services.default_rdp_app import (
    is_default_rdp_app,
    open_windows_default_apps,
    register_as_default_rdp_app,
    unregister_default_rdp_app,
)
from app.services.rdp_launcher import launch_native_rdp
from app.ui.theme import Colors, apply_theme, build_app_icon, save_themed_ico, svg_icon
from app.ui.views.alerts_view import AlertsView
from app.ui.views.dashboard_view import DashboardView
from app.ui.views.file_search_view import FileSearchView
from app.ui.views.monitor_view import MonitorView
from app.ui.views.ping_view import PingView
from app.ui.views.ports_view import PortsView
from app.ui.views.powershell_view import PowerShellView
from app.ui.views.status_board_view import StatusBoardView
from app.ui.widgets.chrome_tab_strip import ChromeWorkspaceTabs
from app.ui.widgets.frost_snow_overlay import FrostSnowOverlay
from app.ui.widgets.profile_dialog import ProfileTransferDialog
from app.ui.widgets.rdp_tab import EmbeddedRdpTab
from app.ui.widgets.vnc_tab import EmbeddedVncTab
from app.ui.widgets.server_dialog import ServerDialog
from app.ui.widgets.sidebar import CollapsibleSidebar
from app.ui.widgets.titlebar import AntigravityTitleBar
from app.ui.widgets.update_dialog import PostUpdateSummaryDialog, UpdateDialog
from app.ui.widgets.user_guide_dialog import UserGuideDialog


_WM_NCHITTEST = 0x0084
_HTLEFT = 10
_HTRIGHT = 11
_HTTOP = 12
_HTTOPLEFT = 13
_HTTOPRIGHT = 14
_HTBOTTOM = 15
_HTBOTTOMLEFT = 16
_HTBOTTOMRIGHT = 17
_RESIZE_MARGIN = 6
_LOG = logging.getLogger("crashing_rdp")


class MainWindow(QMainWindow):
    """Frameless Antigravity-inspired desktop window with Tab 0 (Inicio) + RDP tabs."""

    def __init__(
        self,
        store: ConnectionStore,
        settings: Optional[AppSettings] = None,
        initial_rdp_conn: Optional[ServerConnection] = None,
    ) -> None:
        super().__init__()
        self.store = store
        self.settings = settings or AppSettings()
        self._selected_server_id: Optional[str] = None
        self._rdp_tabs: dict[str, QWidget] = {}
        self._retiring_rdp_tabs: list[QWidget] = []
        self._update_check_worker: Optional[CheckUpdateWorker] = None
        self._manual_update_check = False
        self._pending_release: Optional[ReleaseInfo] = None
        self._last_home_section = "dashboard"
        self._dashboard_dirty = False
        self._normal_geometry: Optional[list[int]] = None
        self._restore_maximized: bool = bool(self.settings.window_maximized)
        self._hicon_big: int = 0
        self._hicon_small: int = 0
        self._active_ico_path: Optional[Path] = None
        self._dirty_theme_views: set = set()
        self._nav_seq: int = 0
        self._icon_sync_gen: int = 0
        self._icon_sync_lock = threading.Lock()
        self._screen_signal_connected: bool = False

        self.setWindowTitle(f"Crashing-RDP {APP_VERSION}")
        self.setWindowIcon(build_app_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        if not _IS_WINDOWS:
            self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMinimumSize(780, 560)
        self._restore_window_geometry()

        root_widget = QWidget()
        root_widget.setObjectName("AppRoot")
        self.setCentralWidget(root_widget)

        outer = QVBoxLayout(root_widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Custom Antigravity titlebar
        self.titlebar = AntigravityTitleBar(self)
        self.titlebar.toggle_sidebar_clicked.connect(self._toggle_sidebar)
        self.titlebar.search_changed.connect(self._on_search_changed)
        self.titlebar.add_server_clicked.connect(self.open_add_server_dialog)
        self.titlebar.profile_clicked.connect(self.open_profile_transfer)
        self.titlebar.guide_clicked.connect(self.open_user_guide)
        self.titlebar.check_updates_clicked.connect(lambda: self.check_for_app_updates(manual=True))
        self.titlebar.update_pill_clicked.connect(self._on_update_pill_clicked)
        self.titlebar.default_rdp_clicked.connect(self.manage_default_rdp_app)
        self.titlebar.language_changed.connect(self._on_language_changed)
        self.titlebar.theme_changed.connect(self._on_theme_changed)
        self.titlebar.accent_changed.connect(self._on_accent_changed)
        self.titlebar.minimize_clicked.connect(self.showMinimized)
        self.titlebar.maximize_clicked.connect(self._toggle_maximize)
        self.titlebar.close_clicked.connect(self.close)
        outer.addWidget(self.titlebar)

        # Horizontal body: Collapsible Sidebar + Top-Level Tabbed Workspace
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.sidebar = CollapsibleSidebar(self)
        self.sidebar.set_expanded_immediate(self.settings.sidebar_expanded)
        self.sidebar.navigate_requested.connect(self._navigate)
        self.sidebar.server_selected.connect(self._on_server_selected)
        self.sidebar.connect_server_requested.connect(self._connect_rdp)
        self.sidebar.edit_server_requested.connect(self._edit_server)
        self.sidebar.rename_server_requested.connect(self._rename_server)
        body.addWidget(self.sidebar)

        content_wrap = QWidget()
        content_wrap.setObjectName("ContentArea")
        cw_lay = QVBoxLayout(content_wrap)
        cw_lay.setContentsMargins(0, 0, 0, 0)
        cw_lay.setSpacing(0)

        self._translucency_timer = QTimer(self)
        self._translucency_timer.setSingleShot(True)
        self._translucency_timer.setInterval(80)
        self._translucency_timer.timeout.connect(self._sync_window_translucency)

        self._icon_sync_timer = QTimer(self)
        self._icon_sync_timer.setSingleShot(True)
        self._icon_sync_timer.setInterval(180)
        self._icon_sync_timer.timeout.connect(self._apply_themed_window_icon)

        # Top-level Chrome-style draggable tabs with collapsible groups: Tab 0 = Inicio (pinned), Tab 1..N = RDP Sessions
        self.workspace_tabs = ChromeWorkspaceTabs(self)
        self.workspace_tabs.set_before_switch_hook(self._prepare_rdp_tab_switch)
        self.workspace_tabs.tabCloseRequested.connect(self._close_workspace_tab)
        self.workspace_tabs.currentChanged.connect(self._on_workspace_tab_changed)

        # Tab 0: Home stack (Conexiones eager; secondary views instantiated lazily on first access)
        self.home_stack = QStackedWidget()
        self.dashboard_view = DashboardView(self.store, self)
        self._status_board_view: Optional[StatusBoardView] = None
        self._ping_view: Optional[PingView] = None
        self._ports_view: Optional[PortsView] = None
        self._monitor_view: Optional[MonitorView] = None
        self._search_view: Optional[FileSearchView] = None
        self._alerts_view: Optional[AlertsView] = None
        self._powershell_view: Optional[PowerShellView] = None

        self.home_stack.addWidget(self.dashboard_view)     # 0

        self.workspace_tabs.addTab(
            self.home_stack,
            svg_icon("grid", Colors.ACCENT, 14),
            tr(" Inicio", " Home"),
        )

        cw_lay.addWidget(self.workspace_tabs, 1)

        # Subtle bottom-right corner grip
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 2, 2)
        grip_row.addStretch(1)
        grip = QSizeGrip(self)
        grip.setFixedSize(12, 12)
        grip_row.addWidget(grip)
        cw_lay.addLayout(grip_row)

        body.addWidget(content_wrap, 1)
        outer.addLayout(body, 1)

        # Frost Throne full-width bottom snowfall + snowbank overlay (HUD only, never over RDP tabs)
        self.frost_overlay = FrostSnowOverlay(root_widget)

        self._wire_signals()

        # Keyboard shortcuts
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._toggle_sidebar)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.open_add_server_dialog)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._on_ctrl_f)
        QShortcut(QKeySequence("F1"), self, activated=self.open_user_guide)

        self._sync_all_views()
        self._sync_window_translucency()
        self._sync_frost_overlay()

        self._startup_ping_timer = QTimer(self)
        self._startup_ping_timer.setSingleShot(True)
        self._startup_ping_timer.timeout.connect(self.dashboard_view.check_all_statuses)
        self._startup_ping_timer.start(450)

        self._startup_wu_timer = QTimer(self)
        self._startup_wu_timer.setSingleShot(True)
        self._startup_wu_timer.timeout.connect(self.dashboard_view.check_all_updates)
        self._startup_wu_timer.start(1200)

        QTimer.singleShot(550, self._show_post_update_summary_if_any)
        QTimer.singleShot(1500, self._ensure_alerts_if_scheduled)

        self._startup_app_update_timer = QTimer(self)
        self._startup_app_update_timer.setSingleShot(True)
        self._startup_app_update_timer.timeout.connect(lambda: self.check_for_app_updates(manual=False))
        self._startup_app_update_timer.start(2400)

        if initial_rdp_conn is not None:
            QTimer.singleShot(280, lambda c=initial_rdp_conn: self._open_external_rdp_target(c))

    def nativeEvent(self, eventType, message):
        """Enables native Windows edge & corner resizing on the frameless window."""
        if _IS_WINDOWS and eventType == b"windows_generic_MSG" and not self.isMaximized():
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == _WM_NCHITTEST:
                x = ctypes.c_short(msg.lParam & 0xFFFF).value
                y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                dpr = self.devicePixelRatioF() or 1.0
                geo = self.frameGeometry()
                left = int(geo.left() * dpr)
                top = int(geo.top() * dpr)
                right = int((geo.left() + geo.width()) * dpr)
                bottom = int((geo.top() + geo.height()) * dpr)
                m = int(_RESIZE_MARGIN * dpr)

                on_left = x < left + m
                on_right = x >= right - m
                on_top = y < top + m
                on_bottom = y >= bottom - m

                if on_top and on_left:
                    return True, _HTTOPLEFT
                if on_top and on_right:
                    return True, _HTTOPRIGHT
                if on_bottom and on_left:
                    return True, _HTBOTTOMLEFT
                if on_bottom and on_right:
                    return True, _HTBOTTOMRIGHT
                if on_left:
                    return True, _HTLEFT
                if on_right:
                    return True, _HTRIGHT
                if on_top:
                    return True, _HTTOP
                if on_bottom:
                    return True, _HTBOTTOM
        return super().nativeEvent(eventType, message)

    def _edges_at(self, pos) -> Qt.Edge:
        edges = Qt.Edge(0)
        if pos.x() <= _RESIZE_MARGIN:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - _RESIZE_MARGIN:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= _RESIZE_MARGIN:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - _RESIZE_MARGIN:
            edges |= Qt.Edge.BottomEdge
        return edges

    def event(self, ev):
        if not _IS_WINDOWS and not self.isMaximized():
            et = ev.type()
            if et == QEvent.Type.HoverMove:
                edges = self._edges_at(ev.position().toPoint())
                if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeBDiagCursor)
                elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeVerCursor)
                else:
                    self.unsetCursor()
            elif et == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                edges = self._edges_at(ev.position().toPoint())
                if edges:
                    wh = self.windowHandle()
                    if wh is not None and wh.startSystemResize(edges):
                        return True
        return super().event(ev)

    def _wire_signals(self) -> None:
        self.dashboard_view.add_server_requested.connect(self.open_add_server_dialog)
        self.dashboard_view.connect_requested.connect(self._connect_rdp)
        self.dashboard_view.connect_external_requested.connect(self._connect_external)
        self.dashboard_view.ping_requested.connect(self._open_ping_for)
        self.dashboard_view.ports_requested.connect(self._open_ports_for)
        self.dashboard_view.monitor_requested.connect(self._open_monitor_for)
        self.dashboard_view.search_requested.connect(self._open_search_for)
        self.dashboard_view.favorite_toggled.connect(self._toggle_favorite)
        self.dashboard_view.pin_monitor_toggled.connect(self._toggle_pin_monitor)
        self.dashboard_view.rename_requested.connect(self._rename_server)
        self.dashboard_view.edit_requested.connect(self._edit_server)
        self.dashboard_view.duplicate_requested.connect(self._duplicate_server)
        self.dashboard_view.delete_requested.connect(self._delete_server)
        self.dashboard_view.server_selected.connect(self._on_server_selected)

    # -- Lazy secondary views (keeps boot fast & light; 100% attribute-compatible) --

    @property
    def status_board_view(self) -> StatusBoardView:
        if self._status_board_view is None:
            v = StatusBoardView(
                self.store,
                initial_refresh_sec=self.settings.refresh_sec,
                settings=self.settings,
                parent=self,
            )
            v.connect_requested.connect(self._connect_rdp)
            v.ping_requested.connect(self._open_ping_for)
            v.ports_requested.connect(self._open_ports_for)
            v.monitor_requested.connect(self._open_monitor_for)
            v.pins_changed.connect(self.dashboard_view.refresh)
            v.refresh_interval_changed.connect(self._on_refresh_interval_changed)
            self.home_stack.addWidget(v)
            self._status_board_view = v
            v.refresh()
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._status_board_view

    @property
    def ping_view(self) -> PingView:
        if self._ping_view is None:
            v = PingView(self)
            self.home_stack.addWidget(v)
            self._ping_view = v
            v.set_servers(self.store.all())
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._ping_view

    @property
    def ports_view(self) -> PortsView:
        if self._ports_view is None:
            v = PortsView(self)
            self.home_stack.addWidget(v)
            self._ports_view = v
            v.set_servers(self.store.all())
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._ports_view

    @property
    def monitor_view(self) -> MonitorView:
        if self._monitor_view is None:
            v = MonitorView(initial_refresh_sec=self.settings.refresh_sec, parent=self)
            v.refresh_interval_changed.connect(self._on_refresh_interval_changed)
            self.home_stack.addWidget(v)
            self._monitor_view = v
            v.set_servers(self.store.all())
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._monitor_view

    @property
    def search_view(self) -> FileSearchView:
        if self._search_view is None:
            v = FileSearchView(self)
            self.home_stack.addWidget(v)
            self._search_view = v
            v.set_servers(self.store.all())
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._search_view

    @property
    def alerts_view(self) -> AlertsView:
        if self._alerts_view is None:
            v = AlertsView(self.store, data_dir=self.settings.base_dir, parent=self)
            self.home_stack.addWidget(v)
            self._alerts_view = v
            v.set_servers(self.store.all())
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._alerts_view

    @property
    def powershell_view(self) -> PowerShellView:
        if self._powershell_view is None:
            v = PowerShellView(self)
            self.home_stack.addWidget(v)
            self._powershell_view = v
            v.set_servers(self.store.all(), active_ids=set(self._rdp_tabs.keys()))
            if hasattr(v, "refresh_language"):
                v.refresh_language()
        return self._powershell_view

    def _ensure_alerts_if_scheduled(self) -> None:
        if self._alerts_view is not None:
            return
        try:
            from app.services.alerts_engine import load_alert_config

            cfg = load_alert_config(self.settings.base_dir)
            if cfg.summary_enabled:
                _ = self.alerts_view
        except Exception:
            pass

    def _sync_all_views(self) -> None:
        servers = self.store.all()
        if not self._selected_server_id and servers:
            self._selected_server_id = servers[0].id
        self.sidebar.set_servers(servers, self._selected_server_id)
        self.sidebar.set_rdp_session_count(len(self._rdp_tabs))
        self.dashboard_view.refresh()
        if self._status_board_view is not None:
            self._status_board_view.refresh()
        if self._ping_view is not None:
            self._ping_view.set_servers(servers)
        if self._ports_view is not None:
            self._ports_view.set_servers(servers)
        if self._monitor_view is not None:
            self._monitor_view.set_servers(servers)
        if self._search_view is not None:
            self._search_view.set_servers(servers)
        if self._alerts_view is not None:
            self._alerts_view.set_servers(servers)
        if self._powershell_view is not None:
            self._powershell_view.set_servers(servers, active_ids=set(self._rdp_tabs.keys()))

    def _toggle_sidebar(self) -> None:
        self.sidebar.toggle_expanded()
        self.settings.sidebar_expanded = self.sidebar.is_expanded
        self.settings.save()
        QTimer.singleShot(210, self._after_sidebar_toggled)

    def _after_sidebar_toggled(self) -> None:
        self._sync_active_rdp_size()
        if self._status_board_view is not None and self._status_board_view.isVisible():
            self._status_board_view._reflow_tiles()

    def _on_refresh_interval_changed(self, sec: int) -> None:
        self.settings.refresh_sec = sec
        self.settings.save()
        if self._status_board_view is not None:
            self._status_board_view.set_refresh_seconds(sec)
        if self._monitor_view is not None:
            self._monitor_view.set_refresh_seconds(sec)

    def _on_theme_changed(self, theme_id: str) -> None:
        self.settings.theme = theme_id
        self.settings.save()
        self._apply_live_appearance()

    def _on_accent_changed(self, accent_id: str) -> None:
        self.settings.accent = accent_id
        # If user picks a focus color while in Matrix/Sci-Fi, keep it saved; apply immediately if in Dark/Light
        self.settings.save()
        self._apply_live_appearance()

    def _all_themeable_views(self) -> list[QWidget]:
        views: list[QWidget] = [self.dashboard_view]
        for v in (
            self._status_board_view,
            self._ping_view,
            self._ports_view,
            self._monitor_view,
            self._search_view,
            self._alerts_view,
            self._powershell_view,
        ):
            if v is not None:
                views.append(v)
        views.extend(self._rdp_tabs.values())
        return views

    def _refresh_view_theme_if_dirty(self, widget: Optional[QWidget]) -> None:
        if widget is None or widget not in self._dirty_theme_views:
            return
        self._dirty_theme_views.discard(widget)
        refresh_fn = getattr(widget, "refresh_theme", None)
        if callable(refresh_fn):
            refresh_fn()

    def _apply_live_appearance(self) -> None:
        self.setUpdatesEnabled(False)
        try:
            app = QApplication.instance()
            if app is not None:
                apply_theme(app, self.settings.theme, self.settings.accent)
            self.workspace_tabs.setTabIcon(0, svg_icon("grid", Colors.ACCENT, 14))
            self.workspace_tabs.refresh_theme()
            self.titlebar.refresh_theme()
            self.sidebar.refresh_theme()

            cur_tab = self.workspace_tabs.currentWidget()
            if self.workspace_tabs.currentIndex() == 0:
                active_view = self.home_stack.currentWidget()
            elif isinstance(cur_tab, (EmbeddedRdpTab, EmbeddedVncTab)):
                active_view = cur_tab
            else:
                active_view = None

            self._dirty_theme_views.clear()
            for view in self._all_themeable_views():
                if view is active_view:
                    refresh_fn = getattr(view, "refresh_theme", None)
                    if callable(refresh_fn):
                        refresh_fn()
                else:
                    self._dirty_theme_views.add(view)
        finally:
            self.setUpdatesEnabled(True)
            self.update()

        self._translucency_timer.start()
        self._sync_frost_overlay()
        self._apply_qt_window_icon_quick()
        self._icon_sync_timer.start()

    def _apply_qt_window_icon_quick(self) -> None:
        themed_icon = build_app_icon()
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(themed_icon)
        self.setWindowIcon(themed_icon)
        if self.windowHandle() is not None:
            self.windowHandle().setIcon(themed_icon)

    def _reapply_win32_icon_only(self) -> None:
        if _IS_WINDOWS and self._active_ico_path is not None and self._active_ico_path.exists():
            self._set_win32_window_icon_and_props(self._active_ico_path)

    def _set_win32_window_icon_and_props(self, ico_path: Path) -> None:
        if not _IS_WINDOWS:
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.LoadImageW.argtypes = [
                wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT
            ]
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.SendMessageW.restype = ctypes.c_ssize_t
            user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            user32.SetClassLongPtrW.restype = ctypes.c_ssize_t
            user32.DestroyIcon.argtypes = [wintypes.HANDLE]
            user32.DestroyIcon.restype = wintypes.BOOL
            user32.GetSystemMetrics.argtypes = [ctypes.c_int]
            user32.GetSystemMetrics.restype = ctypes.c_int

            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            WM_SETICON = 0x0080
            GCLP_HICON = -14
            GCLP_HICONSM = -34

            big_sz = max(32, int(user32.GetSystemMetrics(11)))    # SM_CXICON
            small_sz = max(16, int(user32.GetSystemMetrics(49))) # SM_CXSMICON

            hicon_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, big_sz, big_sz, LR_LOADFROMFILE)
            hicon_small = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, small_sz, small_sz, LR_LOADFROMFILE)

            if hicon_big:
                hb_val = int(hicon_big)
                user32.SendMessageW(hwnd, WM_SETICON, 1, hb_val)
                try:
                    user32.SetClassLongPtrW(hwnd, GCLP_HICON, hb_val)
                except Exception:
                    pass
                old_big = self._hicon_big
                self._hicon_big = hb_val
                if old_big and old_big != hb_val:
                    try:
                        user32.DestroyIcon(old_big)
                    except Exception:
                        pass

            if hicon_small:
                hs_val = int(hicon_small)
                user32.SendMessageW(hwnd, WM_SETICON, 0, hs_val)
                try:
                    user32.SetClassLongPtrW(hwnd, GCLP_HICONSM, hs_val)
                except Exception:
                    pass
                old_small = self._hicon_small
                self._hicon_small = hs_val
                if old_small and old_small != hs_val:
                    try:
                        user32.DestroyIcon(old_small)
                    except Exception:
                        pass

            # Update Windows 11 Taskbar IPropertyStore relaunch icon + AUMID so taskbar reflects live & pinned icon
            try:
                from win32com.propsys import propsys, pscon

                ps = propsys.SHGetPropertyStoreForWindow(hwnd)
                ps.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType("CrashingRDP.Desktop.App.2"))
                if getattr(sys, "frozen", False):
                    relaunch_cmd = f'"{sys.executable}"'
                else:
                    relaunch_cmd = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}"'
                ps.SetValue(pscon.PKEY_AppUserModel_RelaunchCommand, propsys.PROPVARIANTType(relaunch_cmd))
                ps.SetValue(pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, propsys.PROPVARIANTType("Crashing-RDP"))
                ps.SetValue(pscon.PKEY_AppUserModel_RelaunchIconResource, propsys.PROPVARIANTType(f"{ico_path},0"))
                ps.Commit()
            except Exception:
                pass
        except Exception:
            pass

    def _apply_themed_window_icon(self) -> None:
        """Syncs window, taskbar (WM_SETICON + class icon + IPropertyStore), and pinned/Desktop .lnk icons with active theme."""
        self._apply_qt_window_icon_quick()

        if not _IS_WINDOWS:
            return

        self._icon_sync_gen += 1
        gen = self._icon_sync_gen

        # Cache-busting unique filename per apply forces Windows Shell / Taskbar to reload the icon immediately
        stamp = int(time.time() * 1000) % 1_000_000
        ico_name = f"theme_icon_{Colors.CURRENT_THEME}_{Colors.CURRENT_ACCENT}_{stamp}.ico"
        ico_path = self.settings.base_dir / ico_name
        if not save_themed_ico(ico_path):
            return
        self._active_ico_path = ico_path

        self._set_win32_window_icon_and_props(ico_path)

        # Serialized background refresh of pinned Taskbar / ImplicitAppShortcuts / Desktop .lnk icons
        base_dir = self.settings.base_dir

        def _sync_shortcuts(target_ico: Path, ico_dir: Path, expected_gen: int) -> None:
            with self._icon_sync_lock:
                if expected_gen != self._icon_sync_gen:
                    return
                try:
                    import os
                    import pythoncom
                    import win32com.client

                    candidates: list[Path] = []
                    desk_dir = Path.home() / "Desktop"
                    if desk_dir.exists():
                        for lnk in desk_dir.glob("*.lnk"):
                            candidates.append(lnk)

                    appdata = os.environ.get("APPDATA", "")
                    if appdata:
                        up_dir = (
                            Path(appdata)
                            / "Microsoft"
                            / "Internet Explorer"
                            / "Quick Launch"
                            / "User Pinned"
                        )
                        tb_dir = up_dir / "TaskBar"
                        if tb_dir.exists():
                            for lnk in tb_dir.glob("*.lnk"):
                                candidates.append(lnk)
                        imp_dir = up_dir / "ImplicitAppShortcuts"
                        if imp_dir.exists():
                            for lnk in imp_dir.rglob("*.lnk"):
                                candidates.append(lnk)

                    changed = False
                    if candidates:
                        pythoncom.CoInitialize()
                        try:
                            def _run_com_sync() -> bool:
                                loc_changed = False
                                shell32 = ctypes.WinDLL("shell32", use_last_error=True)
                                shell32.SHChangeNotify.argtypes = [
                                    wintypes.LONG, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p
                                ]
                                ws = win32com.client.Dispatch("WScript.Shell")
                                desired = f"{target_ico},0"
                                for lnk in candidates:
                                    if expected_gen != self._icon_sync_gen:
                                        return loc_changed
                                    try:
                                        sc = ws.CreateShortcut(str(lnk))
                                        tgt = (sc.TargetPath or "").lower()
                                        if "crashing-rdp" in tgt or "crashing-rdp" in lnk.name.lower():
                                            if sc.IconLocation != desired:
                                                sc.IconLocation = desired
                                                sc.Save()
                                                loc_changed = True
                                                try:
                                                    # SHCNE_UPDATEITEM (0x2000), SHCNF_PATHW (0x0005)
                                                    shell32.SHChangeNotify(0x00002000, 0x0005, ctypes.c_wchar_p(str(lnk)), None)
                                                except Exception:
                                                    pass
                                    except Exception:
                                        continue
                                if loc_changed:
                                    try:
                                        shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
                                    except Exception:
                                        pass
                                return loc_changed

                            changed = _run_com_sync()
                        finally:
                            pythoncom.CoUninitialize()

                    if expected_gen != self._icon_sync_gen:
                        return
                    # Clean up older theme_icon*.ico files AFTER shortcuts point to target_ico
                    for old_ico in ico_dir.glob("theme_icon*.ico"):
                        if old_ico != target_ico:
                            try:
                                old_ico.unlink()
                            except OSError:
                                pass
                except Exception:
                    pass

        threading.Thread(target=_sync_shortcuts, args=(ico_path, base_dir, gen), daemon=True).start()

    def _show_post_update_summary_if_any(self) -> None:
        summary = consume_pending_update_summary(self.settings.base_dir)
        if not summary:
            return
        dlg = PostUpdateSummaryDialog(summary, parent=self)
        dlg.exec()

    def check_for_app_updates(self, manual: bool = False) -> None:
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            return
        self._manual_update_check = bool(manual)
        wk = CheckUpdateWorker(current_version=APP_VERSION, parent=self)
        self._update_check_worker = wk
        wk.update_found.connect(self._on_app_update_found)
        wk.up_to_date.connect(self._on_app_up_to_date)
        wk.check_failed.connect(self._on_app_update_check_failed)
        wk.start()

    def _on_language_changed(self, lang: str) -> None:
        normalized = set_language(lang)
        self.settings.set_language(normalized)
        self.titlebar.refresh_language()
        self.workspace_tabs.setTabText(0, tr(" Inicio", " Home"))
        for view in (
            self.sidebar,
            self.dashboard_view,
            self._status_board_view,
            self._ping_view,
            self._ports_view,
            self._monitor_view,
            self._search_view,
            self._alerts_view,
            self._powershell_view,
        ):
            if view is not None and hasattr(view, "refresh_language"):
                try:
                    view.refresh_language()
                except Exception:
                    pass

    def _on_update_pill_clicked(self) -> None:
        if self._pending_release is not None:
            self._open_update_dialog(self._pending_release)
        else:
            self.check_for_app_updates(manual=True)

    def _restart_for_update(self) -> None:
        self.close()
        QTimer.singleShot(150, QApplication.quit)

    def _open_update_dialog(self, release: ReleaseInfo) -> None:
        def _skip_and_hide(ver: str) -> None:
            self.settings.set_skip_update_version(ver)
            self.titlebar.hide_update_pill()

        dlg = UpdateDialog(
            release=release,
            current_version=APP_VERSION,
            data_dir=self.settings.base_dir,
            on_skip=_skip_and_hide,
            parent=self,
        )
        dlg.restart_requested.connect(self._restart_for_update)
        dlg.exec()
        dlg.deleteLater()

    def _on_app_update_found(self, release: ReleaseInfo) -> None:
        if not self._manual_update_check and self.settings.skip_update_version == release.version:
            return
        self._pending_release = release
        self.titlebar.show_update_pill(release.version)
        if self._manual_update_check:
            self._open_update_dialog(release)

    def _on_app_up_to_date(self, current_ver: str) -> None:
        self._pending_release = None
        self.titlebar.hide_update_pill()
        if self._manual_update_check:
            QMessageBox.information(
                self,
                tr("Sin actualizaciones pendientes", "Up to date"),
                tr(
                    f"Ya estás usando la última versión de Crashing-RDP (v{current_ver}).",
                    f"You are already running the latest version of Crashing-RDP (v{current_ver}).",
                ),
            )

    def _on_app_update_check_failed(self, err: str) -> None:
        if self._manual_update_check:
            QMessageBox.warning(
                self,
                tr("No se pudo comprobar actualizaciones", "Update check failed"),
                tr(
                    f"No se pudo consultar el repositorio de GitHub:\n{err}",
                    f"Could not query the GitHub repository:\n{err}",
                ),
            )

    def manage_default_rdp_app(self) -> None:
        is_def, status_msg = is_default_rdp_app()
        if is_def:
            ans = QMessageBox.question(
                self,
                tr("Aplicación RDP predeterminada", "Default RDP Application"),
                tr(
                    f"{status_msg}\n\n"
                    "¿Querés abrir Configuración de Windows para revisar las asociaciones "
                    "o restaurar mstsc.exe (Escritorio remoto de Windows)?\n\n"
                    "• Sí = Restaurar mstsc.exe\n• No = Mantener Crashing-RDP",
                    f"{status_msg}\n\n"
                    "Do you want to restore Windows Remote Desktop (mstsc.exe) "
                    "as the default handler?\n\n"
                    "• Yes = Restore mstsc.exe\n• No = Keep Crashing-RDP",
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                ok, msg = unregister_default_rdp_app()
                QMessageBox.information(
                    self,
                    tr("Asociación RDP", "RDP Association"),
                    msg if ok else tr(f"Aviso: {msg}", f"Notice: {msg}"),
                )
            return

        ans = QMessageBox.question(
            self,
            tr("Establecer como aplicación RDP predeterminada", "Set as Default RDP Application"),
            tr(
                "¿Querés configurar Crashing-RDP como la aplicación RDP predeterminada del sistema?\n\n"
                "• Al abrir archivos .rdp o enlaces rdp:// se abrirán directamente en una pestaña de Crashing-RDP.\n"
                "• Windows solicitará permisos de administrador (UAC) para registrar la aplicación en el sistema.",
                "Do you want to set Crashing-RDP as the default system RDP application?\n\n"
                "• Opening .rdp files or rdp:// links will launch directly inside a Crashing-RDP tab.\n"
                "• Windows will ask for administrator permission (UAC) to register the app system-wide.",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        ok, needs_confirm, detail = register_as_default_rdp_app(elevate=True)
        if not ok:
            QMessageBox.warning(self, tr("No se pudo registrar", "Registration failed"), detail)
            return
        if needs_confirm:
            open_ans = QMessageBox.question(
                self,
                tr("Confirmar en Windows", "Confirm in Windows"),
                tr(
                    f"{detail}\n\n¿Querés abrir ahora 'Aplicaciones predeterminadas' de Windows para elegir Crashing-RDP en .rdp?",
                    f"{detail}\n\nOpen Windows 'Default apps' now to select Crashing-RDP for .rdp files?",
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if open_ans == QMessageBox.StandardButton.Yes:
                open_windows_default_apps()
        else:
            QMessageBox.information(self, tr("Aplicación RDP predeterminada", "Default RDP Application"), detail)

    def open_user_guide(self) -> None:
        dlg = UserGuideDialog(self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def open_profile_transfer(self) -> None:
        dlg = ProfileTransferDialog(self.store, self.settings, self)
        dlg.exec()
        if dlg.imported_summary is not None:
            self._apply_live_appearance()
            if self._alerts_view is not None:
                self._alerts_view.reload_config()
            self._sync_all_views()

    def _rename_server(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        new_alias, ok = QInputDialog.getText(
            self,
            "Renombrar alias de conexión",
            f"Ingresá el nuevo alias para {conn.display_address}:\n"
            "(Solo cambia el nombre visible; el host/IP real de conexión no se modifica)",
            text=conn.name or conn.host,
        )
        if not ok:
            return
        cleaned = new_alias.strip() or conn.host
        if cleaned == conn.name:
            return
        conn.name = cleaned
        self.store.upsert(conn)
        tab = self._rdp_tabs.get(conn.id)
        if tab is not None:
            if hasattr(tab, "update_connection_alias"):
                tab.update_connection_alias(conn.name)
            idx = self.workspace_tabs.indexOf(tab)
            if idx > 0:
                new_tab_lbl = f" [VNC] {conn.name or conn.host}" if conn.is_vnc else f" {conn.name or conn.host}"
                self.workspace_tabs.setTabText(idx, new_tab_lbl)
        self._sync_all_views()

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        QTimer.singleShot(140, self._sync_active_rdp_size)

    def _sync_active_rdp_size(self) -> None:
        w = self.workspace_tabs.currentWidget()
        if isinstance(w, EmbeddedRdpTab):
            w._sync_size()

    def _restore_window_geometry(self) -> None:
        geom = self.settings.window_geometry
        if isinstance(geom, list) and len(geom) == 4:
            target_rect = QRect(geom[0], geom[1], geom[2], geom[3])
            screens = QApplication.screens()
            if not screens or any(scr.availableGeometry().intersects(target_rect) for scr in screens):
                self.setGeometry(target_rect)
                self._normal_geometry = list(geom)
                return
        self.resize(1360, 860)

    def _capture_normal_geometry(self) -> None:
        if not self.isMaximized() and not self.isMinimized() and self.isVisible():
            g = self.geometry()
            self._normal_geometry = [g.x(), g.y(), g.width(), g.height()]

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._screen_signal_connected:
            wh = self.windowHandle()
            if wh is not None:
                self._screen_signal_connected = True
                wh.screenChanged.connect(lambda _s: QTimer.singleShot(40, self._sync_active_rdp_size))

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._capture_normal_geometry()
        if not self.isMinimized():
            self._sync_active_rdp_size()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._capture_normal_geometry()
        if not self.isMinimized():
            self._sync_active_rdp_size()
            if hasattr(self, "frost_overlay"):
                self.frost_overlay.sync_geometry()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        etype = event.type()
        if etype == QEvent.Type.WindowStateChange:
            if self.isMinimized():
                if hasattr(self, "frost_overlay"):
                    self.frost_overlay.set_active(False)
                if self._status_board_view is not None:
                    self._status_board_view.stop_polling()
                if self._monitor_view is not None:
                    self._monitor_view.stop_monitoring()
                for tab in self._rdp_tabs.values():
                    if hasattr(tab, "suspend_for_background"):
                        tab.suspend_for_background()
            else:
                # Restored from minimized: wake active view/tab cleanly
                active_w = self.workspace_tabs.currentWidget()
                for tab in self._rdp_tabs.values():
                    if hasattr(tab, "resume_from_background"):
                        tab.resume_from_background(tab is active_w)
                self._sync_frost_overlay()
                if (
                    self._status_board_view is not None
                    and self.workspace_tabs.currentIndex() == 0
                    and self.home_stack.currentWidget() is self._status_board_view
                ):
                    self._status_board_view.poll_now()
                    self._status_board_view._sync_timer()
                self._sync_window_translucency()
                QTimer.singleShot(40, self._sync_active_rdp_size)
        elif etype == QEvent.Type.ActivationChange:
            if self.isActiveWindow() and not self.isMinimized():
                QTimer.singleShot(0, self._sync_active_rdp_size)

    def _prepare_rdp_tab_switch(self) -> None:
        """Asynchronously hides an active Win32 RdpHost overlay before tab switches or context menus."""
        cur_w = self.workspace_tabs.currentWidget() if hasattr(self, "workspace_tabs") else None
        if isinstance(cur_w, EmbeddedRdpTab) and getattr(cur_w, "_child_hwnd", 0):
            cur_w.set_ax_visible(False)

    def _sync_frost_overlay(self) -> None:
        if not hasattr(self, "frost_overlay"):
            return
        on_hud = self.workspace_tabs.currentIndex() == 0
        self.frost_overlay.set_active(
            Colors.IS_FROST and not self.isMinimized() and on_hud,
            snow_enabled=on_hud,
        )

    def _on_ctrl_f(self) -> None:
        w = self.workspace_tabs.currentWidget()
        if isinstance(w, (EmbeddedRdpTab, EmbeddedVncTab)):
            w.focus_shared_notes_filter()
        else:
            self.titlebar.search_input.setFocus()
            self.titlebar.search_input.selectAll()

    def _on_search_changed(self, text: str) -> None:
        self.dashboard_view.set_search_query(text)
        if text.strip() and self.workspace_tabs.currentIndex() == 0:
            self._navigate("dashboard")

    def _on_server_selected(self, server_id: str) -> None:
        self._selected_server_id = server_id
        self.sidebar.select_server(server_id)

    def _sync_window_translucency(self) -> None:
        """Applies subtle glass translucency on Aero / Dark Aero HUD only (never toggles WS_EX_LAYERED while RDP is shown)."""
        on_rdp_tab = self.workspace_tabs.currentIndex() > 0
        if (Colors.IS_AERO or Colors.IS_DARK_AERO) and not on_rdp_tab:
            target = 0.93 if Colors.IS_AERO else 0.89
        else:
            target = 1.0
        if abs(self.windowOpacity() - target) > 0.005:
            self.setWindowOpacity(target)
            if _IS_WINDOWS and self._active_ico_path is not None:
                QTimer.singleShot(0, self._reapply_win32_icon_only)

    def _on_workspace_tab_changed(self, index: int) -> None:
        active_widget = self.workspace_tabs.widget(index)
        self._translucency_timer.stop()

        if index == 0:
            # 1. Hide all RDP cross-process WS_CHILD windows asynchronously FIRST
            for tab in self._rdp_tabs.values():
                if isinstance(tab, EmbeddedRdpTab):
                    tab.set_ax_visible(False)
            # 2. Restore HUD translucency AFTER RDP children are hidden (prevents DWM WS_EX_LAYERED deadlock)
            if Colors.IS_AERO or Colors.IS_DARK_AERO:
                self._translucency_timer.start()
            else:
                self._sync_window_translucency()

            self.sidebar.set_active(self._last_home_section)
            if self._dashboard_dirty:
                self._dashboard_dirty = False
                self.dashboard_view.refresh()
            self._refresh_view_theme_if_dirty(self.home_stack.currentWidget())
            if self._status_board_view is not None and self.home_stack.currentWidget() is self._status_board_view:
                self._status_board_view._sync_timer()
            self.home_stack.update()
            self._sync_frost_overlay()
        else:
            self._sync_frost_overlay()
            if self._status_board_view is not None:
                self._status_board_view.stop_polling()
            if self._monitor_view is not None:
                self._monitor_view.stop_monitoring()
            # 1. Hide inactive RDP tabs asynchronously
            for tab in self._rdp_tabs.values():
                if tab is not active_widget and isinstance(tab, EmbeddedRdpTab):
                    tab.set_ax_visible(False)
            # 2. Force 100% opaque BEFORE showing the active RDP WS_CHILD (never toggle WS_EX_LAYERED while visible)
            if abs(self.windowOpacity() - 1.0) > 0.005:
                self.setWindowOpacity(1.0)
            # 3. Show the active session tab
            if isinstance(active_widget, (EmbeddedRdpTab, EmbeddedVncTab)):
                self._refresh_view_theme_if_dirty(active_widget)
                if isinstance(active_widget, EmbeddedRdpTab):
                    active_widget.set_ax_visible(True)
                self._selected_server_id = active_widget.conn.id
                self.sidebar.select_server(active_widget.conn.id)
            self.sidebar.set_active("dashboard")

    def _navigate(self, key: str) -> None:
        self._last_home_section = key
        self.sidebar.set_active(key)
        self._nav_seq += 1
        seq = self._nav_seq

        if key != "status" and self._status_board_view is not None:
            self._status_board_view.stop_polling()
        if key != "monitor" and self._monitor_view is not None:
            self._monitor_view.stop_monitoring()

        if self.workspace_tabs.currentIndex() > 0:
            cur_w = self.workspace_tabs.currentWidget()
            if isinstance(cur_w, EmbeddedRdpTab) and getattr(cur_w, "_child_hwnd", 0):
                cur_w.set_ax_visible(False)
                QTimer.singleShot(25, lambda k=key, s=seq: self._finish_navigate(k, s))
                return
            if isinstance(cur_w, EmbeddedRdpTab):
                cur_w.set_ax_visible(False)
        self._finish_navigate(key, seq)

    def _finish_navigate(self, key: str, seq: int) -> None:
        if seq != self._nav_seq:
            return
        try:
            selected = self.store.get(self._selected_server_id) if self._selected_server_id else None
            if self.workspace_tabs.currentIndex() != 0:
                self.workspace_tabs.setCurrentIndex(0)

            if key == "dashboard":
                self._refresh_view_theme_if_dirty(self.dashboard_view)
                self.dashboard_view.set_favorites_only(False)
                self.home_stack.setCurrentWidget(self.dashboard_view)
            elif key == "favorites":
                self._refresh_view_theme_if_dirty(self.dashboard_view)
                self.dashboard_view.set_favorites_only(True)
                self.home_stack.setCurrentWidget(self.dashboard_view)
            elif key == "status":
                v = self.status_board_view
                self._refresh_view_theme_if_dirty(v)
                self.home_stack.setCurrentWidget(v)
                v.ensure_synced()
                v.poll_now()
            elif key == "ping":
                v = self.ping_view
                self._refresh_view_theme_if_dirty(v)
                self.home_stack.setCurrentWidget(v)
                if selected and not v.ed_host.text().strip():
                    v.target_server(selected, auto_start=False)
            elif key == "ports":
                v = self.ports_view
                self._refresh_view_theme_if_dirty(v)
                self.home_stack.setCurrentWidget(v)
                if selected and not v.ed_host.text().strip():
                    v.target_server(selected, auto_start=False)
            elif key == "monitor":
                v = self.monitor_view
                self._refresh_view_theme_if_dirty(v)
                self.home_stack.setCurrentWidget(v)
                if selected:
                    v.target_server(selected, auto_start=False)
            elif key == "search":
                v = self.search_view
                self._refresh_view_theme_if_dirty(v)
                self.home_stack.setCurrentWidget(v)
                if selected:
                    v.target_server(selected)
            elif key == "alerts":
                v = self.alerts_view
                self._refresh_view_theme_if_dirty(v)
                self.home_stack.setCurrentWidget(v)
            elif key == "powershell":
                v = self.powershell_view
                self._refresh_view_theme_if_dirty(v)
                v.set_active_server_ids(set(self._rdp_tabs.keys()))
                self.home_stack.setCurrentWidget(v)
                v.ensure_started()
        except Exception:
            _LOG.exception("Error navigating to %s", key)

    def open_add_server_dialog(self) -> None:
        dlg = ServerDialog(existing=None, groups=self.store.groups(), parent=self)
        if dlg.exec():
            conn = dlg.build_connection()
            self.store.upsert(conn)
            self._selected_server_id = conn.id
            self._sync_all_views()
            self.dashboard_view.check_all_statuses()

    def _edit_server(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        dlg = ServerDialog(existing=conn, groups=self.store.groups(), parent=self)
        if dlg.exec():
            updated = dlg.build_connection()
            self.store.upsert(updated)
            self._sync_all_views()

    def _duplicate_server(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        clone = deepcopy(conn)
        clone.id = uuid.uuid4().hex[:12]
        clone.name = f"{conn.name} (Copia)"
        clone.last_connected = ""
        clone.thumbnail_file = ""
        self.store.upsert(clone)
        self._selected_server_id = clone.id
        self._sync_all_views()

    def _delete_server(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        ans = QMessageBox.question(
            self,
            "Eliminar conexión",
            f"¿Querés eliminar el servidor '{conn.name}' ({conn.display_address}) y su miniatura guardada?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            if server_id in self._rdp_tabs:
                idx = self.workspace_tabs.indexOf(self._rdp_tabs[server_id])
                if idx > 0:
                    self._close_workspace_tab(idx)
            self.store.delete(server_id)
            self.settings.remove_server(server_id)
            if self._selected_server_id == server_id:
                self._selected_server_id = None
            self._sync_all_views()

    def _toggle_favorite(self, server_id: str) -> None:
        self.store.toggle_favorite(server_id)
        self._sync_all_views()

    def _toggle_pin_monitor(self, server_id: str) -> None:
        self.store.toggle_pinned_monitor(server_id)
        self._sync_all_views()

    def _connect_rdp(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        self._selected_server_id = conn.id
        self.sidebar.select_server(conn.id)
        self._open_rdp_tab_for_connection(conn)

    def _open_external_rdp_target(self, target: ServerConnection) -> None:
        t_host = (target.host or "").strip().lower()
        t_port = int(target.port or 3389)
        matched = next(
            (c for c in self.store.all() if (c.host or "").strip().lower() == t_host and int(c.port or 3389) == t_port),
            None,
        )
        if matched is not None:
            self._connect_rdp(matched.id)
            return
        self._open_rdp_tab_for_connection(target)

    def _open_rdp_tab_for_connection(self, conn: ServerConnection) -> None:
        # If tab already open for this server, focus it
        existing = self._rdp_tabs.get(conn.id)
        if existing is not None:
            idx = self.workspace_tabs.indexOf(existing)
            if idx > 0:
                self.workspace_tabs.setCurrentIndex(idx)
                return

        tab: QWidget = (
            EmbeddedVncTab(conn, self.store, self)
            if conn.is_vnc
            else EmbeddedRdpTab(conn, self.store, self)
        )
        tab.thumbnail_captured.connect(self.dashboard_view.refresh_thumbnail)
        tab.ping_requested.connect(self._open_ping_for)
        tab.ports_requested.connect(self._open_ports_for)
        tab.monitor_requested.connect(self._open_monitor_for)
        tab.search_requested.connect(self._open_search_for)
        tab.credentials_updated.connect(lambda _sid: self._sync_all_views())
        tab.rename_requested.connect(self._rename_server)
        tab.session_closed.connect(
            lambda _sid, t=tab: QTimer.singleShot(
                0, lambda tab_ref=t: self._close_workspace_tab(self.workspace_tabs.indexOf(tab_ref))
            )
        )

        tab_title = f" [VNC] {conn.name or conn.host}" if conn.is_vnc else f" {conn.name or conn.host}"
        idx = self.workspace_tabs.addTab(
            tab,
            svg_icon("monitor", Colors.CYAN, 14),
            tab_title,
        )

        self._rdp_tabs[conn.id] = tab
        self.sidebar.set_rdp_session_count(len(self._rdp_tabs))
        if self._powershell_view is not None:
            self._powershell_view.set_active_server_ids(set(self._rdp_tabs.keys()))
        self._dashboard_dirty = True
        self.workspace_tabs.setCurrentIndex(idx)

    def _connect_external(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        if conn.is_vnc:
            self._open_rdp_tab_for_connection(conn)
            return
        self.store.mark_connected(conn.id)
        launch_native_rdp(conn)
        self.dashboard_view.refresh()

    def _close_workspace_tab(self, index: int) -> None:
        if index <= 0 or index >= self.workspace_tabs.count():
            return  # Tab 0 (Inicio) is permanently pinned
        widget = self.workspace_tabs.widget(index)
        proc = None
        if widget is not None:
            self._dirty_theme_views.discard(widget)
        if isinstance(widget, (EmbeddedRdpTab, EmbeddedVncTab)):
            proc = widget.shutdown()
            self._rdp_tabs.pop(widget.conn.id, None)
        self.workspace_tabs.removeTab(index)
        if widget is not None:
            widget.hide()
            # NEVER call widget.setParent(None) while RdpHost.exe WS_CHILD may still be attached:
            # changing top-level window ownership on a WA_NativeWindow triggers synchronous Win32 reparenting.
            if proc is not None and proc.poll() is None:
                self._retiring_rdp_tabs.append(widget)
                QTimer.singleShot(150, lambda w=widget, p=proc: self._retire_rdp_widget(w, p, 0))
            else:
                widget.deleteLater()
        self.sidebar.set_rdp_session_count(len(self._rdp_tabs))
        if self._powershell_view is not None:
            self._powershell_view.set_active_server_ids(set(self._rdp_tabs.keys()))
        if self._dashboard_dirty and self.workspace_tabs.currentIndex() == 0:
            self._dashboard_dirty = False
            self.dashboard_view.refresh()

    def _retire_rdp_widget(self, widget: QWidget, proc, attempts: int = 0) -> None:
        if widget not in self._retiring_rdp_tabs:
            return
        try:
            finished = proc.poll() is not None
        except Exception:
            finished = True
        if not finished and attempts >= 16:
            # Force-terminate a stalled RdpHost.exe BEFORE destroying its native parent HWND
            try:
                proc.kill()
            except Exception:
                pass
            if attempts < 20:
                QTimer.singleShot(150, lambda w=widget, p=proc, a=attempts + 1: self._retire_rdp_widget(w, p, a))
                return
            finished = True
        if finished:
            self._retiring_rdp_tabs.remove(widget)
            try:
                widget.deleteLater()
            except RuntimeError:
                pass
            return
        QTimer.singleShot(150, lambda w=widget, p=proc, a=attempts + 1: self._retire_rdp_widget(w, p, a))

    def _open_ping_for(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        self._selected_server_id = conn.id
        self.sidebar.select_server(conn.id)
        self._navigate("ping")
        self.ping_view.target_server(conn, auto_start=True)

    def _open_ports_for(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        self._selected_server_id = conn.id
        self.sidebar.select_server(conn.id)
        self._navigate("ports")
        self.ports_view.target_server(conn, auto_start=True)

    def _open_monitor_for(self, server_id: str) -> None:
        if server_id == "__local_pc__":
            self._navigate("monitor")
            self.monitor_view.monitor_localhost()
            return
        conn = self.store.get(server_id)
        if not conn:
            return
        self._selected_server_id = conn.id
        self.sidebar.select_server(conn.id)
        self._navigate("monitor")
        self.monitor_view.target_server(conn, auto_start=True)

    def _open_search_for(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if not conn:
            return
        self._selected_server_id = conn.id
        self.sidebar.select_server(conn.id)
        self._navigate("search")
        self.search_view.target_server(conn)

    def closeEvent(self, event) -> None:
        import warnings
        for tmr_attr in (
            "_startup_ping_timer",
            "_startup_wu_timer",
            "_startup_app_update_timer",
            "_translucency_timer",
            "_icon_sync_timer",
        ):
            tmr = getattr(self, tmr_attr, None)
            if tmr is not None:
                tmr.stop()
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        tmr.timeout.disconnect()
                    except Exception:
                        pass
        if self._status_board_view is not None:
            self._status_board_view.save_current_layout()
        if not self.isMaximized() and not self.isMinimized():
            g = self.geometry()
            geom: Optional[list[int]] = [g.x(), g.y(), g.width(), g.height()]
        else:
            geom = self._normal_geometry or self.settings.window_geometry
        self.settings.set_window_state(geom, self.isMaximized(), self.sidebar.is_expanded)

        if hasattr(self, "frost_overlay"):
            self.frost_overlay.set_active(False)
        self.dashboard_view.stop_status_checks()
        if self._update_check_worker is not None:
            retire_worker(
                self._update_check_worker,
                self._update_check_worker.update_found,
                self._update_check_worker.up_to_date,
                self._update_check_worker.check_failed,
            )
            self._update_check_worker = None
        if self._status_board_view is not None:
            self._status_board_view.stop_polling()
        if self._ping_view is not None:
            self._ping_view.stop_ping()
        if self._ports_view is not None:
            self._ports_view.stop_scan()
        if self._monitor_view is not None:
            self._monitor_view.stop_monitoring()
        if self._search_view is not None:
            self._search_view.stop_search()
        if self._alerts_view is not None:
            self._alerts_view.shutdown()
        if self._powershell_view is not None:
            self._powershell_view.shutdown()
        while self.workspace_tabs.count() > 1:
            self._close_workspace_tab(self.workspace_tabs.count() - 1)
        for rw in list(self._retiring_rdp_tabs):
            try:
                rw.deleteLater()
            except RuntimeError:
                pass
        self._retiring_rdp_tabs.clear()
        if _IS_WINDOWS:
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.DestroyIcon.argtypes = [wintypes.HANDLE]
                user32.DestroyIcon.restype = wintypes.BOOL
                if self._hicon_big:
                    user32.DestroyIcon(self._hicon_big)
                    self._hicon_big = 0
                if self._hicon_small:
                    user32.DestroyIcon(self._hicon_small)
                    self._hicon_small = 0
            except Exception:
                pass
        super().closeEvent(event)

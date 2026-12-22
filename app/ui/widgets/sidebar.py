"""Minimalist collapsible Antigravity-style navigation sidebar."""

from __future__ import annotations

from typing import Optional

from app.core.i18n import tr

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.ui.theme import Colors, svg_icon


class CollapsibleSidebar(QWidget):
    """Slim expandable/collapsible left navigation rail."""

    navigate_requested = Signal(str)
    server_selected = Signal(str)
    connect_server_requested = Signal(str)
    edit_server_requested = Signal(str)
    rename_server_requested = Signal(str)

    EXPANDED_WIDTH = 214
    COLLAPSED_WIDTH = 52

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self._expanded = True
        self._active_key = "dashboard"
        self._servers: list[ServerConnection] = []
        self._selected_server_id: Optional[str] = None
        self._rdp_count = 0

        self.setMinimumWidth(self.EXPANDED_WIDTH)
        self.setMaximumWidth(self.EXPANDED_WIDTH)

        root = QVBoxLayout(self)
        root.setContentsMargins(7, 8, 7, 8)
        root.setSpacing(3)

        self._nav_buttons: dict[str, tuple[QPushButton, str, str]] = {}
        self._add_nav_button(root, "dashboard", self._nav_label("dashboard"), "monitor")
        self._add_nav_button(root, "favorites", self._nav_label("favorites"), "star")
        self._add_nav_button(root, "status", self._nav_label("status"), "layout")

        root.addWidget(self._make_divider())

        self.lbl_srv_section = QLabel(tr("HERRAMIENTAS", "TOOLS"))
        self.lbl_srv_section.setObjectName("SectionLabel")
        self.lbl_srv_section.setContentsMargins(6, 2, 0, 2)
        root.addWidget(self.lbl_srv_section)

        self._add_nav_button(root, "ping", self._nav_label("ping"), "activity")
        self._add_nav_button(root, "ports", self._nav_label("ports"), "shield")
        self._add_nav_button(root, "monitor", self._nav_label("monitor"), "cpu")
        self._add_nav_button(root, "search", self._nav_label("search"), "search")
        self._add_nav_button(root, "powershell", self._nav_label("powershell"), "terminal")
        self._add_nav_button(root, "alerts", self._nav_label("alerts"), "alert_excl")

        root.addWidget(self._make_divider())

        self.lbl_fav_section = QLabel(tr("FAVORITOS", "FAVORITES"))
        self.lbl_fav_section.setObjectName("SectionLabel")
        self.lbl_fav_section.setContentsMargins(6, 2, 0, 2)
        root.addWidget(self.lbl_fav_section)

        self.fav_scroll = QScrollArea()
        self.fav_scroll.setWidgetResizable(True)
        self.fav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fav_container = QWidget()
        self.fav_container.setStyleSheet("background: transparent;")
        self.fav_layout = QVBoxLayout(self.fav_container)
        self.fav_layout.setContentsMargins(0, 0, 0, 0)
        self.fav_layout.setSpacing(2)
        self.fav_layout.addStretch(1)
        self.fav_scroll.setWidget(self.fav_container)
        root.addWidget(self.fav_scroll, 1)

        self._anim_min = QPropertyAnimation(self, b"minimumWidth")
        self._anim_max = QPropertyAnimation(self, b"maximumWidth")
        for anim in (self._anim_min, self._anim_max):
            anim.setDuration(170)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.set_active("dashboard")

    def _make_divider(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {Colors.BORDER_SUBTLE}; margin: 4px 2px;")
        return line

    @staticmethod
    def _nav_label(key: str) -> str:
        mapping = {
            "dashboard": tr("Conexiones", "Connections"),
            "favorites": tr("Favoritos", "Favorites"),
            "status": tr("Panel de Estado", "Status Board"),
            "ping": "Ping",
            "ports": tr("Puertos", "Ports"),
            "monitor": "Monitor",
            "search": tr("Búsqueda", "Search"),
            "alerts": "Crashing-Alerts!",
            "powershell": "Crashing-POWER",
        }
        return mapping.get(key, key)

    def refresh_language(self) -> None:
        self.lbl_srv_section.setText(tr("HERRAMIENTAS", "TOOLS"))
        self.lbl_fav_section.setText(tr("FAVORITOS", "FAVORITES"))
        for key, (btn, _old_lbl, icon_name) in list(self._nav_buttons.items()):
            self._nav_buttons[key] = (btn, self._nav_label(key), icon_name)
        self._apply_expanded_content()
        self._rebuild_favorites_list()

    def _add_nav_button(self, layout: QVBoxLayout, key: str, label: str, icon_name: str) -> None:
        btn = QPushButton(f"  {label}")
        btn.setObjectName("NavBtn")
        icon_col = "#FF1E2D" if icon_name == "alert_excl" else Colors.TEXT_SECONDARY
        btn.setIcon(svg_icon(icon_name, icon_col, 16))
        btn.setIconSize(QSize(16, 16))
        btn.setToolTip(label)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(34)
        btn.clicked.connect(lambda _=False, k=key: self.navigate_requested.emit(k))
        layout.addWidget(btn)
        self._nav_buttons[key] = (btn, label, icon_name)

    def set_active(self, key: str, force: bool = False) -> None:
        self._active_key = key
        for k, (btn, _label, icon_name) in self._nav_buttons.items():
            is_act = k == key
            want_prop = "true" if is_act else "false"
            prop_changed = btn.property("active") != want_prop
            if prop_changed:
                btn.setProperty("active", want_prop)
            icon_col = "#FF1E2D" if icon_name == "alert_excl" else (Colors.ACCENT if is_act else Colors.TEXT_SECONDARY)
            if prop_changed or force:
                btn.setIcon(svg_icon(icon_name, icon_col, 16))
            if prop_changed:
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def refresh_theme(self) -> None:
        self.set_active(self._active_key, force=True)
        for idx in range(self.fav_layout.count()):
            w = self.fav_layout.itemAt(idx).widget()
            if isinstance(w, QPushButton):
                w.setIcon(svg_icon("star_filled", Colors.WARNING, 12))
            elif isinstance(w, QLabel):
                w.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED}; padding: 4px 6px;")

    def set_rdp_session_count(self, count: int) -> None:
        self._rdp_count = count
        btn, base_label, _icon = self._nav_buttons["dashboard"]
        if self._expanded:
            suffix = f" ({count})" if count > 0 else ""
            btn.setText(f"  {base_label}{suffix}")
        else:
            btn.setText("")
        btn.setToolTip(f"{base_label} ({count} activa(s))" if count > 0 else base_label)

    def set_servers(self, servers: list[ServerConnection], selected_id: Optional[str] = None) -> None:
        self._servers = list(servers)
        target_id = selected_id or self._selected_server_id
        ids = {s.id for s in self._servers}
        if target_id and target_id in ids:
            self._selected_server_id = target_id
        elif self._servers:
            self._selected_server_id = self._servers[0].id
        else:
            self._selected_server_id = None
        self._rebuild_favorites_list()

    def select_server(self, server_id: str) -> None:
        if any(s.id == server_id for s in self._servers):
            self._selected_server_id = server_id

    def _rebuild_favorites_list(self) -> None:
        while self.fav_layout.count() > 0:
            item = self.fav_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        favs = [s for s in self._servers if s.is_favorite]
        if not favs:
            empty = QLabel(tr("Sin favoritos", "No favorites"))
            empty.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED}; padding: 4px 6px;")
            self.fav_layout.addWidget(empty)
        else:
            for srv in favs:
                row = QPushButton(f"  {srv.name or srv.host}")
                row.setObjectName("NavBtn")
                row.setIcon(svg_icon("star_filled", Colors.WARNING, 12))
                row.setFixedHeight(30)
                row.setToolTip(f"Conectar a {srv.display_address} · Clic derecho para renombrar o editar")
                row.setCursor(Qt.CursorShape.PointingHandCursor)
                row.clicked.connect(lambda _=False, sid=srv.id: self._on_fav_clicked(sid))
                row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                row.customContextMenuRequested.connect(
                    lambda pos, btn=row, sid=srv.id: self._open_fav_menu(btn, pos, sid)
                )
                self.fav_layout.addWidget(row)
        self.fav_layout.addStretch(1)

    def _open_fav_menu(self, anchor: QPushButton, pos, server_id: str) -> None:
        menu = QMenu(self)
        menu.addAction(svg_icon("monitor", Colors.ACCENT, 14), "Conectar en pestaña", lambda: self.connect_server_requested.emit(server_id))
        menu.addAction(svg_icon("tag", Colors.CYAN, 14), "Renombrar alias...", lambda: self.rename_server_requested.emit(server_id))
        menu.addAction(svg_icon("edit", Colors.TEXT_SECONDARY, 14), "Editar conexión", lambda: self.edit_server_requested.emit(server_id))
        menu.exec(anchor.mapToGlobal(pos))

    def _on_fav_clicked(self, server_id: str) -> None:
        self.select_server(server_id)
        self.server_selected.emit(server_id)
        self.connect_server_requested.emit(server_id)

    @property
    def is_expanded(self) -> bool:
        return self._expanded

    def _apply_expanded_content(self) -> None:
        self.lbl_srv_section.setVisible(self._expanded)
        self.lbl_fav_section.setVisible(self._expanded)
        self.fav_scroll.setVisible(self._expanded)

        for key, (btn, label, _icon_name) in self._nav_buttons.items():
            if self._expanded:
                suffix = f" ({self._rdp_count})" if key == "dashboard" and self._rdp_count > 0 else ""
                btn.setText(f"  {label}{suffix}")
                btn.setStyleSheet("")
            else:
                btn.setText("")
                btn.setStyleSheet("text-align: center; padding: 6px 0px;")

    def set_expanded_immediate(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        target_w = self.EXPANDED_WIDTH if self._expanded else self.COLLAPSED_WIDTH
        self._anim_min.stop()
        self._anim_max.stop()
        self.setMinimumWidth(target_w)
        self.setMaximumWidth(target_w)
        self._apply_expanded_content()

    def toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        target_w = self.EXPANDED_WIDTH if self._expanded else self.COLLAPSED_WIDTH

        self._anim_min.stop()
        self._anim_max.stop()
        self._anim_min.setStartValue(self.width())
        self._anim_min.setEndValue(target_w)
        self._anim_max.setStartValue(self.width())
        self._anim_max.setEndValue(target_w)
        self._anim_min.start()
        self._anim_max.start()

        self._apply_expanded_content()

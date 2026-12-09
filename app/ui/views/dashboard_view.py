"""Home dashboard view displaying thumbnail cards of saved RDP servers."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.core.storage import ConnectionStore
from app.core.thread_utils import retire_worker
from app.services.ping_service import BatchStatusPingWorker
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.server_card import ServerCard


class DashboardView(QWidget):
    """Responsive grid of server thumbnail cards with favorites, group filters, and live ping status."""

    add_server_requested = Signal()
    connect_requested = Signal(str)
    connect_external_requested = Signal(str)
    ping_requested = Signal(str)
    ports_requested = Signal(str)
    monitor_requested = Signal(str)
    search_requested = Signal(str)
    favorite_toggled = Signal(str)
    pin_monitor_toggled = Signal(str)
    rename_requested = Signal(str)
    edit_requested = Signal(str)
    duplicate_requested = Signal(str)
    delete_requested = Signal(str)
    server_selected = Signal(str)

    def __init__(self, store: ConnectionStore, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self._favorites_only = False
        self._group_filter = "Todos"
        self._search_text = ""
        self._cards: dict[str, ServerCard] = {}
        self._status_cache: dict[str, tuple[bool, Optional[float]]] = {}
        self._ping_worker: Optional[BatchStatusPingWorker] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 10)
        root.setSpacing(10)

        # Single compact header row (title + filter pills + subtle refresh icon)
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        self.lbl_title = QLabel("Conexiones")
        self.lbl_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};"
        )
        header_row.addWidget(self.lbl_title)

        self.filter_bar = QHBoxLayout()
        self.filter_bar.setSpacing(6)
        header_row.addLayout(self.filter_bar, 1)

        self.btn_ping_all = QPushButton()
        self.btn_ping_all.setObjectName("IconBtn")
        self.btn_ping_all.setFixedSize(28, 28)
        self.btn_ping_all.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 15))
        self.btn_ping_all.setToolTip("Comprobar estado online")
        self.btn_ping_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ping_all.clicked.connect(self.check_all_statuses)
        header_row.addWidget(self.btn_ping_all)

        root.addLayout(header_row)

        # Scrollable card grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.grid_host = QWidget()
        self.grid_host.setStyleSheet("background: transparent;")
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 2, 2, 8)
        self.grid_layout.setHorizontalSpacing(12)
        self.grid_layout.setVerticalSpacing(12)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self.scroll.setWidget(self.grid_host)
        root.addWidget(self.scroll, 1)

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};"
        )
        self.btn_ping_all.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 15))
        self.refresh()

    def set_favorites_only(self, fav_only: bool) -> None:
        self._favorites_only = fav_only
        self.lbl_title.setText("Favoritos" if fav_only else "Conexiones")
        self.refresh()

    def set_search_query(self, text: str) -> None:
        self._search_text = text.strip().lower()
        self.refresh()

    def _set_group_filter(self, group: str) -> None:
        self._group_filter = group
        self.refresh()

    def _rebuild_filter_pills(self, all_conns: list[ServerConnection]) -> None:
        while self.filter_bar.count() > 0:
            item = self.filter_bar.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        groups = ["Todos"] + sorted({c.group or "General" for c in all_conns})
        if self._group_filter not in groups:
            self._group_filter = "Todos"

        for g in groups:
            btn = QPushButton(g)
            btn.setObjectName("PillBtn")
            btn.setProperty("active", "true" if g == self._group_filter else "false")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, grp=g: self._set_group_filter(grp))
            self.filter_bar.addWidget(btn)

        self.filter_bar.addStretch(1)

        total = len(all_conns)
        favs = sum(1 for c in all_conns if c.is_favorite)
        stats = QLabel(f"{total} servidores · {favs} favoritos")
        stats.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_MUTED};")
        self.filter_bar.addWidget(stats)

    def refresh(self) -> None:
        all_conns = self.store.all()
        self._rebuild_filter_pills(all_conns)

        filtered = []
        for c in all_conns:
            if self._favorites_only and not c.is_favorite:
                continue
            if self._group_filter != "Todos" and (c.group or "General") != self._group_filter:
                continue
            if self._search_text:
                hay = f"{c.name} {c.host} {c.group} {c.username} {c.notes}".lower()
                if self._search_text not in hay:
                    continue
            filtered.append(c)

        # Favorites first, then most recently connected, then name
        filtered.sort(key=lambda c: (not c.is_favorite, not bool(c.last_connected), c.name.lower()))

        while self.grid_layout.count() > 0:
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._cards.clear()

        if not filtered:
            self._render_empty_state(bool(all_conns))
            return

        cols = max(1, (max(640, self.width() - 60)) // 320)
        for idx, conn in enumerate(filtered):
            card = ServerCard(conn, self.store.thumbnail_path(conn))
            card.connect_requested.connect(self.connect_requested.emit)
            card.connect_external_requested.connect(self.connect_external_requested.emit)
            card.ping_requested.connect(self.ping_requested.emit)
            card.ports_requested.connect(self.ports_requested.emit)
            card.monitor_requested.connect(self.monitor_requested.emit)
            card.search_requested.connect(self.search_requested.emit)
            card.favorite_toggled.connect(self.favorite_toggled.emit)
            card.pin_monitor_toggled.connect(self.pin_monitor_toggled.emit)
            card.rename_requested.connect(self.rename_requested.emit)
            card.edit_requested.connect(self.edit_requested.emit)
            card.duplicate_requested.connect(self.duplicate_requested.emit)
            card.delete_requested.connect(self.delete_requested.emit)
            card.selected.connect(self.server_selected.emit)

            if conn.id in self._status_cache:
                online, lat = self._status_cache[conn.id]
                card.set_online_status(online, lat)

            row, col = divmod(idx, cols)
            self.grid_layout.addWidget(card, row, col)
            self._cards[conn.id] = card

    def _render_empty_state(self, has_any_servers: bool) -> None:
        box = QFrame()
        box.setObjectName("MetricCard")
        box.setFixedSize(460, 220)
        lay = QVBoxLayout(box)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(svg_icon("monitor", Colors.ACCENT, 40).pixmap(40, 40))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(icon_lbl)

        if self._favorites_only:
            title = "Todavía no tenés servidores favoritos"
            sub = "Tocá la estrella ★ en cualquier tarjeta para fijarlo aquí."
        elif has_any_servers:
            title = "Sin coincidencias para el filtro actual"
            sub = "Probá limpiando la búsqueda o cambiando de grupo."
        else:
            title = "Bienvenido a Crashing-RDP"
            sub = "Agregá tu primer servidor para conectar por RDP, guardar miniaturas, hacer ping, escanear puertos y monitorear recursos."

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        t_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t_lbl)

        s_lbl = QLabel(sub)
        s_lbl.setWordWrap(True)
        s_lbl.setStyleSheet(f"font-size: 12.5px; color: {Colors.TEXT_SECONDARY}; padding: 0 18px;")
        s_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(s_lbl)

        if not has_any_servers:
            cta = QPushButton("  Agregar mi primer servidor")
            cta.setObjectName("PrimaryBtn")
            cta.setIcon(svg_icon("plus", "#FFFFFF", 15))
            cta.setFixedWidth(220)
            cta.setCursor(Qt.CursorShape.PointingHandCursor)
            cta.clicked.connect(self.add_server_requested.emit)
            lay.addWidget(cta, 0, Qt.AlignmentFlag.AlignCenter)

        self.grid_layout.addWidget(box, 0, 0, Qt.AlignmentFlag.AlignCenter)

    def refresh_thumbnail(self, server_id: str) -> None:
        card = self._cards.get(server_id)
        conn = self.store.get(server_id)
        if card and conn:
            card.reload_thumbnail(self.store.thumbnail_path(conn))

    def check_all_statuses(self) -> None:
        if self._ping_worker and self._ping_worker.isRunning():
            return
        targets = [(c.id, c.host) for c in self.store.all() if c.host]
        if not targets:
            return
        self.btn_ping_all.setEnabled(False)
        self._ping_worker = BatchStatusPingWorker(targets, timeout_ms=900, parent=self)
        self._ping_worker.status_ready.connect(self._on_status_ready)
        self._ping_worker.finished.connect(self._on_batch_finished)
        self._ping_worker.start()

    def _on_status_ready(self, server_id: str, online: bool, latency_ms: Optional[float]) -> None:
        self._status_cache[server_id] = (online, latency_ms)
        card = self._cards.get(server_id)
        if card:
            card.set_online_status(online, latency_ms)

    def _on_batch_finished(self) -> None:
        self.btn_ping_all.setEnabled(True)

    def stop_status_checks(self) -> None:
        if self._ping_worker is not None:
            retire_worker(self._ping_worker, self._ping_worker.status_ready)
            self._ping_worker = None
        self.btn_ping_all.setEnabled(True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._cards:
            cols = max(1, (max(640, self.width() - 60)) // 320)
            if self.grid_layout.columnCount() != cols:
                self.refresh()

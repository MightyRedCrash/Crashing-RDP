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
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.core.storage import ConnectionStore
from app.core.thread_utils import retire_worker
from app.services.ping_service import BatchStatusPingWorker
from app.services.update_checker import BatchWindowsUpdateWorker, UpdateCheckResult
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.flow_layout import WrapFlowLayout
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
        self._card_pool: dict[str, tuple[tuple, ServerCard]] = {}
        self._pill_sig: Optional[tuple] = None
        self._filtered_conns: list[ServerConnection] = []
        self._status_cache: dict[str, tuple[bool, Optional[float]]] = {}
        self._update_cache: dict[str, UpdateCheckResult] = {}
        self._ping_worker: Optional[BatchStatusPingWorker] = None
        self._update_worker: Optional[BatchWindowsUpdateWorker] = None
        self._refreshing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 10)
        root.setSpacing(10)

        # Responsive header row (title + filter pills + batch check buttons)
        header_row = WrapFlowLayout(None, margin=0, h_spacing=8, v_spacing=6)

        from app.core.i18n import tr

        self.lbl_title = QLabel(tr("Conexiones", "Connections"))
        self.lbl_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};"
        )
        header_row.addWidget(self.lbl_title)

        self.filter_host = QWidget()
        self.filter_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.filter_bar = WrapFlowLayout(self.filter_host, margin=0, h_spacing=6, v_spacing=4)
        header_row.addWidget(self.filter_host)

        self.btn_check_updates_all = QPushButton(tr(" Chequear Updates", " Check Updates"))
        self.btn_check_updates_all.setObjectName("PillBtn")
        self.btn_check_updates_all.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_check_updates_all.setFixedHeight(28)
        self.btn_check_updates_all.setIcon(svg_icon("win_update", Colors.CYAN, 14))
        self.btn_check_updates_all.setToolTip(
            tr(
                "Chequear Windows Update en todas las conexiones visibles en pantalla",
                "Check Windows Update status across all visible servers",
            )
        )
        self.btn_check_updates_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_updates_all.clicked.connect(self.check_visible_updates)
        header_row.addWidget(self.btn_check_updates_all)

        self.btn_ping_all = QPushButton()
        self.btn_ping_all.setObjectName("IconBtn")
        self.btn_ping_all.setFixedSize(28, 28)
        self.btn_ping_all.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 15))
        self.btn_ping_all.setToolTip(tr("Comprobar estado online", "Check online status"))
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

    def refresh_language(self) -> None:
        from app.core.i18n import tr

        self.lbl_title.setText(
            tr("Favoritos", "Favorites") if getattr(self, "_favorites_only", False) else tr("Conexiones", "Connections")
        )
        self.btn_check_updates_all.setText(tr(" Chequear Updates", " Check Updates"))
        self.btn_check_updates_all.setToolTip(
            tr(
                "Chequear Windows Update en todas las conexiones visibles en pantalla",
                "Check Windows Update status across all visible servers",
            )
        )
        self.btn_ping_all.setToolTip(tr("Comprobar estado online", "Check online status"))

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};"
        )
        self.btn_ping_all.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 15))
        self.btn_check_updates_all.setIcon(svg_icon("win_update", Colors.CYAN, 14))
        self._pill_sig = None
        if hasattr(self, "_lbl_stats") and self._lbl_stats is not None:
            self._lbl_stats.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_MUTED};")
        if self._card_pool:
            for _sig, card in self._card_pool.values():
                card.refresh_theme()
        else:
            self.refresh()

    def set_favorites_only(self, fav_only: bool) -> None:
        fav_only = bool(fav_only)
        from app.core.i18n import tr

        self.lbl_title.setText(
            tr("Favoritos", "Favorites") if fav_only else tr("Conexiones", "Connections")
        )
        if self._favorites_only == fav_only and (self._cards or self.grid_layout.count() > 0):
            return
        self._favorites_only = fav_only
        self.refresh()

    def set_search_query(self, text: str) -> None:
        self._search_text = text.strip().lower()
        self.refresh()

    def _set_group_filter(self, group: str) -> None:
        self._group_filter = group
        self.refresh()

    @staticmethod
    def _card_signature(c: ServerConnection) -> tuple:
        return (
            c.name,
            c.host,
            c.port,
            c.protocol,
            c.is_favorite,
            c.is_pinned_monitor,
            c.group,
            c.thumbnail_file,
        )

    def _rebuild_filter_pills(self, all_conns: list[ServerConnection]) -> None:
        groups = ["Todos"] + sorted({c.group or "General" for c in all_conns})
        if self._group_filter not in groups:
            self._group_filter = "Todos"

        total = len(all_conns)
        favs = sum(1 for c in all_conns if c.is_favorite)
        sig = (tuple(groups), self._group_filter, total, favs)
        if sig == self._pill_sig and self.filter_bar.count() > 0:
            return
        self._pill_sig = sig

        while self.filter_bar.count() > 0:
            item = self.filter_bar.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for g in groups:
            btn = QPushButton(g)
            btn.setObjectName("PillBtn")
            btn.setProperty("active", "true" if g == self._group_filter else "false")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, grp=g: self._set_group_filter(grp))
            self.filter_bar.addWidget(btn)

        stats = QLabel(f"{total} servidores · {favs} favoritos")
        stats.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_MUTED};")
        self._lbl_stats = stats
        self.filter_bar.addWidget(stats)

    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            all_conns = self.store.all()
            self._rebuild_filter_pills(all_conns)

            # Prune cards for deleted connections
            all_ids = {c.id for c in all_conns}
            for dead_id in [cid for cid in self._card_pool if cid not in all_ids]:
                _sig, dead_card = self._card_pool.pop(dead_id)
                dead_card.hide()
                dead_card.setParent(None)
                dead_card.deleteLater()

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
            self._filtered_conns = list(filtered)
            visible_ids = {c.id for c in filtered}

            # Detach items from layout; hide pooled ServerCards instead of destroying them
            while self.grid_layout.count() > 0:
                item = self.grid_layout.takeAt(0)
                w = item.widget()
                if w is None:
                    continue
                if isinstance(w, ServerCard):
                    if w.conn.id not in visible_ids:
                        w.hide()
                else:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            self._cards.clear()

            if not filtered:
                self._render_empty_state(bool(all_conns))
                self.filter_bar.activate()
                self.grid_layout.activate()
                self.filter_host.updateGeometry()
                self.grid_host.updateGeometry()
                self.update()
                return

            cols = max(1, (max(640, self.width() - 60)) // 320)
            for idx, conn in enumerate(filtered):
                sig = self._card_signature(conn)
                pooled = self._card_pool.get(conn.id)
                if pooled is not None and pooled[0] == sig:
                    card = pooled[1]
                    card.show()
                else:
                    if pooled is not None:
                        old_card = pooled[1]
                        old_card.hide()
                        old_card.setParent(None)
                        old_card.deleteLater()
                    card = ServerCard(conn, self.store.thumbnail_path(conn))
                    card.connect_requested.connect(self.connect_requested.emit)
                    card.connect_external_requested.connect(self.connect_external_requested.emit)
                    card.ping_requested.connect(self.ping_requested.emit)
                    card.ports_requested.connect(self.ports_requested.emit)
                    card.monitor_requested.connect(self.monitor_requested.emit)
                    card.search_requested.connect(self.search_requested.emit)
                    card.check_updates_requested.connect(self.check_single_update)
                    card.favorite_toggled.connect(self.favorite_toggled.emit)
                    card.pin_monitor_toggled.connect(self.pin_monitor_toggled.emit)
                    card.rename_requested.connect(self.rename_requested.emit)
                    card.edit_requested.connect(self.edit_requested.emit)
                    card.duplicate_requested.connect(self.duplicate_requested.emit)
                    card.delete_requested.connect(self.delete_requested.emit)
                    card.selected.connect(self.server_selected.emit)
                    self._card_pool[conn.id] = (sig, card)

                if conn.id in self._status_cache:
                    online, lat = self._status_cache[conn.id]
                    card.set_online_status(online, lat)
                if conn.id in self._update_cache:
                    card.set_update_status(self._update_cache[conn.id])

                row, col = divmod(idx, cols)
                self.grid_layout.addWidget(card, row, col)
                self._cards[conn.id] = card

            self.filter_bar.activate()
            self.grid_layout.activate()
            self.filter_host.updateGeometry()
            self.grid_host.updateGeometry()
            self.update()
        finally:
            self._refreshing = False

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

    def check_all_updates(self) -> None:
        conns = [c for c in self.store.all() if (c.host or "").strip()]
        self._start_update_batch(conns)

    def check_visible_updates(self) -> None:
        conns = [c for c in (self._filtered_conns or self.store.all()) if (c.host or "").strip()]
        self._start_update_batch(conns)

    def check_single_update(self, server_id: str) -> None:
        conn = self.store.get(server_id)
        if conn and (conn.host or "").strip():
            self._start_update_batch([conn])

    def _start_update_batch(self, conns: list[ServerConnection]) -> None:
        if not conns:
            return
        if self._update_worker is not None:
            retire_worker(self._update_worker, self._update_worker.update_result, self._update_worker.batch_finished)
            self._update_worker = None

        for c in conns:
            pending_res = UpdateCheckResult(
                server_id=c.id,
                status="checking",
                summary="> Windows Update: consultando...",
                detail=f"Consultando Windows Update en {c.host}...",
            )
            self._update_cache[c.id] = pending_res
            card = self._cards.get(c.id)
            if card:
                card.set_update_status(pending_res)

        self.btn_check_updates_all.setEnabled(False)
        wk = BatchWindowsUpdateWorker(conns, max_workers=4, parent=self)
        self._update_worker = wk
        wk.update_result.connect(self._on_update_result)
        wk.batch_finished.connect(self._on_update_batch_finished)
        wk.start()

    def _on_update_result(self, server_id: str, res: UpdateCheckResult) -> None:
        self._update_cache[server_id] = res
        card = self._cards.get(server_id)
        if card:
            card.set_update_status(res)

    def _on_update_batch_finished(self) -> None:
        self.btn_check_updates_all.setEnabled(True)

    def stop_status_checks(self) -> None:
        if self._ping_worker is not None:
            retire_worker(self._ping_worker, self._ping_worker.status_ready)
            self._ping_worker = None
        if self._update_worker is not None:
            retire_worker(self._update_worker, self._update_worker.update_result, self._update_worker.batch_finished)
            self._update_worker = None
        self.btn_ping_all.setEnabled(True)
        self.btn_check_updates_all.setEnabled(True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._cards:
            cols = max(1, (max(640, self.width() - 60)) // 320)
            if self.grid_layout.columnCount() != cols:
                self.refresh()

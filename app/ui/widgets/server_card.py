"""Server thumbnail preview card for Crashing-RDP dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ServerConnection
from app.services.update_checker import UpdateCheckResult
from app.ui.theme import Colors, svg_icon


class ThumbnailCanvas(QWidget):
    """Renders the rounded 16:9 last-session screenshot or a sleek dark placeholder."""

    _placeholder_cache: dict[tuple[int, int, str, str], QPixmap] = {}

    clicked = Signal()

    def __init__(self, conn: ServerConnection, thumb_path: Optional[Path], parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._thumb_path = thumb_path
        self._pixmap: Optional[QPixmap] = None
        self._scaled_cache: Optional[QPixmap] = None
        self._scaled_size: tuple[int, int] = (0, 0)
        self._hovered = False
        self.setFixedHeight(148)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reload_thumbnail(thumb_path)

    def reload_thumbnail(self, thumb_path: Optional[Path]) -> None:
        self._thumb_path = thumb_path
        self._pixmap = None
        self._scaled_cache = None
        self._scaled_size = (0, 0)
        if thumb_path and thumb_path.exists():
            pm = QPixmap(str(thumb_path))
            if not pm.isNull():
                self._pixmap = pm
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = QRectF(0, 0, self.width(), self.height())
        clip = QPainterPath()
        try:
            r = max(0.0, float(str(Colors.RADIUS_CARD).replace("px", "").strip()) - 2.0)
        except ValueError:
            r = 12.0
        clip.moveTo(0, rect.height())
        clip.lineTo(0, r)
        clip.quadTo(0, 0, r, 0)
        clip.lineTo(rect.width() - r, 0)
        clip.quadTo(rect.width(), 0, rect.width(), r)
        clip.lineTo(rect.width(), rect.height())
        clip.closeSubpath()
        p.setClipPath(clip)

        if self._pixmap is not None:
            cur_sz = (self.width(), self.height())
            if self._scaled_cache is None or self._scaled_size != cur_sz:
                self._scaled_cache = self._pixmap.scaled(
                    self.size(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._scaled_size = cur_sz
            scaled = self._scaled_cache
            sx = max(0, (scaled.width() - self.width()) // 2)
            sy = max(0, (scaled.height() - self.height()) // 2)
            p.drawPixmap(0, 0, scaled, sx, sy, self.width(), self.height())

            # Subtle bottom vignette for legibility
            vignette = QLinearGradient(0, rect.height() * 0.55, 0, rect.height())
            vignette.setColorAt(0.0, QColor(11, 13, 18, 0))
            vignette.setColorAt(1.0, QColor(11, 13, 18, 170))
            p.fillRect(rect, vignette)
        else:
            ph_key = (self.width(), self.height(), Colors.CURRENT_THEME, Colors.CURRENT_ACCENT)
            ph_pm = self._placeholder_cache.get(ph_key)
            if ph_pm is None:
                if len(self._placeholder_cache) > 24:
                    self._placeholder_cache.clear()
                ph_pm = QPixmap(self.width(), self.height())
                ph_pm.fill(Qt.GlobalColor.transparent)
                pp = QPainter(ph_pm)
                pp.setRenderHint(QPainter.RenderHint.Antialiasing)
                bg = QLinearGradient(0, 0, rect.width(), rect.height())
                bg.setColorAt(0.0, QColor(Colors.BG_PLOT))
                bg.setColorAt(1.0, QColor(Colors.BG_BASE))
                pp.fillRect(rect, bg)

                dot_col = QColor(Colors.ACCENT)
                dot_col.setAlpha(40)
                pp.setPen(QPen(dot_col, 1))
                for gx in range(16, int(rect.width()), 24):
                    for gy in range(16, int(rect.height()), 24):
                        pp.drawPoint(gx, gy)

                box = QRectF(rect.width() / 2 - 28, rect.height() / 2 - 26, 56, 36)
                outline_col = QColor(Colors.ACCENT_BORDER if Colors.IS_AERO else Colors.BORDER_STRONG)
                if not outline_col.isValid():
                    outline_col = QColor(Colors.ACCENT)
                pp.setPen(QPen(outline_col, 1.6))
                fill_col = QColor(Colors.BG_PLOT if Colors.IS_AERO else Colors.BG_ELEVATED)
                if not fill_col.isValid():
                    fill_col = QColor(Colors.BG_BASE)
                fill_col.setAlpha(180)
                pp.setBrush(fill_col)
                pp.drawRoundedRect(box, 6, 6)
                pp.drawLine(
                    int(rect.width() / 2 - 12),
                    int(box.bottom() + 6),
                    int(rect.width() / 2 + 12),
                    int(box.bottom() + 6),
                )
                pp.drawLine(
                    int(rect.width() / 2),
                    int(box.bottom()),
                    int(rect.width() / 2),
                    int(box.bottom() + 6),
                )

                pp.setPen(QColor(Colors.TEXT_MUTED))
                pp.setFont(QFont("Segoe UI Variable", 8.5))
                pp.drawText(
                    QRectF(10, box.bottom() + 12, rect.width() - 20, 22),
                    Qt.AlignmentFlag.AlignCenter,
                    "Sin captura previa · Conectá para generar miniatura",
                )
                pp.end()
                self._placeholder_cache[ph_key] = ph_pm
            p.drawPixmap(0, 0, ph_pm)

        # Hover overlay hint
        if self._hovered:
            hov = QColor(Colors.ACCENT)
            hov.setAlpha(36)
            p.fillRect(rect, hov)
            pill = QRectF(rect.width() / 2 - 66, rect.height() / 2 - 16, 132, 32)
            p.setPen(QPen(QColor(Colors.ACCENT), 1))
            p.setBrush(QColor(Colors.BG_SURFACE))
            p.drawRoundedRect(pill, 16, 16)
            p.setPen(QColor(Colors.TEXT_PRIMARY))
            p.setFont(QFont("Segoe UI Variable", 9.5, QFont.Weight.DemiBold))
            pill_label = "Abrir sesión VNC" if self._conn.is_vnc else "Abrir sesión RDP"
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, pill_label)

        p.end()


class ServerCard(QFrame):
    """Rich dashboard card with last-connection thumbnail, status, favorite, and quick actions."""

    connect_requested = Signal(str)
    connect_external_requested = Signal(str)
    ping_requested = Signal(str)
    ports_requested = Signal(str)
    monitor_requested = Signal(str)
    search_requested = Signal(str)
    check_updates_requested = Signal(str)
    favorite_toggled = Signal(str)
    pin_monitor_toggled = Signal(str)
    rename_requested = Signal(str)
    edit_requested = Signal(str)
    duplicate_requested = Signal(str)
    delete_requested = Signal(str)
    selected = Signal(str)

    def __init__(self, conn: ServerConnection, thumb_path: Optional[Path], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.conn = conn
        self.setMinimumWidth(260)
        self.setMaximumWidth(350)
        self.setFixedHeight(262)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 10)
        root.setSpacing(0)

        # Thumbnail container with overlay pills
        self.thumb = ThumbnailCanvas(conn, thumb_path, self)
        self.thumb.setFixedHeight(134)
        self.thumb.clicked.connect(self._on_connect)
        root.addWidget(self.thumb)

        overlay = QHBoxLayout(self.thumb)
        overlay.setContentsMargins(10, 10, 10, 10)
        overlay.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.status_pill = QLabel("● Sin probar")
        self.status_pill.setStyleSheet(
            "background-color: rgba(11, 13, 18, 0.78); color: #94A3B8; "
            "border: 1px solid rgba(148, 163, 184, 0.25); border-radius: 10px; "
            "padding: 3px 9px; font-size: 11px; font-weight: 600;"
        )
        overlay.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        overlay.addStretch(1)

        self.btn_fav = QPushButton()
        self.btn_fav.setFixedSize(28, 28)
        self.btn_fav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fav.setToolTip("Agregar o quitar de favoritos")
        self.btn_fav.setStyleSheet(
            "QPushButton { background-color: rgba(11, 13, 18, 0.78); "
            "border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 14px; padding: 0px; }"
            "QPushButton:hover { background-color: rgba(30, 37, 56, 0.92); }"
        )
        self.btn_fav.clicked.connect(lambda: self.favorite_toggled.emit(self.conn.id))
        self._refresh_fav_icon()
        overlay.addWidget(self.btn_fav, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)

        # Body metadata (minimalist, compact)
        body = QVBoxLayout()
        body.setContentsMargins(12, 8, 12, 0)
        body.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self.lbl_name = QLabel(conn.name or conn.host)
        self.lbl_name.setStyleSheet(
            f"font-size: 13.5px; font-weight: 600; color: {Colors.TEXT_PRIMARY};"
        )
        title_row.addWidget(self.lbl_name, 1)

        if conn.is_vnc:
            self.lbl_proto_badge = QLabel("VNC")
            self.lbl_proto_badge.setToolTip("Conexión VNC (RFB)")
            self.lbl_proto_badge.setStyleSheet(
                "background-color: rgba(168, 85, 247, 0.22); color: #D8B4FE; "
                "border: 1px solid rgba(168, 85, 247, 0.50); border-radius: 5px; "
                "padding: 1px 6px; font-size: 10px; font-weight: 700; letter-spacing: 0.5px;"
            )
            title_row.addWidget(self.lbl_proto_badge)

        btn_more = QPushButton()
        btn_more.setObjectName("IconBtn")
        btn_more.setFixedSize(24, 24)
        btn_more.setIcon(svg_icon("dots", Colors.TEXT_SECONDARY, 14))
        btn_more.setToolTip("Opciones (Ping, Puertos, Monitor, Editar...)")
        btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_more.clicked.connect(lambda: self._open_context_menu(btn_more))
        self._btn_more = btn_more
        title_row.addWidget(btn_more)
        body.addLayout(title_row)

        user_txt = f" · {conn.full_username}" if conn.full_username else ""
        self.lbl_addr = QLabel(f"{conn.display_address}{user_txt}")
        self.lbl_addr.setObjectName("Mono")
        self.lbl_addr.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_MUTED};")
        body.addWidget(self.lbl_addr)

        body.addSpacing(6)

        # Compact action row
        actions = QHBoxLayout()
        actions.setSpacing(4)

        btn_connect = QPushButton(" Conectar")
        btn_connect.setObjectName("PrimaryBtn")
        btn_connect.setFixedHeight(28)
        btn_connect.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_connect.clicked.connect(self._on_connect)
        self._btn_connect = btn_connect
        self._apply_connect_style()
        actions.addWidget(btn_connect, 1)

        self._action_btns: list[tuple[str, QPushButton]] = []
        for icon_name, tip, sig in (
            ("activity", "Ping", self.ping_requested),
            ("shield", "Puertos", self.ports_requested),
            ("cpu", "Monitor", self.monitor_requested),
        ):
            btn = QPushButton()
            btn.setObjectName("IconBtn")
            btn.setFixedSize(28, 28)
            btn.setIcon(svg_icon(icon_name, Colors.TEXT_MUTED, 14))
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, s=sig: self._emit_with_select(s))
            actions.addWidget(btn)
            self._action_btns.append((icon_name, btn))

        self._last_update_result: Optional[UpdateCheckResult] = None
        self.btn_win_update = QPushButton()
        self.btn_win_update.setObjectName("IconBtn")
        self.btn_win_update.setFixedSize(28, 28)
        self.btn_win_update.setIcon(svg_icon("win_update", Colors.TEXT_MUTED, 14))
        self.btn_win_update.setToolTip("Chequear Windows Update")
        self.btn_win_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_win_update.clicked.connect(lambda: self._emit_with_select(self.check_updates_requested))
        actions.addWidget(self.btn_win_update)

        body.addLayout(actions)
        body.addSpacing(5)

        self.lbl_update_console = QLabel("> Windows Update: pendiente de chequeo")
        self.lbl_update_console.setObjectName("Mono")
        self.lbl_update_console.setToolTip("Estado de Windows Update sin abrir sesión RDP")
        self.lbl_update_console.setFixedHeight(22)
        self.lbl_update_console.setStyleSheet(
            "background-color: rgba(8, 12, 20, 0.72); color: #94A3B8; "
            "border: 1px solid rgba(148, 163, 184, 0.22); border-radius: 5px; "
            "padding: 2px 7px; font-family: Consolas, 'Cascadia Mono', monospace; font-size: 10.5px;"
        )
        body.addWidget(self.lbl_update_console)
        root.addLayout(body)

    def _emit_with_select(self, sig) -> None:
        self.selected.emit(self.conn.id)
        sig.emit(self.conn.id)

    def _on_connect(self) -> None:
        self.selected.emit(self.conn.id)
        self.connect_requested.emit(self.conn.id)

    def _refresh_fav_icon(self) -> None:
        if self.conn.is_favorite:
            self.btn_fav.setIcon(svg_icon("star_filled", Colors.WARNING, 15))
        else:
            self.btn_fav.setIcon(svg_icon("star", Colors.TEXT_SECONDARY, 15))

    def _apply_connect_style(self) -> None:
        btn_connect = self._btn_connect
        btn_connect.setIcon(svg_icon("play", Colors.ON_ACCENT, 11))
        if Colors.IS_AERO:
            btn_connect.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 rgba(145, 232, 255, 0.92), stop:0.48 rgba(24, 178, 240, 0.88), "
                f"stop:0.51 rgba(4, 134, 206, 0.92), stop:1 rgba(38, 198, 255, 0.92)); "
                f"color: #FFFFFF; border: 1px solid rgba(215, 248, 255, 0.80); "
                f"border-radius: {Colors.RADIUS_CTRL}; font-weight: 600; font-size: 12px; padding: 2px 10px; }}"
                f"QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 rgba(180, 242, 255, 0.98), stop:0.48 rgba(56, 202, 255, 0.95), "
                f"stop:0.51 rgba(14, 158, 230, 0.96), stop:1 rgba(76, 218, 255, 0.98)); }}"
            )
        elif Colors.IS_DARK_AERO:
            btn_connect.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 {Colors.ACCENT_BORDER}, stop:0.48 {Colors.ACCENT_HOVER}, "
                f"stop:0.52 {Colors.ACCENT}, stop:1 {Colors.ACCENT_HOVER}); "
                f"color: {Colors.ON_ACCENT}; border: 1px solid {Colors.ACCENT_BORDER}; "
                f"border-radius: {Colors.RADIUS_CTRL}; font-weight: 700; font-size: 12px; padding: 2px 10px; }}"
                f"QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 {Colors.ACCENT_BORDER}, stop:0.50 {Colors.ACCENT_HOVER}, stop:1 {Colors.ACCENT}); }}"
            )
        elif Colors.CURRENT_THEME == "vapewave":
            btn_connect.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                f"stop:0 #FF2A85, stop:1 #B81DFF); color: #FFFFFF; border: 1px solid #00F0FF; "
                f"border-radius: {Colors.RADIUS_CTRL}; font-weight: 700; font-size: 12px; padding: 2px 10px; }}"
                f"QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                f"stop:0 #FF56A1, stop:1 #CE4DFF); }}"
            )
        elif Colors.CURRENT_THEME == "black_mesa":
            btn_connect.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 #FB923C, stop:0.5 #F97316, stop:1 #C2410C); color: #110B04; border: 1px solid #FDBA74; "
                f"border-radius: {Colors.RADIUS_CTRL}; font-weight: 700; font-size: 12px; padding: 2px 10px; }}"
                f"QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 #FDBA74, stop:1 #F97316); }}"
            )
        elif Colors.IS_FROST:
            btn_connect.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 #7DD3FC, stop:0.48 #29C8F5, stop:1 #0284C7); color: #04111D; border: 1px solid #BAE6FD; "
                f"border-radius: {Colors.RADIUS_CTRL}; font-weight: 700; font-size: 12px; padding: 2px 10px; }}"
                f"QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 #BAE6FD, stop:1 #38BDF8); }}"
            )
        else:
            btn_connect.setStyleSheet(
                f"QPushButton {{ background-color: {Colors.ACCENT}; color: {Colors.ON_ACCENT}; "
                f"border: 1px solid {Colors.ACCENT_BORDER}; border-radius: {Colors.RADIUS_CTRL}; "
                f"font-weight: 600; font-size: 12px; padding: 2px 10px; }}"
                f"QPushButton:hover {{ background-color: {Colors.ACCENT_HOVER}; }}"
            )

    def refresh_theme(self) -> None:
        """Updates colors and icons in-place without destroying/recreating cards."""
        self.lbl_name.setStyleSheet(f"font-size: 13.5px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self.lbl_addr.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_MUTED};")
        self._btn_more.setIcon(svg_icon("dots", Colors.TEXT_SECONDARY, 14))
        self._refresh_fav_icon()
        self._apply_connect_style()
        for icon_name, btn in self._action_btns:
            btn.setIcon(svg_icon(icon_name, Colors.TEXT_MUTED, 14))
        if self._last_update_result is not None:
            self.set_update_status(self._last_update_result)
        else:
            self.btn_win_update.setIcon(svg_icon("win_update", Colors.TEXT_MUTED, 14))

    def set_online_status(self, online: bool, latency_ms: Optional[float]) -> None:
        if online:
            lat = f" · {latency_ms:.0f} ms" if latency_ms is not None else ""
            self.status_pill.setText(f"● Online{lat}")
            self.status_pill.setStyleSheet(
                "background-color: rgba(11, 13, 18, 0.82); color: #4ADE80; "
                "border: 1px solid rgba(34, 197, 94, 0.45); border-radius: 10px; "
                "padding: 3px 9px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.status_pill.setText("● Sin respuesta")
            self.status_pill.setStyleSheet(
                "background-color: rgba(11, 13, 18, 0.82); color: #F87171; "
                "border: 1px solid rgba(239, 68, 68, 0.42); border-radius: 10px; "
                "padding: 3px 9px; font-size: 11px; font-weight: 600;"
            )

    def set_update_status(self, result: UpdateCheckResult) -> None:
        self._last_update_result = result
        self.lbl_update_console.setText(result.summary)
        self.lbl_update_console.setToolTip(result.detail or result.summary)
        st = result.status
        if st == "up_to_date":
            fg, brd, ico_col = "#4ADE80", "rgba(34, 197, 94, 0.35)", Colors.SUCCESS
        elif st == "pending":
            fg, brd, ico_col = "#FBBF24", "rgba(245, 158, 11, 0.45)", Colors.WARNING
        elif st == "reboot":
            fg, brd, ico_col = "#FB923C", "rgba(249, 115, 22, 0.45)", "#FB923C"
        elif st == "checking":
            fg, brd, ico_col = "#60A5FA", "rgba(59, 130, 246, 0.40)", Colors.CYAN
        else:
            fg, brd, ico_col = "#94A3B8", "rgba(148, 163, 184, 0.22)", Colors.TEXT_MUTED

        self.lbl_update_console.setStyleSheet(
            f"background-color: rgba(8, 12, 20, 0.78); color: {fg}; "
            f"border: 1px solid {brd}; border-radius: 5px; "
            f"padding: 2px 7px; font-family: Consolas, 'Cascadia Mono', monospace; font-size: 10.5px;"
        )
        self.btn_win_update.setIcon(svg_icon("win_update", ico_col, 14))

    def reload_thumbnail(self, thumb_path: Optional[Path]) -> None:
        self.thumb.reload_thumbnail(thumb_path)

    def _open_context_menu(self, anchor: QWidget) -> None:
        self.selected.emit(self.conn.id)
        menu = QMenu(self)
        menu.addAction(svg_icon("monitor", Colors.ACCENT, 15), "Conectar en pestaña", lambda: self.connect_requested.emit(self.conn.id))
        if not self.conn.is_vnc:
            import sys
            ext_lbl = "Abrir en ventana externa (mstsc.exe)" if sys.platform == "win32" else "Abrir en cliente RDP externo"
            menu.addAction(svg_icon("external", Colors.TEXT_SECONDARY, 15), ext_lbl, lambda: self.connect_external_requested.emit(self.conn.id))
        menu.addSeparator()
        menu.addAction(svg_icon("activity", Colors.CYAN, 15), "Prueba de Ping", lambda: self.ping_requested.emit(self.conn.id))
        menu.addAction(svg_icon("shield", Colors.SUCCESS, 15), "Escaneo de Puertos", lambda: self.ports_requested.emit(self.conn.id))
        menu.addAction(svg_icon("cpu", Colors.WARNING, 15), "Monitor CPU / RAM / Disco", lambda: self.monitor_requested.emit(self.conn.id))
        menu.addAction(svg_icon("search", Colors.ACCENT, 15), "Buscar archivos (C:\\ / C$)", lambda: self.search_requested.emit(self.conn.id))
        menu.addAction(svg_icon("win_update", Colors.CYAN, 15), "Chequear Windows Update", lambda: self.check_updates_requested.emit(self.conn.id))
        menu.addSeparator()
        fav_label = "Quitar de favoritos" if self.conn.is_favorite else "Agregar a favoritos"
        menu.addAction(svg_icon("star", Colors.WARNING, 15), fav_label, lambda: self.favorite_toggled.emit(self.conn.id))
        pin_label = "Quitar del Panel de Estado" if self.conn.is_pinned_monitor else "Fijar en Panel de Estado"
        menu.addAction(svg_icon("pin", Colors.CYAN, 15), pin_label, lambda: self.pin_monitor_toggled.emit(self.conn.id))
        menu.addAction(svg_icon("tag", Colors.ACCENT, 15), "Renombrar alias...", lambda: self.rename_requested.emit(self.conn.id))
        menu.addAction(svg_icon("edit", Colors.TEXT_PRIMARY, 15), "Editar conexión", lambda: self.edit_requested.emit(self.conn.id))
        menu.addAction(svg_icon("server", Colors.TEXT_SECONDARY, 15), "Duplicar", lambda: self.duplicate_requested.emit(self.conn.id))
        menu.addSeparator()
        menu.addAction(svg_icon("trash", Colors.DANGER, 15), "Eliminar servidor", lambda: self.delete_requested.emit(self.conn.id))
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height() + 4)))

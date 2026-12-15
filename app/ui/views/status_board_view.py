"""Pinned multi-server Status Board with compact metric tiles and expandable detail view."""

from __future__ import annotations

from collections import deque
from typing import Optional

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QMouseEvent, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.models import DiskMetric, ServerConnection, SystemMetrics, format_net_rate
from app.core.settings import AppSettings
from app.core.storage import ConnectionStore
from app.core.thread_utils import retire_worker
from app.services.monitor_service import BatchMonitorWorker
from app.ui.theme import Colors, svg_icon, svg_pixmap
from app.ui.widgets.charts import DonutGaugeWidget, MiniSparklineWidget, SparklineWidget
from app.ui.widgets.timer_control import RefreshTimerControl


_LOCAL_PIN_ID = "__local_pc__"


def _bar_color(pct: float, normal: str) -> str:
    if pct >= 90.0:
        return Colors.DANGER
    if pct >= 75.0:
        return Colors.WARNING
    return normal


class _MetricMiniBar(QWidget):
    """Single compact horizontal bar row (Label + value + slim 5px bar)."""

    def __init__(self, label: str, base_color: str, parent=None) -> None:
        super().__init__(parent)
        self._base_color = base_color

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(label)
        lbl.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY}; font-weight: 500;")
        self._lbl_title = lbl
        self.lbl_val = QLabel("--")
        self.lbl_val.setObjectName("Mono")
        self.lbl_val.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_PRIMARY};")
        top.addWidget(lbl)
        top.addStretch(1)
        top.addWidget(self.lbl_val)
        lay.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self._last_pct = 0.0
        self._apply_bar_style(self._base_color)
        lay.addWidget(self.bar)

    def refresh_theme(self, base_color: str) -> None:
        self._base_color = base_color
        self._lbl_title.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY}; font-weight: 500;")
        self.lbl_val.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_PRIMARY};")
        self._apply_bar_style(_bar_color(self._last_pct, self._base_color))

    def _apply_bar_style(self, color: str) -> None:
        self.bar.setStyleSheet(
            f"QProgressBar {{ background-color: {Colors.BG_PLOT}; border: none; border-radius: 3px; "
            f"min-height: 5px; max-height: 5px; }}"
            f"QProgressBar::chunk {{ background-color: {color}; border-radius: 3px; }}"
        )

    def set_metric(self, percent: float, text: str) -> None:
        pct = max(0.0, min(100.0, float(percent)))
        self._last_pct = pct
        self.bar.setValue(int(round(pct)))
        self.lbl_val.setText(text)
        self._apply_bar_style(_bar_color(pct, self._base_color))


class ResponsiveFlowLayout(QLayout):
    """Row-wrapping flow layout honoring custom-resized tiles while default tiles adapt responsively."""

    def __init__(self, parent=None, spacing: int = 12) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacing = spacing
        self.setContentsMargins(0, 2, 2, 10)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def index_of_widget(self, widget: QWidget) -> int:
        for i, item in enumerate(self._items):
            if item.widget() is widget:
                return i
        return -1

    def move_widget(self, from_idx: int, to_idx: int) -> bool:
        if (
            from_idx == to_idx
            or not (0 <= from_idx < len(self._items))
            or not (0 <= to_idx < len(self._items))
        ):
            return False
        item = self._items.pop(from_idx)
        self._items.insert(to_idx, item)
        return True

    def widget_order(self) -> list[QWidget]:
        return [it.widget() for it in self._items if it.widget() is not None]

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, max(260, width), 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        return QSize(280, 240)

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        eff = rect.adjusted(left, top, -right, -bottom)
        avail_w = max(260, eff.width())
        sp = self._spacing

        # Group items into responsive rows
        rows: list[list[tuple[QLayoutItem, bool, int, int]]] = []
        curr_row: list[tuple[QLayoutItem, bool, int, int]] = []
        curr_w = 0

        for item in self._items:
            w = item.widget()
            if w is None:
                continue
            if isinstance(w, _CompactStatusTile):
                is_custom = w.has_custom_size
                req_w = min(w.custom_width, avail_w) if is_custom else 280
                req_h = w.custom_height if is_custom else _CompactStatusTile.DEFAULT_H
            else:
                hint = item.sizeHint()
                is_custom = True
                req_w = min(hint.width(), avail_w)
                req_h = hint.height()

            needed = req_w if not curr_row else (curr_w + sp + req_w)
            if curr_row and needed > avail_w:
                rows.append(curr_row)
                curr_row = [(item, is_custom, req_w, req_h)]
                curr_w = req_w
            else:
                curr_row.append((item, is_custom, req_w, req_h))
                curr_w = needed

        if curr_row:
            rows.append(curr_row)

        total_widgets = sum(1 for it in self._items if it.widget() is not None)
        any_custom = any(
            is_c for row in rows for _it, is_c, _rw, _rh in row
        )
        max_cols = max(1, (avail_w + sp) // (280 + sp))
        uniform_cols = max(1, min(max_cols, total_widgets))
        uniform_col_w = max(
            268,
            min(580 if uniform_cols <= 2 else 440, (avail_w - sp * (uniform_cols - 1)) // uniform_cols),
        )

        y = eff.y()
        for row in rows:
            # Compute final widths: custom tiles keep their exact width; default tiles share space responsively
            n = len(row)
            total_sp = sp * max(0, n - 1)
            custom_w_sum = sum(rw for _it, is_c, rw, _rh in row if is_c)
            default_cnt = sum(1 for _it, is_c, _rw, _rh in row if not is_c)

            if default_cnt > 0:
                if not any_custom:
                    def_w = uniform_col_w
                else:
                    rem = max(0, avail_w - total_sp - custom_w_sum)
                    def_w = max(268, min(440, rem // default_cnt))
            else:
                def_w = 300

            row_h = max(rh for _it, _ic, _rw, rh in row)
            x = eff.x()
            for item, is_custom, rw, rh in row:
                final_w = min(rw, avail_w) if is_custom else min(def_w, avail_w)
                final_h = rh
                if not test_only:
                    w_obj = item.widget()
                    if w_obj is not None:
                        w_obj.setGeometry(QRect(x, y, final_w, final_h))
                    else:
                        item.setGeometry(QRect(x, y, final_w, final_h))
                x += final_w + sp

            y += row_h + sp

        total_h = (y - sp if rows else eff.y()) - rect.y() + bottom
        return max(200, total_h)


class _TileResizeGrip(QWidget):
    """Subtle bottom-right corner handle to freely resize an individual server status tile."""

    drag_started = Signal()
    drag_delta = Signal(int, int)
    drag_finished = Signal()
    reset_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("Arrastrá esta esquina para cambiar el tamaño · Doble clic para restaurar")
        self._dragging = False
        self._hovered = False
        self._origin = QPoint()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._origin = event.globalPosition().toPoint()
            self.drag_started.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            cur = event.globalPosition().toPoint()
            delta = cur - self._origin
            self.drag_delta.emit(delta.x(), delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.drag_finished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.reset_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(Colors.ACCENT if (self._hovered or self._dragging) else Colors.TEXT_MUTED)
        if not col.isValid():
            col = QColor("#94A3B8")
        pen = QPen(col, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        w, h = self.width(), self.height()
        p.drawLine(w - 4, h - 10, w - 10, h - 4)
        p.drawLine(w - 4, h - 6, w - 6, h - 4)
        p.drawLine(w - 4, h - 14, w - 14, h - 4)
        p.end()


class _CompactStatusTile(QFrame):
    """Resizable pinned server card displaying CPU, RAM, Disk, and live RX/TX network graphs."""

    DEFAULT_W = 300
    DEFAULT_H = 254
    MIN_W = 260
    MIN_H = 236
    MAX_H = 1200

    expand_requested = Signal(str)
    unpin_requested = Signal(str)
    connect_requested = Signal(str)
    size_changing = Signal(str, int, int)
    size_committed = Signal(str, int, int)
    size_reset = Signal(str)
    move_started = Signal(str)
    move_dragged = Signal(str, object)   # server_id, QPoint globalPos
    move_finished = Signal(str)

    def __init__(
        self,
        conn: ServerConnection,
        custom_size: Optional[tuple[int, int]] = None,
        max_width_provider=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.conn = conn
        self._max_width_provider = max_width_provider
        self._has_custom_size = custom_size is not None
        self._custom_w = custom_size[0] if custom_size else self.DEFAULT_W
        self._custom_h = custom_size[1] if custom_size else self.DEFAULT_H
        self._drag_start_w = self._custom_w
        self._drag_start_h = self._custom_h
        self._last_metrics: Optional[SystemMetrics] = None
        self._drag_press_pos: Optional[QPoint] = None
        self._is_dragging_tile = False

        self.setMinimumSize(self.MIN_W, self.MIN_H)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 10, 6)
        root.setSpacing(6)

        # Draggable top header bar: grab here to reorder freely
        self.header_bar = QWidget()
        self.header_bar.setCursor(Qt.CursorShape.OpenHandCursor)
        self.header_bar.setToolTip("Arrastrá desde acá para mover este servidor a otra posición")
        self.header_bar.setStyleSheet("background: transparent;")
        hdr = QHBoxLayout(self.header_bar)
        hdr.setContentsMargins(0, 2, 0, 2)
        hdr.setSpacing(6)

        self.lbl_dot = QLabel("●")
        self.lbl_dot.setStyleSheet(f"color: {Colors.WARNING}; font-size: 11px;")
        self.lbl_dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hdr.addWidget(self.lbl_dot)

        self.lbl_name = QLabel(conn.name or conn.host)
        self.lbl_name.setStyleSheet(
            f"font-size: 13.5px; font-weight: 600; color: {Colors.TEXT_PRIMARY};"
        )
        self.lbl_name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hdr.addWidget(self.lbl_name, 1)

        btn_exp = QPushButton()
        btn_exp.setObjectName("IconBtn")
        btn_exp.setFixedSize(24, 24)
        btn_exp.setIcon(svg_icon("maximize", Colors.CYAN, 13))
        btn_exp.setToolTip("Agrandar vista detallada")
        btn_exp.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exp.clicked.connect(lambda: self.expand_requested.emit(self.conn.id))
        self._btn_exp = btn_exp
        hdr.addWidget(btn_exp)

        btn_unpin = QPushButton()
        btn_unpin.setObjectName("IconBtn")
        btn_unpin.setFixedSize(24, 24)
        btn_unpin.setIcon(svg_icon("close", Colors.TEXT_MUTED, 12))
        btn_unpin.setToolTip("Quitar del panel")
        btn_unpin.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_unpin.clicked.connect(lambda: self.unpin_requested.emit(self.conn.id))
        self._btn_unpin = btn_unpin
        hdr.addWidget(btn_unpin)
        root.addWidget(self.header_bar)

        # Meta line + live server clock badge
        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(6)

        self.lbl_meta = QLabel(f"{conn.display_address} · Consultando...")
        self.lbl_meta.setObjectName("Mono")
        self.lbl_meta.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_MUTED};")
        meta_row.addWidget(self.lbl_meta, 1)

        self.clock_badge = QFrame()
        self.clock_badge.setToolTip("Hora actual del servidor")
        self.clock_badge.setStyleSheet(
            f"QFrame {{ background-color: {Colors.BG_ELEVATED}; "
            f"border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: 4px; }}"
        )
        cb_lay = QHBoxLayout(self.clock_badge)
        cb_lay.setContentsMargins(5, 1, 5, 1)
        cb_lay.setSpacing(4)
        self.lbl_clock_ico = QLabel()
        self.lbl_clock_ico.setPixmap(svg_pixmap("clock", Colors.CYAN, 11))
        self.lbl_clock_ico.setStyleSheet("border: none; background: transparent;")
        cb_lay.addWidget(self.lbl_clock_ico)
        self.lbl_clock = QLabel("--:--:--")
        self.lbl_clock.setObjectName("Mono")
        self.lbl_clock.setStyleSheet(
            f"font-size: 10.5px; font-weight: 600; color: {Colors.CYAN}; border: none; background: transparent;"
        )
        cb_lay.addWidget(self.lbl_clock)
        meta_row.addWidget(self.clock_badge, 0)
        root.addLayout(meta_row)

        # 3 compact resource bars
        self.bar_cpu = _MetricMiniBar("CPU", Colors.ACCENT)
        self.bar_ram = _MetricMiniBar("RAM", Colors.CYAN)
        self.bar_disk = _MetricMiniBar("Disco", Colors.SUCCESS)
        root.addWidget(self.bar_cpu)
        root.addWidget(self.bar_ram)
        root.addWidget(self.bar_disk)

        # Extra hardware/drives summary shown automatically when user stretches tile taller
        self.lbl_extra_hw = QLabel("")
        self.lbl_extra_hw.setVisible(False)
        self.lbl_extra_hw.setWordWrap(True)
        self.lbl_extra_hw.setObjectName("Mono")
        self.lbl_extra_hw.setStyleSheet(f"font-size: 10.5px; color: {Colors.TEXT_SECONDARY}; padding-top: 2px;")
        root.addWidget(self.lbl_extra_hw)

        # Two responsive live graphs for Incoming (RX) and Outgoing (TX) network traffic
        self.net_row_widget = QWidget()
        self.net_row_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        net_row = QHBoxLayout(self.net_row_widget)
        net_row.setContentsMargins(0, 2, 0, 0)
        net_row.setSpacing(6)
        self.mini_rx = MiniSparklineWidget("↓ Red Ent.", Colors.CYAN)
        self.mini_tx = MiniSparklineWidget("↑ Red Sal.", Colors.TX_COLOR)
        net_row.addWidget(self.mini_rx, 1)
        net_row.addWidget(self.mini_tx, 1)
        root.addWidget(self.net_row_widget, 1)

        # Compact error notice (only shown when unreachable)
        self.lbl_err = QLabel("")
        self.lbl_err.setVisible(False)
        self.lbl_err.setWordWrap(True)
        self.lbl_err.setStyleSheet("font-size: 11px; color: #FCA5A5;")
        root.addWidget(self.lbl_err)

        # Footer strip with RDP quick button + corner resize handle
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 2, 0, 0)
        foot.setSpacing(6)
        self.lbl_foot = QLabel("Esperando...")
        self.lbl_foot.setStyleSheet(f"font-size: 10.5px; color: {Colors.TEXT_MUTED};")
        foot.addWidget(self.lbl_foot, 1)

        self._btn_rdp: Optional[QPushButton] = None
        if conn.id != _LOCAL_PIN_ID:
            btn_rdp = QPushButton()
            btn_rdp.setObjectName("IconBtn")
            btn_rdp.setFixedSize(22, 22)
            btn_rdp.setIcon(svg_icon("monitor", Colors.TEXT_SECONDARY, 13))
            btn_rdp.setToolTip("Conectar RDP")
            btn_rdp.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_rdp.clicked.connect(lambda: self.connect_requested.emit(self.conn.id))
            self._btn_rdp = btn_rdp
            foot.addWidget(btn_rdp)

        self.grip = _TileResizeGrip(self)
        self.grip.drag_started.connect(self._on_grip_start)
        self.grip.drag_delta.connect(self._on_grip_delta)
        self.grip.drag_finished.connect(self._on_grip_finish)
        self.grip.reset_requested.connect(self._on_grip_reset)
        foot.addWidget(self.grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)

        root.addLayout(foot)

    @property
    def has_custom_size(self) -> bool:
        return self._has_custom_size

    @property
    def custom_width(self) -> int:
        return self._custom_w

    @property
    def custom_height(self) -> int:
        return self._custom_h

    def sizeHint(self) -> QSize:
        return QSize(self._custom_w, self._custom_h)

    def _on_grip_start(self) -> None:
        self._drag_start_w = max(self.MIN_W, self.width())
        self._drag_start_h = max(self.MIN_H, self.height())

    def _on_grip_delta(self, dx: int, dy: int) -> None:
        max_w = 1400
        if callable(self._max_width_provider):
            max_w = max(360, int(self._max_width_provider()))
        new_w = max(self.MIN_W, min(max_w, self._drag_start_w + dx))
        new_h = max(self.MIN_H, min(self.MAX_H, self._drag_start_h + dy))
        self._has_custom_size = True
        self._custom_w = new_w
        self._custom_h = new_h
        self._update_extra_detail_visibility()
        self.lbl_foot.setText(f"{new_w} × {new_h} px")
        self.size_changing.emit(self.conn.id, new_w, new_h)

    def _on_grip_finish(self) -> None:
        if self._has_custom_size:
            self.size_committed.emit(self.conn.id, self._custom_w, self._custom_h)
            if self._last_metrics and not self._last_metrics.error:
                self.lbl_foot.setText(f"{self._last_metrics.source} · {self._last_metrics.timestamp}")

    def _on_grip_reset(self) -> None:
        self._has_custom_size = False
        self._custom_w = self.DEFAULT_W
        self._custom_h = self.DEFAULT_H
        self._update_extra_detail_visibility()
        self.size_reset.emit(self.conn.id)

    def _update_extra_detail_visibility(self) -> None:
        show_extra = (
            self._last_metrics is not None
            and not self._last_metrics.error
            and max(self.height(), self._custom_h) >= 315
        )
        self.lbl_extra_hw.setVisible(show_extra)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_extra_detail_visibility()

    def set_drag_highlight(self, active: bool) -> None:
        if active:
            self.setStyleSheet(
                f"QFrame#Card {{ border: 2px solid {Colors.ACCENT}; }}"
            )
            self.header_bar.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            self.setStyleSheet("")
            self.header_bar.setCursor(Qt.CursorShape.OpenHandCursor)

    def _in_drag_zone(self, local_pos: QPoint) -> bool:
        # Top header bar + meta strip (top ~52px), excluding the right action buttons
        return local_pos.y() <= 54 and local_pos.x() < (self.width() - 62)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._in_drag_zone(event.position().toPoint()):
            self._drag_press_pos = event.globalPosition().toPoint()
            self._is_dragging_tile = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            gpos = event.globalPosition().toPoint()
            if not self._is_dragging_tile:
                if (gpos - self._drag_press_pos).manhattanLength() >= 6:
                    self._is_dragging_tile = True
                    self.set_drag_highlight(True)
                    self.raise_()
                    self.move_started.emit(self.conn.id)
            if self._is_dragging_tile:
                self.move_dragged.emit(self.conn.id, gpos)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_press_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            was_dragging = self._is_dragging_tile
            self._drag_press_pos = None
            self._is_dragging_tile = False
            if was_dragging:
                self.set_drag_highlight(False)
                self.move_finished.emit(self.conn.id)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.expand_requested.emit(self.conn.id)
            return
        super().mouseDoubleClickEvent(event)

    def refresh_theme(self) -> None:
        """Refreshes tile fonts, icons, bars, and sparkline colors in-place without recreating tiles."""
        if self._last_metrics is not None and self._last_metrics.error:
            dot_col = Colors.DANGER
        elif self._last_metrics is not None:
            dot_col = Colors.SUCCESS
        else:
            dot_col = Colors.WARNING
        self.lbl_dot.setStyleSheet(f"color: {dot_col}; font-size: 11px;")
        self.lbl_name.setStyleSheet(f"font-size: 13.5px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self._btn_exp.setIcon(svg_icon("maximize", Colors.CYAN, 13))
        self._btn_unpin.setIcon(svg_icon("close", Colors.TEXT_MUTED, 12))
        self.lbl_meta.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_MUTED};")
        self.clock_badge.setStyleSheet(
            f"QFrame {{ background-color: {Colors.BG_ELEVATED}; "
            f"border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: 4px; }}"
        )
        self.lbl_clock_ico.setPixmap(svg_pixmap("clock", Colors.CYAN, 11))
        self.lbl_clock.setStyleSheet(
            f"font-size: 10.5px; font-weight: 600; color: {Colors.CYAN}; border: none; background: transparent;"
        )
        self.bar_cpu.refresh_theme(Colors.ACCENT)
        self.bar_ram.refresh_theme(Colors.CYAN)
        self.bar_disk.refresh_theme(Colors.SUCCESS)
        self.lbl_extra_hw.setStyleSheet(f"font-size: 10.5px; color: {Colors.TEXT_SECONDARY}; padding-top: 2px;")
        self.mini_rx.set_color(Colors.CYAN)
        self.mini_tx.set_color(Colors.TX_COLOR)
        self.lbl_foot.setStyleSheet(f"font-size: 10.5px; color: {Colors.TEXT_MUTED};")
        if self._btn_rdp is not None:
            self._btn_rdp.setIcon(svg_icon("monitor", Colors.TEXT_SECONDARY, 13))

    def apply_metrics(
        self,
        m: SystemMetrics,
        rx_hist: Optional[list[float]] = None,
        tx_hist: Optional[list[float]] = None,
    ) -> None:
        self._last_metrics = m
        if m.error:
            self.lbl_dot.setStyleSheet(f"color: {Colors.DANGER}; font-size: 11px;")
            self.lbl_meta.setText(f"{self.conn.display_address} · Sin métricas")
            self.clock_badge.setVisible(False)
            self.bar_cpu.setVisible(False)
            self.bar_ram.setVisible(False)
            self.bar_disk.setVisible(False)
            self.lbl_extra_hw.setVisible(False)
            self.net_row_widget.setVisible(False)
            short_err = m.error.splitlines()[0][:92]
            self.lbl_err.setText(short_err)
            self.lbl_err.setVisible(True)
            self.lbl_foot.setText("Tocá ⤢ para ver detalle / solución")
            return

        self.lbl_err.setVisible(False)
        self.bar_cpu.setVisible(True)
        self.bar_ram.setVisible(True)
        self.bar_disk.setVisible(True)
        self.net_row_widget.setVisible(True)

        self.lbl_dot.setStyleSheet(f"color: {Colors.SUCCESS}; font-size: 11px;")
        self.lbl_meta.setText(f"{m.hostname or self.conn.host} · Up {m.uptime_str}")
        srv_clock = m.server_time or m.timestamp
        self.lbl_clock.setText(srv_clock)
        self.clock_badge.setVisible(bool(srv_clock))

        cores_txt = f" ({m.cpu_cores}C)" if m.cpu_cores else ""
        self.bar_cpu.set_metric(m.cpu_percent, f"{m.cpu_percent:.0f}%{cores_txt}")
        self.bar_ram.set_metric(
            m.ram_percent, f"{m.ram_percent:.0f}% · {m.ram_used_gb:.1f}/{m.ram_total_gb:.0f}G"
        )

        tot_gb = sum(d.total_gb for d in m.disks)
        used_gb = sum(d.used_gb for d in m.disks)
        disk_pct = (used_gb / tot_gb) * 100.0 if tot_gb > 0 else 0.0
        self.bar_disk.set_metric(
            disk_pct, f"{disk_pct:.0f}% · {used_gb:.0f}/{tot_gb:.0f}G"
        )

        drives_summary = "  ·  ".join(
            f"{d.device} {d.percent:.0f}% ({d.free_gb:.0f}G lib)" for d in m.disks
        )
        hw_parts = [p for p in (m.cpu_name, drives_summary) if p]
        self.lbl_extra_hw.setText("  |  ".join(hw_parts))
        self._update_extra_detail_visibility()

        if rx_hist is not None:
            self.mini_rx.set_history(rx_hist, format_net_rate(m.net_rx_kbps))
        else:
            self.mini_rx.add_point(m.net_rx_kbps, format_net_rate(m.net_rx_kbps))

        if tx_hist is not None:
            self.mini_tx.set_history(tx_hist, format_net_rate(m.net_tx_kbps))
        else:
            self.mini_tx.add_point(m.net_tx_kbps, format_net_rate(m.net_tx_kbps))

        self.lbl_foot.setText(f"{m.source} · {m.timestamp}")


class _PinServersDialog(QDialog):
    """Quick checklist modal to choose which servers appear pinned on the Status Board."""

    def __init__(
        self,
        servers: list[ServerConnection],
        local_pinned: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Fijar servidores en Panel de Estado")
        self.setMinimumWidth(400)
        self.setModal(True)
        self._checks: dict[str, QCheckBox] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        t = QLabel("Elegí qué servidores monitorear")
        t.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        root.addWidget(t)

        sub = QLabel("Los servidores marcados aparecerán como recuadros en el Panel de Estado.")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY};")
        root.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(280)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(2, 4, 2, 4)
        hl.setSpacing(6)

        chk_local = QCheckBox("Equipo Local (esta PC · localhost)")
        chk_local.setChecked(local_pinned)
        hl.addWidget(chk_local)
        self._checks[_LOCAL_PIN_ID] = chk_local

        for srv in servers:
            cb = QCheckBox(f"{srv.name or srv.host}  ({srv.display_address})")
            cb.setChecked(srv.is_pinned_monitor)
            hl.addWidget(cb)
            self._checks[srv.id] = cb

        hl.addStretch(1)
        scroll.setWidget(holder)
        root.addWidget(scroll)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton("Cancelar")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton(" Aplicar")
        b_ok.setObjectName("PrimaryBtn")
        b_ok.setDefault(True)
        b_ok.clicked.connect(self.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        root.addLayout(btns)

    def selected_ids(self) -> tuple[set[str], bool]:
        local_on = self._checks[_LOCAL_PIN_ID].isChecked()
        ids = {sid for sid, cb in self._checks.items() if sid != _LOCAL_PIN_ID and cb.isChecked()}
        return ids, local_on


class _ExpandedServerDetail(QWidget):
    """Full-size enlarged view for inspecting a pinned server's CPU, RAM, Disks & trends."""

    back_requested = Signal()
    connect_requested = Signal(str)
    ping_requested = Signal(str)
    ports_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._conn: Optional[ServerConnection] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Compact header bar
        hdr = QHBoxLayout()
        hdr.setSpacing(8)

        btn_back = QPushButton(" Volver")
        btn_back.setIcon(svg_icon("chevron_left", Colors.TEXT_PRIMARY, 14))
        btn_back.setFixedHeight(28)
        btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_back.clicked.connect(self.back_requested.emit)
        hdr.addWidget(btn_back)

        self.lbl_title = QLabel("Servidor")
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        hdr.addWidget(self.lbl_title)

        self.lbl_meta = QLabel("")
        self.lbl_meta.setObjectName("Mono")
        self.lbl_meta.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        hdr.addWidget(self.lbl_meta, 1)

        self.btn_rdp = QPushButton(" Conectar")
        self.btn_rdp.setObjectName("PrimaryBtn")
        self.btn_rdp.setIcon(svg_icon("play", "#FFFFFF", 12))
        self.btn_rdp.setFixedHeight(28)
        self.btn_rdp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rdp.clicked.connect(lambda: self._emit_if_remote(self.connect_requested))
        hdr.addWidget(self.btn_rdp)

        self.btn_ping = QPushButton()
        self.btn_ping.setObjectName("IconBtn")
        self.btn_ping.setFixedSize(28, 28)
        self.btn_ping.setIcon(svg_icon("activity", Colors.CYAN, 15))
        self.btn_ping.setToolTip("Prueba de Ping")
        self.btn_ping.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ping.clicked.connect(lambda: self._emit_if_remote(self.ping_requested))
        hdr.addWidget(self.btn_ping)

        self.btn_ports = QPushButton()
        self.btn_ports.setObjectName("IconBtn")
        self.btn_ports.setFixedSize(28, 28)
        self.btn_ports.setIcon(svg_icon("shield", Colors.SUCCESS, 15))
        self.btn_ports.setToolTip("Escáner de Puertos")
        self.btn_ports.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ports.clicked.connect(lambda: self._emit_if_remote(self.ports_requested))
        hdr.addWidget(self.btn_ports)

        root.addLayout(hdr)

        # Error box
        self.err_box = QFrame()
        self.err_box.setVisible(False)
        self.err_box.setStyleSheet(
            "QFrame { background-color: rgba(239, 68, 68, 0.12); "
            "border: 1px solid rgba(239, 68, 68, 0.35); border-radius: 10px; }"
        )
        el = QVBoxLayout(self.err_box)
        el.setContentsMargins(12, 8, 12, 8)
        self.lbl_err = QLabel("")
        self.lbl_err.setWordWrap(True)
        self.lbl_err.setStyleSheet("color: #FCA5A5; font-size: 12px;")
        el.addWidget(self.lbl_err)
        root.addWidget(self.err_box)

        # Scrollable detailed content
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 4, 6)
        bl.setSpacing(12)

        # 3 Donut gauges
        gauges = QHBoxLayout()
        gauges.setSpacing(12)

        self.gauge_cpu = DonutGaugeWidget("CPU", Colors.ACCENT)
        self.lbl_cpu = QLabel("")
        self.lbl_cpu.setWordWrap(True)
        self.lbl_cpu.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_cpu.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY};")
        gauges.addWidget(self._wrap_card("PROCESADOR", self.gauge_cpu, self.lbl_cpu), 1)

        self.gauge_ram = DonutGaugeWidget("RAM", Colors.CYAN)
        self.lbl_ram = QLabel("")
        self.lbl_ram.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ram.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY};")
        gauges.addWidget(self._wrap_card("MEMORIA RAM", self.gauge_ram, self.lbl_ram), 1)

        self.gauge_disk = DonutGaugeWidget("DISCOS", Colors.SUCCESS)
        self.lbl_disk = QLabel("")
        self.lbl_disk.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_disk.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY};")
        gauges.addWidget(self._wrap_card("ALMACENAMIENTO", self.gauge_disk, self.lbl_disk), 1)
        bl.addLayout(gauges)

        # Sparklines (CPU & RAM)
        charts = QHBoxLayout()
        charts.setSpacing(12)
        self.spark_cpu = SparklineWidget(max_points=45, line_color=Colors.ACCENT, unit="%", fixed_max=100.0)
        self.spark_ram = SparklineWidget(max_points=45, line_color=Colors.CYAN, unit="%", fixed_max=100.0)
        charts.addWidget(self._wrap_card("HISTORIAL CPU (%)", self.spark_cpu), 1)
        charts.addWidget(self._wrap_card("HISTORIAL RAM (%)", self.spark_ram), 1)
        bl.addLayout(charts)

        # Network RX / TX sparklines
        net_charts = QHBoxLayout()
        net_charts.setSpacing(12)
        self.spark_rx = SparklineWidget(max_points=45, line_color=Colors.CYAN, unit="KB/s", fixed_max=None)
        self.lbl_rx_rate = QLabel("↓ 0.0 KB/s")
        self.lbl_rx_rate.setObjectName("Mono")
        self.lbl_rx_rate.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")

        self.spark_tx = SparklineWidget(max_points=45, line_color=Colors.TX_COLOR, unit="KB/s", fixed_max=None)
        self.lbl_tx_rate = QLabel("↑ 0.0 KB/s")
        self.lbl_tx_rate.setObjectName("Mono")
        self.lbl_tx_rate.setStyleSheet(f"font-size: 11.5px; color: {Colors.TX_COLOR};")

        net_charts.addWidget(self._wrap_card("RED ENTRANTE (↓ RX)", self.spark_rx, self.lbl_rx_rate), 1)
        net_charts.addWidget(self._wrap_card("RED SALIENTE (↑ TX)", self.spark_tx, self.lbl_tx_rate), 1)
        bl.addLayout(net_charts)

        # Disks list
        disks_card = QFrame()
        disks_card.setObjectName("MetricCard")
        dl = QVBoxLayout(disks_card)
        dl.setContentsMargins(14, 12, 14, 12)
        dl.setSpacing(8)
        d_hdr = QLabel("UNIDADES DE DISCO")
        d_hdr.setObjectName("SectionLabel")
        dl.addWidget(d_hdr)
        self.disks_layout = QVBoxLayout()
        self.disks_layout.setSpacing(8)
        dl.addLayout(self.disks_layout)
        bl.addWidget(disks_card)

        bl.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

    @staticmethod
    def _wrap_card(title: str, main_w: QWidget, footer_w: Optional[QWidget] = None) -> QFrame:
        f = QFrame()
        f.setObjectName("MetricCard")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)
        lbl = QLabel(title)
        lbl.setObjectName("SectionLabel")
        lay.addWidget(lbl)
        lay.addWidget(main_w)
        if footer_w is not None:
            lay.addWidget(footer_w)
        return f

    def _emit_if_remote(self, sig) -> None:
        if self._conn and self._conn.id != _LOCAL_PIN_ID:
            sig.emit(self._conn.id)

    def bind(
        self,
        conn: ServerConnection,
        latest: Optional[SystemMetrics],
        cpu_hist: list[float],
        ram_hist: list[float],
        rx_hist: list[float],
        tx_hist: list[float],
    ) -> None:
        self._conn = conn
        is_remote = conn.id != _LOCAL_PIN_ID
        self.btn_rdp.setVisible(is_remote)
        self.btn_ping.setVisible(is_remote)
        self.btn_ports.setVisible(is_remote)

        self.lbl_title.setText(conn.name or conn.host)
        self.lbl_meta.setText(conn.display_address)
        self.spark_cpu.clear()
        self.spark_ram.clear()
        self.spark_rx.clear()
        self.spark_tx.clear()
        for v in cpu_hist:
            self.spark_cpu.add_point(v)
        for v in ram_hist:
            self.spark_ram.add_point(v)
        for v in rx_hist:
            self.spark_rx.add_point(v)
        for v in tx_hist:
            self.spark_tx.add_point(v)
        if latest:
            self.update_metrics(latest, push_history=False)
        else:
            self.err_box.setVisible(False)

    def update_metrics(self, m: SystemMetrics, push_history: bool = True) -> None:
        if m.error:
            self.err_box.setVisible(True)
            self.lbl_err.setText(m.error)
            return

        self.err_box.setVisible(False)
        srv_clock = f" · Hora srv: {m.server_time}" if m.server_time else ""
        self.lbl_meta.setText(f"{m.hostname} · {m.os_name}{srv_clock} · Up {m.uptime_str} · {m.source}")

        cores = f"{m.cpu_cores}C / {m.cpu_logical}T" if m.cpu_logical else ""
        self.gauge_cpu.set_value(m.cpu_percent, cores)
        self.lbl_cpu.setText(m.cpu_name)

        self.gauge_ram.set_value(m.ram_percent, f"{m.ram_used_gb:.1f} / {m.ram_total_gb:.1f} GB")
        self.lbl_ram.setText(f"Libre: {m.ram_free_gb:.2f} GB")

        tot_gb = sum(d.total_gb for d in m.disks)
        used_gb = sum(d.used_gb for d in m.disks)
        free_gb = sum(d.free_gb for d in m.disks)
        agg_pct = (used_gb / tot_gb) * 100.0 if tot_gb > 0 else 0.0
        self.gauge_disk.set_value(agg_pct, f"{used_gb:.0f} / {tot_gb:.0f} GB")
        self.lbl_disk.setText(f"{len(m.disks)} unidad(es) · {free_gb:.1f} GB libres")

        self.lbl_rx_rate.setText(f"↓ Entrante actual: {format_net_rate(m.net_rx_kbps)}")
        self.lbl_tx_rate.setText(f"↑ Saliente actual: {format_net_rate(m.net_tx_kbps)}")

        if push_history:
            self.spark_cpu.add_point(m.cpu_percent)
            self.spark_ram.add_point(m.ram_percent)
            self.spark_rx.add_point(m.net_rx_kbps)
            self.spark_tx.add_point(m.net_tx_kbps)

        self._render_disks(m.disks)

    def _render_disks(self, disks: list[DiskMetric]) -> None:
        while self.disks_layout.count() > 0:
            item = self.disks_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for d in disks:
            row = QFrame()
            row.setStyleSheet(
                f"QFrame {{ background-color: {Colors.BG_ELEVATED}; border: 1px solid {Colors.BORDER}; "
                f"border-radius: 8px; }}"
            )
            rl = QVBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.setSpacing(5)

            top = QHBoxLayout()
            n_lbl = QLabel(f"Disco {d.device} ({d.label})")
            n_lbl.setStyleSheet("font-weight: 600; font-size: 12.5px; border: none;")
            s_lbl = QLabel(
                f"{d.used_gb:.1f} / {d.total_gb:.1f} GB · Libre: {d.free_gb:.1f} GB ({d.percent:.1f}%)"
            )
            s_lbl.setObjectName("Mono")
            s_lbl.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY}; border: none;")
            top.addWidget(n_lbl)
            top.addStretch(1)
            top.addWidget(s_lbl)
            rl.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(round(d.percent)))
            bar.setTextVisible(False)
            col = _bar_color(d.percent, Colors.SUCCESS)
            bar.setStyleSheet(
                f"QProgressBar {{ background-color: {Colors.BG_PLOT}; border-radius: 4px; min-height: 7px; max-height: 7px; }}"
                f"QProgressBar::chunk {{ background-color: {col}; border-radius: 4px; }}"
            )
            rl.addWidget(bar)
            self.disks_layout.addWidget(row)


class StatusBoardView(QWidget):
    """Main-menu Status Wallboard with user-pinned compact tiles + click-to-enlarge view."""

    connect_requested = Signal(str)
    ping_requested = Signal(str)
    ports_requested = Signal(str)
    pins_changed = Signal()
    refresh_interval_changed = Signal(int)

    def __init__(
        self,
        store: ConnectionStore,
        initial_refresh_sec: int = 2,
        settings: Optional[AppSettings] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.settings = settings
        self._local_pinned = bool(settings.local_pinned) if settings else False
        self._tiles: dict[str, _CompactStatusTile] = {}
        self._latest_metrics: dict[str, SystemMetrics] = {}
        self._cpu_history: dict[str, deque[float]] = {}
        self._ram_history: dict[str, deque[float]] = {}
        self._rx_history: dict[str, deque[float]] = {}
        self._tx_history: dict[str, deque[float]] = {}
        self._expanded_id: Optional[str] = None
        self._worker: Optional[BatchMonitorWorker] = None
        self._last_swap_ts: float = 0.0
        self._reflowing: bool = False
        self._rendered_signature: tuple = ()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 10)
        root.setSpacing(10)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # --- Page 0: Compact Tiles Grid ---
        grid_page = QWidget()
        gpl = QVBoxLayout(grid_page)
        gpl.setContentsMargins(0, 0, 0, 0)
        gpl.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)

        from app.core.i18n import tr

        self.lbl_title = QLabel(tr("Panel de Estado", "Status Board"))
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        hdr.addWidget(self.lbl_title)

        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED};")
        hdr.addWidget(self.lbl_count)

        hdr.addStretch(1)

        self.timer_ctrl = RefreshTimerControl(initial_sec=initial_refresh_sec, checked=True)
        self.timer_ctrl.auto_toggled.connect(self._sync_timer)
        self.timer_ctrl.interval_changed.connect(self._on_interval_changed)
        hdr.addWidget(self.timer_ctrl)

        self.btn_rearrange = QPushButton(tr(" Reacomodar", " Rearrange"))
        self.btn_rearrange.setIcon(svg_icon("grid", Colors.TEXT_PRIMARY, 13))
        self.btn_rearrange.setFixedHeight(28)
        self.btn_rearrange.setToolTip(
            tr(
                "Restaurar tamaños y reacomodar todos los servidores automáticamente de forma responsiva",
                "Restore sizes and automatically rearrange all server tiles responsively",
            )
        )
        self.btn_rearrange.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rearrange.clicked.connect(self.rearrange_responsive)
        hdr.addWidget(self.btn_rearrange)

        self.btn_pin = QPushButton(tr(" Fijar servidores", " Pin servers"))
        self.btn_pin.setObjectName("PrimaryBtn")
        self.btn_pin.setIcon(svg_icon("pin", Colors.ON_ACCENT, 13))
        self.btn_pin.setFixedHeight(28)
        self.btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pin.clicked.connect(self.open_pin_picker)
        hdr.addWidget(self.btn_pin)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("IconBtn")
        self.btn_refresh.setFixedSize(28, 28)
        self.btn_refresh.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 15))
        self.btn_refresh.setToolTip("Actualizar ahora")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.poll_now)
        hdr.addWidget(self.btn_refresh)

        gpl.addLayout(hdr)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid_host = QWidget()
        self.grid_host.setStyleSheet("background: transparent;")
        self.grid_layout = ResponsiveFlowLayout(self.grid_host, spacing=12)
        self.scroll.setWidget(self.grid_host)
        gpl.addWidget(self.scroll, 1)

        self.stack.addWidget(grid_page)  # 0

        # --- Page 1: Enlarged Server Inspector ---
        self.detail_view = _ExpandedServerDetail(self)
        self.detail_view.back_requested.connect(self.collapse_detail)
        self.detail_view.connect_requested.connect(self.connect_requested.emit)
        self.detail_view.ping_requested.connect(self.ping_requested.emit)
        self.detail_view.ports_requested.connect(self.ports_requested.emit)
        self.stack.addWidget(self.detail_view)  # 1

        QShortcut(QKeySequence("Escape"), self, activated=self.collapse_detail)

        # Auto-refresh timer (default 2s, dynamically configurable 1s / 2s / 5s)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self.timer_ctrl.interval_ms)
        self._poll_timer.timeout.connect(self.poll_now)

    def set_refresh_seconds(self, sec: int) -> None:
        self.timer_ctrl.set_seconds(sec, emit=False)
        self._poll_timer.setInterval(self.timer_ctrl.interval_ms)

    def _on_interval_changed(self, sec: int) -> None:
        self._poll_timer.setInterval(sec * 1000)
        self.refresh_interval_changed.emit(sec)

    def refresh_language(self) -> None:
        from app.core.i18n import tr

        self.lbl_title.setText(tr("Panel de Estado", "Status Board"))
        self.btn_rearrange.setText(tr(" Reacomodar", " Rearrange"))
        self.btn_rearrange.setToolTip(
            tr(
                "Restaurar tamaños y reacomodar todos los servidores automáticamente de forma responsiva",
                "Restore sizes and automatically rearrange all server tiles responsively",
            )
        )
        self.btn_pin.setText(tr(" Fijar servidores", " Pin servers"))

    def refresh_theme(self) -> None:
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self.lbl_count.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED};")
        self.btn_rearrange.setIcon(svg_icon("grid", Colors.TEXT_PRIMARY, 13))
        self.btn_pin.setIcon(svg_icon("pin", Colors.ON_ACCENT, 13))
        self.btn_refresh.setIcon(svg_icon("refresh", Colors.TEXT_SECONDARY, 15))
        self.timer_ctrl.refresh_theme()
        self.detail_view.gauge_cpu.set_accent_color(Colors.ACCENT)
        self.detail_view.gauge_ram.set_accent_color(Colors.CYAN)
        self.detail_view.gauge_disk.set_accent_color(Colors.SUCCESS)
        self.detail_view.spark_cpu.set_color(Colors.ACCENT)
        self.detail_view.spark_ram.set_color(Colors.CYAN)
        self.detail_view.spark_rx.set_color(Colors.CYAN)
        self.detail_view.spark_tx.set_color(Colors.TX_COLOR)
        self.detail_view.lbl_rx_rate.setStyleSheet(f"font-size: 11.5px; color: {Colors.CYAN};")
        self.detail_view.lbl_tx_rate.setStyleSheet(f"font-size: 11.5px; color: {Colors.TX_COLOR};")
        if self._tiles:
            for tile in self._tiles.values():
                tile.refresh_theme()
        else:
            self.refresh()

    def _pinned_servers(self) -> list[ServerConnection]:
        items: list[ServerConnection] = []
        if self._local_pinned:
            items.append(ServerConnection(id=_LOCAL_PIN_ID, name="Equipo Local", host="localhost"))
        for c in self.store.all():
            if c.is_pinned_monitor:
                items.append(c)

        if self.settings and self.settings.tile_order:
            rank = {sid: idx for idx, sid in enumerate(self.settings.tile_order)}
            items.sort(key=lambda c: rank.get(c.id, 10_000))
        return items

    def _current_signature(self, pinned: list[ServerConnection]) -> tuple:
        return tuple(
            (c.id, c.name, c.host, c.port, self.settings.get_tile_size(c.id) if self.settings else None)
            for c in pinned
        )

    def ensure_synced(self) -> None:
        """Refreshes tiles ONLY when pinned servers/order/sizes actually changed; otherwise just reflows."""
        pinned = self._pinned_servers()
        sig = self._current_signature(pinned)
        if sig != self._rendered_signature or (bool(pinned) and not self._tiles):
            self.refresh()
        elif self._tiles:
            self._reflow_tiles()

    def refresh(self) -> None:
        pinned = self._pinned_servers()
        self._rendered_signature = self._current_signature(pinned)
        self.lbl_count.setText(f"{len(pinned)} fijado(s)" if pinned else "")
        self.btn_rearrange.setEnabled(bool(pinned))

        while self.grid_layout.count() > 0:
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._tiles.clear()

        if not pinned:
            self._render_empty_state()
            if self._expanded_id:
                self.collapse_detail()
            return

        for conn in pinned:
            saved_sz = self.settings.get_tile_size(conn.id) if self.settings else None
            tile = _CompactStatusTile(
                conn,
                custom_size=saved_sz,
                max_width_provider=self._max_tile_width,
            )
            tile.expand_requested.connect(self.expand_server)
            tile.unpin_requested.connect(self._unpin_server)
            tile.connect_requested.connect(self.connect_requested.emit)
            tile.size_changing.connect(self._on_tile_size_changing)
            tile.size_committed.connect(self._on_tile_size_committed)
            tile.size_reset.connect(self._on_tile_size_reset)
            tile.move_dragged.connect(self._on_tile_move_dragged)
            tile.move_finished.connect(self._on_tile_move_finished)
            if conn.id in self._latest_metrics:
                tile.apply_metrics(
                    self._latest_metrics[conn.id],
                    list(self._rx_history.get(conn.id, ())),
                    list(self._tx_history.get(conn.id, ())),
                )
            self.grid_layout.addWidget(tile)
            self._tiles[conn.id] = tile

        self._reflow_tiles()

        if self._expanded_id and self._expanded_id not in {c.id for c in pinned}:
            self.collapse_detail()

    def _max_tile_width(self) -> int:
        return max(340, self.scroll.viewport().width() - 12)

    def _reflow_tiles(self) -> None:
        if self._reflowing:
            return
        self._reflowing = True
        try:
            vp_w = max(260, self.scroll.viewport().width())
            self.grid_layout.invalidate()
            needed_h = self.grid_layout.heightForWidth(vp_w)
            if self.grid_host.minimumHeight() != needed_h:
                self.grid_host.setMinimumHeight(needed_h)
            self.grid_layout.activate()
            self.grid_host.updateGeometry()
        finally:
            self._reflowing = False

    def _on_tile_size_changing(self, _server_id: str, _w: int, _h: int) -> None:
        self._reflow_tiles()

    def _on_tile_size_committed(self, server_id: str, w: int, h: int) -> None:
        if self.settings:
            self.settings.set_tile_size(server_id, w, h)
            self.save_current_layout()
        self._rendered_signature = self._current_signature(self._pinned_servers())
        self._reflow_tiles()

    def _on_tile_size_reset(self, server_id: str) -> None:
        if self.settings:
            self.settings.clear_tile_size(server_id)
        self._rendered_signature = self._current_signature(self._pinned_servers())
        self._reflow_tiles()

    def save_current_layout(self, include_order: Optional[bool] = None) -> None:
        """Persists custom tile sizes (and custom drag order when active) atomically."""
        if not self.settings or not self._tiles:
            return
        should_save_order = bool(self.settings.tile_order) if include_order is None else bool(include_order)
        ordered_ids = (
            [
                w.conn.id
                for w in self.grid_layout.widget_order()
                if isinstance(w, _CompactStatusTile)
            ]
            if should_save_order
            else []
        )
        sizes = {
            w.conn.id: (w.custom_width, w.custom_height)
            for w in self._tiles.values()
            if w.has_custom_size
        }
        self.settings.set_tile_layout(ordered_ids, sizes)

    def rearrange_responsive(self) -> None:
        """Resets all custom tile dimensions and custom drag order, snapping tiles responsively."""
        if self.settings:
            self.settings.reset_tile_layout()
        for tile in self._tiles.values():
            tile._has_custom_size = False
            tile._custom_w = tile.DEFAULT_W
            tile._custom_h = tile.DEFAULT_H
            tile._update_extra_detail_visibility()
        self.refresh()

    def _on_tile_move_dragged(self, server_id: str, global_pos: QPoint) -> None:
        import time

        dragged = self._tiles.get(server_id)
        if dragged is None:
            return
        local_pos = self.grid_host.mapFromGlobal(global_pos)

        # Auto-scroll smoothly if user drags near top or bottom edge of the scroll viewport
        vp_pos = self.scroll.viewport().mapFromGlobal(global_pos)
        vbar = self.scroll.verticalScrollBar()
        if vp_pos.y() < 36:
            vbar.setValue(vbar.value() - 18)
        elif vp_pos.y() > self.scroll.viewport().height() - 36:
            vbar.setValue(vbar.value() + 18)

        # Prevent oscillation: if cursor is already inside the dragged tile or within swap cooldown, do nothing
        if dragged.geometry().contains(local_pos):
            return
        now = time.monotonic()
        if (now - self._last_swap_ts) < 0.20:
            return

        from_idx = self.grid_layout.index_of_widget(dragged)
        if from_idx < 0:
            return

        widgets = [w for w in self.grid_layout.widget_order() if isinstance(w, _CompactStatusTile)]
        if len(widgets) < 2:
            return

        # Find target slot: direct hit first, otherwise closest tile by center distance
        target_idx = -1
        for idx, w in enumerate(widgets):
            if w is dragged:
                continue
            if w.geometry().contains(local_pos):
                target_idx = idx
                break

        if target_idx == -1:
            first_rect = widgets[0].geometry()
            last_rect = widgets[-1].geometry()
            if local_pos.y() < first_rect.top() or (
                local_pos.y() <= first_rect.bottom() and local_pos.x() < first_rect.left()
            ):
                target_idx = 0
            elif local_pos.y() > last_rect.bottom() or (
                local_pos.y() >= last_rect.top() and local_pos.x() > last_rect.right()
            ):
                target_idx = len(widgets) - 1
            else:
                best_dist = float("inf")
                for idx, w in enumerate(widgets):
                    if w is dragged:
                        continue
                    c = w.geometry().center()
                    dist = (c.x() - local_pos.x()) ** 2 + (c.y() - local_pos.y()) ** 2
                    if dist < best_dist:
                        best_dist = dist
                        target_idx = idx

        if target_idx >= 0 and target_idx != from_idx:
            if self.grid_layout.move_widget(from_idx, target_idx):
                self._last_swap_ts = now
                self._reflow_tiles()
                dragged.raise_()

    def _on_tile_move_finished(self, _server_id: str) -> None:
        self.save_current_layout(include_order=True)
        self._rendered_signature = self._current_signature(self._pinned_servers())

    def _render_empty_state(self) -> None:
        box = QFrame()
        box.setObjectName("MetricCard")
        box.setFixedSize(420, 190)
        lay = QVBoxLayout(box)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(8)

        ico = QLabel()
        ico.setPixmap(svg_icon("layout", Colors.ACCENT, 34).pixmap(34, 34))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ico)

        t = QLabel("Sin servidores fijados")
        t.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)

        s = QLabel("Fijá tus servidores para ver CPU, RAM y discos en recuadros compactos y agrandarlos cuando quieras.")
        s.setWordWrap(True)
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s.setStyleSheet(f"font-size: 12px; color: {Colors.TEXT_SECONDARY}; padding: 0 16px;")
        lay.addWidget(s)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        b_pick = QPushButton(" Fijar servidores")
        b_pick.setObjectName("PrimaryBtn")
        b_pick.setIcon(svg_icon("pin", "#FFFFFF", 13))
        b_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        b_pick.clicked.connect(self.open_pin_picker)

        b_local = QPushButton("Fijar esta PC")
        b_local.setCursor(Qt.CursorShape.PointingHandCursor)
        b_local.clicked.connect(self._pin_local_quick)

        btn_row.addStretch(1)
        btn_row.addWidget(b_pick)
        btn_row.addWidget(b_local)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)

        self.grid_layout.addWidget(box)

    def _pin_local_quick(self) -> None:
        self._local_pinned = True
        if self.settings:
            self.settings.set_local_pinned(True)
        self.refresh()
        self.poll_now()

    def open_pin_picker(self) -> None:
        self.save_current_layout()
        dlg = _PinServersDialog(self.store.all(), self._local_pinned, parent=self)
        if dlg.exec():
            ids, local_on = dlg.selected_ids()
            self._local_pinned = local_on
            if self.settings:
                self.settings.set_local_pinned(local_on)
            self.store.set_pinned_monitors(ids)
            self.pins_changed.emit()
            self.refresh()
            self.poll_now()

    def _unpin_server(self, server_id: str) -> None:
        self.save_current_layout()
        if server_id == _LOCAL_PIN_ID:
            self._local_pinned = False
            if self.settings:
                self.settings.set_local_pinned(False)
        else:
            self.store.toggle_pinned_monitor(server_id)
            self.pins_changed.emit()
        self.refresh()

    def expand_server(self, server_id: str) -> None:
        conn = next((c for c in self._pinned_servers() if c.id == server_id), None)
        if not conn:
            return
        self._expanded_id = server_id
        self.detail_view.bind(
            conn,
            self._latest_metrics.get(server_id),
            list(self._cpu_history.get(server_id, ())),
            list(self._ram_history.get(server_id, ())),
            list(self._rx_history.get(server_id, ())),
            list(self._tx_history.get(server_id, ())),
        )
        self.stack.setCurrentWidget(self.detail_view)

    def collapse_detail(self) -> None:
        self._expanded_id = None
        self.stack.setCurrentIndex(0)

    def poll_now(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        targets = self._pinned_servers()
        if not targets:
            return
        self.btn_refresh.setEnabled(False)
        self._worker = BatchMonitorWorker(targets, parent=self)
        self._worker.server_metrics_ready.connect(self._on_metrics)
        self._worker.finished.connect(lambda: self.btn_refresh.setEnabled(True))
        self._worker.start()

    def _on_metrics(self, server_id: str, m: SystemMetrics) -> None:
        self._latest_metrics[server_id] = m
        if not m.error:
            self._cpu_history.setdefault(server_id, deque(maxlen=45)).append(m.cpu_percent)
            self._ram_history.setdefault(server_id, deque(maxlen=45)).append(m.ram_percent)
            self._rx_history.setdefault(server_id, deque(maxlen=45)).append(m.net_rx_kbps)
            self._tx_history.setdefault(server_id, deque(maxlen=45)).append(m.net_tx_kbps)

        tile = self._tiles.get(server_id)
        if tile:
            tile.apply_metrics(
                m,
                list(self._rx_history.get(server_id, ())),
                list(self._tx_history.get(server_id, ())),
            )
        if self._expanded_id == server_id:
            self.detail_view.update_metrics(m, push_history=not m.error)

    def _sync_timer(self) -> None:
        if self.isVisible() and self.timer_ctrl.is_auto_enabled() and self._pinned_servers():
            self._poll_timer.setInterval(self.timer_ctrl.interval_ms)
            if not self._poll_timer.isActive():
                self._poll_timer.start()
        else:
            self._poll_timer.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.ensure_synced()
        QTimer.singleShot(0, self._reflow_tiles)
        self.poll_now()
        self._sync_timer()

    def hideEvent(self, event) -> None:
        self.stop_polling()
        super().hideEvent(event)

    def stop_polling(self) -> None:
        self._poll_timer.stop()
        if self._worker is not None:
            retire_worker(self._worker, self._worker.server_metrics_ready)
            self._worker = None
        self.btn_refresh.setEnabled(True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._tiles:
            self._reflow_tiles()

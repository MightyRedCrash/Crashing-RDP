"""Custom QPainter visualizations: Sparkline chart and Radial Donut Gauge."""

from __future__ import annotations

from collections import deque
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.ui.theme import Colors


class SparklineWidget(QWidget):
    """Smooth dark-mode sparkline area chart for latency, CPU, or RAM trends."""

    def __init__(
        self,
        max_points: int = 60,
        line_color: str = Colors.CYAN,
        unit: str = "%",
        fixed_max: Optional[float] = 100.0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._values: deque[Optional[float]] = deque(maxlen=max_points)
        self._line_color = QColor(line_color)
        self._unit = unit
        self._fixed_max = fixed_max
        self.setMinimumHeight(110)

    def set_color(self, hex_color: str) -> None:
        self._line_color = QColor(hex_color)
        self.update()

    def add_point(self, value: Optional[float]) -> None:
        self._values.append(value)
        self.update()

    def clear(self) -> None:
        self._values.clear()
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(6, 10, -6, -10)
        w = rect.width()
        h = rect.height()
        if w <= 10 or h <= 10:
            p.end()
            return

        # Subtle background gridlines
        grid_pen = QPen(QColor(Colors.GRID_LINE), 1, Qt.PenStyle.DashLine)
        p.setPen(grid_pen)
        for frac in (0.0, 0.33, 0.66, 1.0):
            y = rect.top() + frac * h
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

        valid = [v for v in self._values if v is not None]
        if not valid:
            p.setPen(QColor(Colors.TEXT_MUTED))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Esperando datos...")
            p.end()
            return

        if self._fixed_max is not None:
            y_max = self._fixed_max
        else:
            peak = max(valid)
            y_max = max(10.0, peak * 1.25)

        n = max(2, len(self._values))
        step_x = w / (n - 1) if n > 1 else w

        points: list[Optional[QPointF]] = []
        for idx, val in enumerate(self._values):
            if val is None:
                points.append(None)
                continue
            clamped = max(0.0, min(y_max, val))
            x = rect.left() + idx * step_x
            y = rect.bottom() - (clamped / y_max) * h
            points.append(QPointF(x, y))

        # Draw continuous segments with area gradient
        segments: list[list[QPointF]] = []
        current: list[QPointF] = []
        for pt in points:
            if pt is None:
                if current:
                    segments.append(current)
                    current = []
            else:
                current.append(pt)
        if current:
            segments.append(current)

        for seg in segments:
            if len(seg) == 1:
                p.setBrush(self._line_color)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(seg[0], 3.5, 3.5)
                continue

            line_path = QPainterPath()
            line_path.moveTo(seg[0])
            for i in range(1, len(seg)):
                prev = seg[i - 1]
                curr = seg[i]
                mid_x = (prev.x() + curr.x()) / 2.0
                line_path.cubicTo(QPointF(mid_x, prev.y()), QPointF(mid_x, curr.y()), curr)

            area_path = QPainterPath(line_path)
            area_path.lineTo(QPointF(seg[-1].x(), rect.bottom()))
            area_path.lineTo(QPointF(seg[0].x(), rect.bottom()))
            area_path.closeSubpath()

            grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            c_top = QColor(self._line_color)
            c_top.setAlpha(78)
            c_bot = QColor(self._line_color)
            c_bot.setAlpha(4)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            p.fillPath(area_path, grad)

            pen = QPen(self._line_color, 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPath(line_path)

            # Glow dot on the latest point
            last_pt = seg[-1]
            glow = QColor(self._line_color)
            glow.setAlpha(90)
            p.setBrush(glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(last_pt, 6.0, 6.0)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(last_pt, 2.8, 2.8)

        # Top-right scale label
        p.setPen(QColor(Colors.TEXT_MUTED))
        p.setFont(QFont("Cascadia Mono", 8))
        if self._unit == "KB/s" and y_max >= 1024.0:
            scale_txt = f"max {y_max / 1024.0:.1f} MB/s"
        else:
            scale_txt = f"max {y_max:.0f} {self._unit}"
        p.drawText(
            rect.adjusted(0, -8, 0, 0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            scale_txt,
        )
        p.end()


class MiniSparklineWidget(QWidget):
    """Compact mini area sparkline designed for multi-server status tiles (RX / TX network)."""

    def __init__(
        self,
        title: str,
        line_color: str = Colors.CYAN,
        max_points: int = 24,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._value_text = "0 KB/s"
        self._values: deque[float] = deque(maxlen=max_points)
        self._color = QColor(line_color)
        self.setMinimumHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_color(self, hex_color: str) -> None:
        self._color = QColor(hex_color)
        self.update()

    def add_point(self, value: float, formatted_text: str) -> None:
        self._values.append(max(0.0, float(value)))
        self._value_text = formatted_text
        self.update()

    def set_history(self, values: list[float], formatted_text: str) -> None:
        self._values.clear()
        for v in values:
            self._values.append(max(0.0, float(v)))
        self._value_text = formatted_text
        self.update()

    def clear(self) -> None:
        self._values.clear()
        self._value_text = "--"
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        b_col = QColor(Colors.BORDER_SUBTLE)
        if not b_col.isValid():
            b_col = QColor(Colors.GRID_LINE)
        p.setPen(QPen(b_col, 1))
        p.setBrush(QColor(Colors.BG_PLOT))
        p.drawRoundedRect(outer, 6, 6)

        # Top header: title left, current rate right
        p.setFont(QFont("Segoe UI Variable", 7.8, QFont.Weight.Medium))
        p.setPen(self._color)
        p.drawText(QRectF(6, 2, self.width() - 12, 15), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._title)

        p.setFont(QFont("Cascadia Mono", 7.8))
        p.setPen(QColor(Colors.TEXT_PRIMARY))
        p.drawText(QRectF(6, 2, self.width() - 12, 15), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._value_text)

        plot = QRectF(5, 19, self.width() - 10, self.height() - 23)
        if plot.width() <= 6 or plot.height() <= 6 or not self._values:
            p.end()
            return

        y_max = max(10.0, max(self._values) * 1.25)
        vals = list(self._values)
        n = len(vals)
        if n == 1:
            vals = [vals[0], vals[0]]
            n = 2

        step_x = plot.width() / (n - 1)
        pts = [
            QPointF(plot.left() + i * step_x, plot.bottom() - (min(v, y_max) / y_max) * plot.height())
            for i, v in enumerate(vals)
        ]

        line_path = QPainterPath()
        line_path.moveTo(pts[0])
        for i in range(1, len(pts)):
            mid_x = (pts[i - 1].x() + pts[i].x()) / 2.0
            line_path.cubicTo(QPointF(mid_x, pts[i - 1].y()), QPointF(mid_x, pts[i].y()), pts[i])

        area_path = QPainterPath(line_path)
        area_path.lineTo(QPointF(pts[-1].x(), plot.bottom()))
        area_path.lineTo(QPointF(pts[0].x(), plot.bottom()))
        area_path.closeSubpath()

        grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
        c_top = QColor(self._color)
        c_top.setAlpha(72)
        c_bot = QColor(self._color)
        c_bot.setAlpha(6)
        grad.setColorAt(0.0, c_top)
        grad.setColorAt(1.0, c_bot)
        p.fillPath(area_path, grad)

        pen = QPen(self._color, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPath(line_path)
        p.end()


class DonutGaugeWidget(QWidget):
    """Minimalist Antigravity-style circular ring gauge for CPU / RAM / Disk."""

    def __init__(
        self,
        title: str,
        accent_color: str = Colors.ACCENT,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._subtitle = "--"
        self._value = 0.0
        self._accent = QColor(accent_color)
        self.setMinimumSize(148, 152)

    def set_accent_color(self, hex_color: str) -> None:
        self._accent = QColor(hex_color)
        self.update()

    def set_value(self, percent: float, subtitle: str = "") -> None:
        self._value = max(0.0, min(100.0, float(percent)))
        if subtitle:
            self._subtitle = subtitle
        self.update()

    def _dynamic_color(self) -> QColor:
        if self._value >= 90.0:
            return QColor(Colors.DANGER)
        if self._value >= 75.0:
            return QColor(Colors.WARNING)
        return self._accent

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height() - 24) - 16
        side = max(72, side)
        cx = self.width() / 2.0
        cy = (self.height() - 18) / 2.0
        arc_rect = QRectF(cx - side / 2.0, cy - side / 2.0, side, side)

        # Background track
        track_pen = QPen(QColor(Colors.TRACK_BG), 9.5)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track_pen)
        p.drawArc(arc_rect, 0, 360 * 16)

        # Active arc
        active_color = self._dynamic_color()
        val_pen = QPen(active_color, 9.5)
        val_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(val_pen)
        span = int(-self._value / 100.0 * 360.0 * 16)
        p.drawArc(arc_rect, 90 * 16, span)

        # Center percentage text
        p.setPen(QColor(Colors.TEXT_PRIMARY))
        p.setFont(QFont("Segoe UI Variable", 17, QFont.Weight.DemiBold))
        p.drawText(
            arc_rect.adjusted(0, -8, 0, 0),
            Qt.AlignmentFlag.AlignCenter,
            f"{self._value:.0f}%",
        )

        # Title inside ring bottom
        p.setPen(QColor(Colors.TEXT_SECONDARY))
        p.setFont(QFont("Segoe UI Variable", 9, QFont.Weight.Medium))
        p.drawText(
            arc_rect.adjusted(0, 26, 0, 0),
            Qt.AlignmentFlag.AlignCenter,
            self._title,
        )

        # Subtitle below ring
        p.setPen(QColor(Colors.TEXT_MUTED))
        p.setFont(QFont("Cascadia Mono", 8))
        p.drawText(
            QRectF(4, self.height() - 22, self.width() - 8, 20),
            Qt.AlignmentFlag.AlignCenter,
            self._subtitle,
        )
        p.end()

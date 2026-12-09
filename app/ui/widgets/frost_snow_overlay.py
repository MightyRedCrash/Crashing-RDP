"""Lightweight bottom-band snowfall & icy mist overlay for the Frost Throne theme (HUD only)."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget


class FrostSnowOverlay(QWidget):
    """Non-interactive glacial mist + gentle snowfall rendered along the bottom of the HUD."""

    BAND_HEIGHT = 128
    FLAKE_COUNT = 44

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._active = False
        self._phase = 0.0
        self._rng = random.Random(20030701)  # Warcraft III: The Frozen Throne release date seed
        # Each flake: [nx (0..1), ny (0..1), radius, speed_y, sway_amp, sway_freq, phase_off, alpha]
        self._flakes: list[list[float]] = []
        for _ in range(self.FLAKE_COUNT):
            self._flakes.append(self._make_flake(random_y=True))

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 FPS, negligible CPU usage
        self._timer.timeout.connect(self._step)
        self.hide()

    def _make_flake(self, random_y: bool = False) -> list[float]:
        r = self._rng.uniform(1.1, 3.1)
        return [
            self._rng.random(),
            self._rng.random() if random_y else -0.05,
            r,
            self._rng.uniform(0.0045, 0.0125) * (0.7 + r * 0.25),
            self._rng.uniform(4.0, 14.0),
            self._rng.uniform(0.7, 1.8),
            self._rng.uniform(0.0, math.tau),
            self._rng.uniform(95.0, 215.0),
        ]

    def sync_geometry(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        pw, ph = parent.width(), parent.height()
        h = min(self.BAND_HEIGHT, max(70, ph // 4))
        self.setGeometry(0, max(0, ph - h), pw, h)
        if self._active:
            self.raise_()

    def set_active(self, enabled: bool) -> None:
        self._active = bool(enabled)
        if self._active:
            self.sync_geometry()
            self.show()
            self.raise_()
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self.hide()

    def _step(self) -> None:
        if not self._active or not self.isVisible():
            self._timer.stop()
            return
        self._phase += 0.045
        for f in self._flakes:
            f[1] += f[3]
            if f[1] > 1.08:
                f[0] = self._rng.random()
                f[1] = -0.06
        self.update()

    def paintEvent(self, event) -> None:
        if not self._active:
            return
        w, h = self.width(), self.height()
        if w <= 10 or h <= 10:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)

        # Subtle Icecrown glacial mist rising from the bottom edge
        mist = QLinearGradient(0, 0, 0, h)
        mist.setColorAt(0.0, QColor(12, 34, 62, 0))
        mist.setColorAt(0.55, QColor(28, 92, 142, 22))
        mist.setColorAt(1.0, QColor(92, 225, 255, 42))
        p.fillRect(0, 0, w, h, mist)

        # Drifting snowflakes fading in softly from top of the band
        for nx, ny, r, _vy, amp, freq, poff, base_a in self._flakes:
            y = ny * h
            if y < -6 or y > h + 6:
                continue
            fade_in = min(1.0, max(0.0, ny / 0.25))
            alpha = int(base_a * fade_in)
            if alpha <= 4:
                continue
            x = (nx * w + math.sin(self._phase * freq + poff) * amp) % max(1, w)
            # Outer frosty halo for larger flakes
            if r >= 2.2:
                p.setBrush(QColor(125, 211, 252, max(12, alpha // 3)))
                p.drawEllipse(QPointF(x, y), r * 1.9, r * 1.9)
            p.setBrush(QColor(224, 246, 255, alpha))
            p.drawEllipse(QPointF(x, y), r, r)

        p.end()

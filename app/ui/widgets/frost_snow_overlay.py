"""Full-window crystalline frozen borders + Antigravity-style bottom snowfall & snowbank overlay."""

from __future__ import annotations

import math
import random
from typing import Optional

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget


class FrostSnowOverlay(QWidget):
    """Non-interactive frozen perimeter borders, corner ice crystals, and bottom snowfall/snowbank."""

    BAND_HEIGHT = 175
    BASE_FLAKES = 85
    BIN_COUNT = 160
    MAX_DRIFT_HEIGHT = 24.0

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._active = False
        self._snow_enabled = True
        self._phase = 0.0
        self._step_count = 0
        self._rng = random.Random(20030701)  # Warcraft III: The Frozen Throne release date seed

        # [nx, ny, radius, speed_y, wind_x, sway_amp, sway_freq, phase_off, alpha, depth_layer]
        self._flakes: list[list[float]] = []
        self._bins: list[float] = []
        self._glints: list[tuple[float, float, float]] = []
        self._border_cache: Optional[QPixmap] = None
        self._border_cache_key: tuple[int, int, float] = (0, 0, 1.0)

        self._init_snowbank()
        for _ in range(self.BASE_FLAKES):
            self._flakes.append(self._make_flake(random_y=True))

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 FPS, negligible CPU load
        self._timer.timeout.connect(self._step)

        if parent is not None:
            parent.installEventFilter(self)
        self.hide()

    def _init_snowbank(self) -> None:
        self._bins = []
        for i in range(self.BIN_COUNT):
            u = i / max(1, self.BIN_COUNT - 1)
            # Gentle rolling Antigravity-style snow drift contour along the bottom edge (7..12.5 px)
            base_h = (
                9.2
                + 2.1 * math.sin(u * math.tau * 1.5 + 0.4)
                + 1.15 * math.sin(u * math.tau * 3.5 + 1.9)
            )
            self._bins.append(max(5.5, base_h))
        self._glints = [
            (self._rng.uniform(0.03, 0.97), self._rng.uniform(0.25, 0.78), self._rng.uniform(0.0, math.tau))
            for _ in range(26)
        ]

    def _make_flake(self, random_y: bool = False) -> list[float]:
        layer = self._rng.choices((0, 1, 2), weights=(42, 40, 18), k=1)[0]
        if layer == 0:
            r = self._rng.uniform(0.9, 1.5)
            vy = self._rng.uniform(0.0028, 0.0052)
            wind = self._rng.uniform(-0.00025, 0.00035)
            amp = self._rng.uniform(3.0, 8.0)
            alpha = self._rng.uniform(85.0, 145.0)
        elif layer == 1:
            r = self._rng.uniform(1.6, 2.5)
            vy = self._rng.uniform(0.0046, 0.0085)
            wind = self._rng.uniform(-0.0004, 0.00055)
            amp = self._rng.uniform(6.0, 13.0)
            alpha = self._rng.uniform(135.0, 195.0)
        else:
            r = self._rng.uniform(2.6, 3.6)
            vy = self._rng.uniform(0.0068, 0.0112)
            wind = self._rng.uniform(-0.0005, 0.0007)
            amp = self._rng.uniform(9.0, 18.0)
            alpha = self._rng.uniform(185.0, 238.0)

        return [
            self._rng.random(),
            self._rng.random() if random_y else self._rng.uniform(-0.06, -0.01),
            r,
            vy,
            wind,
            amp,
            self._rng.uniform(0.65, 1.75),
            self._rng.uniform(0.0, math.tau),
            alpha,
            float(layer),
        ]

    def _snow_band_height(self, total_h: int) -> int:
        return min(self.BAND_HEIGHT, max(120, total_h // 3), max(60, total_h))

    def _sync_flake_density(self, avail_w: int) -> None:
        target = max(65, min(160, avail_w // 11))
        cur = len(self._flakes)
        if cur < target:
            for _ in range(target - cur):
                self._flakes.append(self._make_flake(random_y=True))
        elif cur > target:
            del self._flakes[target:]

    def eventFilter(self, obj, ev) -> bool:
        try:
            if obj is self.parent() and ev.type() in (
                QEvent.Type.Resize,
                QEvent.Type.Show,
            ):
                self.sync_geometry()
            return super().eventFilter(obj, ev)
        except RuntimeError:
            return False

    def sync_geometry(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        pw, ph = parent.width(), parent.height()
        if pw <= 4 or ph <= 4:
            return
        changed = self.x() != 0 or self.y() != 0 or self.width() != pw or self.height() != ph
        if changed:
            self.setGeometry(0, 0, pw, ph)
            self._sync_flake_density(pw)
        dpr = max(1.0, float(self.devicePixelRatioF()))
        if self._border_cache_key != (pw, ph, dpr):
            self._border_cache = None
        if self._active and changed:
            self.raise_()

    def set_active(self, enabled: bool, snow_enabled: bool = True) -> None:
        self._active = bool(enabled)
        self._snow_enabled = bool(snow_enabled)
        if self._active:
            self.sync_geometry()
            self.show()
            self.raise_()
            if self._snow_enabled:
                if not self._timer.isActive():
                    self._timer.start()
            else:
                self._timer.stop()
            self.update()
        else:
            self._timer.stop()
            self._border_cache = None
            self._border_cache_key = (0, 0, 1.0)
            self.hide()

    def _draw_frost_fern(
        self,
        p: QPainter,
        origin: QPointF,
        angle: float,
        length: float,
        depth: int,
        width_px: float,
        alpha: int,
        rng: random.Random,
    ) -> None:
        if depth <= 0 or length < 5.0:
            return
        end = QPointF(
            origin.x() + math.cos(angle) * length,
            origin.y() + math.sin(angle) * length,
        )
        p.setPen(QPen(QColor(225, 248, 255, alpha), width_px, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(origin, end)

        if depth >= 2:
            branches = (0.48, 0.72) if length > 22.0 else (0.58,)
            for t in branches:
                bx = origin.x() + (end.x() - origin.x()) * t
                by = origin.y() + (end.y() - origin.y()) * t
                b_orig = QPointF(bx, by)
                spread = rng.uniform(0.46, 0.76)
                child_len = length * rng.uniform(0.36, 0.54)
                self._draw_frost_fern(
                    p, b_orig, angle + spread, child_len, depth - 1, max(0.65, width_px * 0.72), int(alpha * 0.78), rng
                )
                self._draw_frost_fern(
                    p, b_orig, angle - spread, child_len, depth - 1, max(0.65, width_px * 0.72), int(alpha * 0.78), rng
                )

    def _ensure_border_cache(self, w: int, h: int) -> QPixmap:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        key = (w, h, dpr)
        if self._border_cache is not None and self._border_cache_key == key:
            return self._border_cache

        pix = QPixmap(max(1, int(round(w * dpr))), max(1, int(round(h * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)

        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        wf, hf = float(w), float(h)

        # 1. 4-sided translucent frosted inner rim vignette
        edge_t = 18.0
        edge_b = 26.0
        edge_lr = 18.0

        top_g = QLinearGradient(0.0, 0.0, 0.0, edge_t)
        top_g.setColorAt(0.0, QColor(186, 238, 255, 78))
        top_g.setColorAt(0.42, QColor(92, 200, 250, 24))
        top_g.setColorAt(1.0, QColor(56, 189, 248, 0))
        p.fillRect(QRectF(0.0, 0.0, wf, edge_t), top_g)

        bot_g = QLinearGradient(0.0, hf - edge_b, 0.0, hf)
        bot_g.setColorAt(0.0, QColor(56, 189, 248, 0))
        bot_g.setColorAt(0.58, QColor(92, 200, 250, 26))
        bot_g.setColorAt(1.0, QColor(186, 238, 255, 82))
        p.fillRect(QRectF(0.0, hf - edge_b, wf, edge_b), bot_g)

        left_g = QLinearGradient(0.0, 0.0, edge_lr, 0.0)
        left_g.setColorAt(0.0, QColor(175, 232, 255, 72))
        left_g.setColorAt(0.45, QColor(80, 190, 248, 22))
        left_g.setColorAt(1.0, QColor(56, 189, 248, 0))
        p.fillRect(QRectF(0.0, 0.0, edge_lr, hf), left_g)

        right_g = QLinearGradient(wf - edge_lr, 0.0, wf, 0.0)
        right_g.setColorAt(0.0, QColor(56, 189, 248, 0))
        right_g.setColorAt(0.55, QColor(80, 190, 248, 22))
        right_g.setColorAt(1.0, QColor(175, 232, 255, 72))
        p.fillRect(QRectF(wf - edge_lr, 0.0, edge_lr, hf), right_g)

        # 2. Crystalline corner frost creep + delicate dendritic ice ferns at all 4 corners
        rng = random.Random(20030702)
        corners = (
            (0.0, 0.0, 0.0, math.pi * 0.5),             # Top-left -> +x, +y
            (wf, 0.0, math.pi * 0.5, math.pi),          # Top-right -> -x, +y
            (wf, hf, math.pi, math.pi * 1.5),           # Bottom-right -> -x, -y
            (0.0, hf, math.pi * 1.5, math.tau),         # Bottom-left -> +x, -y
        )
        p.setPen(Qt.PenStyle.NoPen)
        for cx, cy, a0, a1 in corners:
            rad_len = min(84.0, max(58.0, min(wf, hf) * 0.13))
            c_rad = QRadialGradient(cx, cy, rad_len)
            c_rad.setColorAt(0.0, QColor(225, 248, 255, 82))
            c_rad.setColorAt(0.42, QColor(140, 218, 252, 34))
            c_rad.setColorAt(1.0, QColor(56, 189, 248, 0))
            p.setBrush(c_rad)
            p.drawEllipse(QPointF(cx, cy), rad_len, rad_len)

            # Translucent jagged frost shards hugging the corner
            for _ in range(3):
                ang_mid = rng.uniform(a0 + 0.12, a1 - 0.12)
                shard_len = rng.uniform(22.0, 46.0)
                w_ang = rng.uniform(0.14, 0.28)
                poly = QPolygonF(
                    [
                        QPointF(cx, cy),
                        QPointF(cx + math.cos(ang_mid - w_ang) * shard_len * 0.65, cy + math.sin(ang_mid - w_ang) * shard_len * 0.65),
                        QPointF(cx + math.cos(ang_mid) * shard_len, cy + math.sin(ang_mid) * shard_len),
                        QPointF(cx + math.cos(ang_mid + w_ang) * shard_len * 0.65, cy + math.sin(ang_mid + w_ang) * shard_len * 0.65),
                    ]
                )
                p.setBrush(QColor(210, 244, 255, rng.randint(18, 36)))
                p.drawPolygon(poly)

            # Branching dendritic ice crystal ferns from each corner
            fern_count = 4
            for fi in range(fern_count):
                frac = (fi + 0.5) / fern_count
                ang = a0 + frac * (a1 - a0) + rng.uniform(-0.08, 0.08)
                flen = rng.uniform(34.0, 62.0)
                self._draw_frost_fern(p, QPointF(cx, cy), ang, flen, 3, 1.15, rng.randint(85, 138), rng)

            # Subtle frost micro-speckles clustered near corner
            p.setPen(Qt.PenStyle.NoPen)
            for _ in range(18):
                ang = rng.uniform(a0 + 0.04, a1 - 0.04)
                dist = (rng.random() ** 1.3) * 68.0
                sx = cx + math.cos(ang) * dist
                sy = cy + math.sin(ang) * dist
                p.setBrush(QColor(235, 250, 255, rng.randint(55, 145)))
                sr = rng.uniform(0.65, 1.45)
                p.drawEllipse(QPointF(sx, sy), sr, sr)

        # Delicate frost crystal accents along the top/bottom/side edges
        step_x = max(140.0, wf / 7.0)
        x_pos = step_x * 0.65
        while x_pos < wf - 85.0:
            self._draw_frost_fern(
                p, QPointF(x_pos, 0.0), math.pi * 0.5 + rng.uniform(-0.28, 0.28), rng.uniform(14.0, 22.0), 2, 0.85, 76, rng
            )
            self._draw_frost_fern(
                p, QPointF(x_pos + 38.0, hf), -math.pi * 0.5 + rng.uniform(-0.28, 0.28), rng.uniform(14.0, 22.0), 2, 0.85, 82, rng
            )
            x_pos += step_x

        step_y = max(130.0, hf / 5.0)
        y_pos = step_y * 0.7
        while y_pos < hf - 85.0:
            self._draw_frost_fern(
                p, QPointF(0.0, y_pos), rng.uniform(-0.28, 0.28), rng.uniform(13.0, 21.0), 2, 0.85, 74, rng
            )
            self._draw_frost_fern(
                p, QPointF(wf, y_pos + 25.0), math.pi + rng.uniform(-0.28, 0.28), rng.uniform(13.0, 21.0), 2, 0.85, 74, rng
            )
            y_pos += step_y

        # 3. Crisp luminous frozen perimeter rim + inner frost bevel
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(210, 244, 255, 180), 1.5))
        p.drawRect(QRectF(0.75, 0.75, max(1.0, wf - 1.5), max(1.0, hf - 1.5)))
        p.setPen(QPen(QColor(125, 211, 252, 78), 1.0))
        p.drawRect(QRectF(2.2, 2.2, max(1.0, wf - 4.4), max(1.0, hf - 4.4)))

        p.end()
        self._border_cache = pix
        self._border_cache_key = key
        return pix

    def _drift_height_at(self, nx: float) -> float:
        n = len(self._bins)
        if n == 0:
            return 8.0
        pos = max(0.0, min(1.0, nx)) * (n - 1)
        idx = int(pos)
        frac = pos - idx
        if idx >= n - 1:
            return self._bins[-1]
        return self._bins[idx] * (1.0 - frac) + self._bins[idx + 1] * frac

    def _deposit_snow(self, nx: float, radius: float) -> None:
        n = len(self._bins)
        if n < 5:
            return
        center = int(round(max(0.0, min(1.0, nx)) * (n - 1)))
        amount = 0.24 * (radius / 2.2)
        weights = ((-2, 0.12), (-1, 0.25), (0, 0.40), (1, 0.25), (2, 0.12))
        for off, wt in weights:
            idx = center + off
            if 0 <= idx < n:
                self._bins[idx] = min(self.MAX_DRIFT_HEIGHT, self._bins[idx] + amount * wt)

    def _diffuse_snowbank(self) -> None:
        n = len(self._bins)
        if n < 3:
            return
        prev = list(self._bins)
        for i in range(n):
            left = prev[i - 1] if i > 0 else prev[0]
            right = prev[i + 1] if i < n - 1 else prev[-1]
            blended = 0.72 * prev[i] + 0.14 * (left + right)
            if blended > 19.0:
                blended -= 0.008
            self._bins[i] = max(5.0, min(self.MAX_DRIFT_HEIGHT, blended))

    def _step(self) -> None:
        if not self._active or not self._snow_enabled or not self.isVisible():
            self._timer.stop()
            return
        parent = self.parentWidget()
        if parent is not None and parent.isMinimized():
            return
        band_h = max(60, self._snow_band_height(self.height()))
        self._phase += 0.042
        self._step_count += 1
        wind_gust = math.sin(self._phase * 0.23) * 0.00035

        for idx, f in enumerate(self._flakes):
            f[0] = (f[0] + f[4] + wind_gust) % 1.0
            f[1] += f[3]
            y_in_band = f[1] * band_h
            drift_h = self._drift_height_at(f[0])
            surface_in_band = band_h - max(3.0, drift_h - 1.2)
            if y_in_band >= surface_in_band or f[1] > 1.03:
                if y_in_band >= surface_in_band and f[1] <= 1.04:
                    self._deposit_snow(f[0], f[2])
                self._flakes[idx] = self._make_flake(random_y=False)

        if self._step_count % 6 == 0:
            self._diffuse_snowbank()
        self.update(0, max(0, self.height() - band_h - 6), self.width(), band_h + 6)

    def _build_snowbank_path(self, w: float, h: float, offset_y: float = 0.0, scale: float = 1.0) -> QPainterPath:
        n = len(self._bins)
        pts: list[QPointF] = []
        for i in range(n):
            x = (i / max(1, n - 1)) * w
            drift = self._bins[i] * scale + offset_y
            y = max(4.0, h - drift)
            pts.append(QPointF(x, y))

        path = QPainterPath(QPointF(0.0, h))
        path.lineTo(pts[0])
        for i in range(len(pts) - 1):
            mid = QPointF((pts[i].x() + pts[i + 1].x()) * 0.5, (pts[i].y() + pts[i + 1].y()) * 0.5)
            path.quadTo(pts[i], mid)
        path.lineTo(pts[-1])
        path.lineTo(QPointF(w, h))
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:
        if not self._active:
            return
        wi, hi = self.width(), self.height()
        if wi <= 10 or hi <= 10:
            return
        w, h = float(wi), float(hi)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Draw cached crystalline frozen borders clipped to dirty rect
        border_pix = self._ensure_border_cache(wi, hi)
        dirty = event.rect()
        if dirty.isValid() and not dirty.isEmpty():
            dpr = max(1.0, float(border_pix.devicePixelRatio()))
            src = QRectF(dirty.x() * dpr, dirty.y() * dpr, dirty.width() * dpr, dirty.height() * dpr)
            p.drawPixmap(QRectF(dirty), border_pix, src)
        else:
            p.drawPixmap(0, 0, border_pix)

        if not self._snow_enabled:
            p.end()
            return

        band_h = float(self._snow_band_height(hi))
        band_top = h - band_h
        if dirty.isValid() and dirty.bottom() < int(band_top) - 6:
            p.end()
            return
        p.setPen(Qt.PenStyle.NoPen)

        # 1. Soft bottom frost horizon glow hugging ONLY the lower ~46 px
        glow_h = min(46.0, band_h * 0.42)
        glow = QLinearGradient(0.0, h - glow_h, 0.0, h)
        glow.setColorAt(0.0, QColor(56, 189, 248, 0))
        glow.setColorAt(0.55, QColor(92, 214, 255, 18))
        glow.setColorAt(1.0, QColor(186, 238, 255, 58))
        p.fillRect(1, int(h - glow_h), max(1, wi - 2), int(glow_h), glow)

        # 2. Drifting layered snowflakes over the bottom band with smoothstep fade-in
        for nx, ny, r, _vy, _wx, amp, freq, poff, base_a, layer in self._flakes:
            y = band_top + ny * band_h
            if y < band_top - 6.0 or y > h + 4.0:
                continue
            t = max(0.0, min(1.0, ny / 0.38))
            fade_in = t * t * (3.0 - 2.0 * t)
            drift_h = self._drift_height_at(nx)
            fade_bottom = max(0.25, min(1.0, (h - y) / max(8.0, drift_h + 6.0)))
            alpha = int(base_a * fade_in * fade_bottom)
            if alpha <= 4:
                continue
            x = (nx * w + math.sin(self._phase * freq + poff) * amp) % max(1.0, w)

            if layer >= 2.0:
                halo_r = r * 2.5
                rad = QRadialGradient(x, y, halo_r)
                rad.setColorAt(0.0, QColor(224, 246, 255, min(255, alpha)))
                rad.setColorAt(0.42, QColor(125, 211, 252, max(18, int(alpha * 0.45))))
                rad.setColorAt(1.0, QColor(125, 211, 252, 0))
                p.setBrush(rad)
                p.drawEllipse(QPointF(x, y), halo_r, halo_r)
                p.setBrush(QColor(244, 251, 255, alpha))
                p.drawEllipse(QPointF(x, y), r * 0.88, r * 0.88)
                if r >= 3.1 and alpha > 140:
                    p.setPen(QPen(QColor(240, 250, 255, alpha // 2), 0.9))
                    arm = r * 1.45
                    p.drawLine(QPointF(x - arm, y), QPointF(x + arm, y))
                    p.drawLine(QPointF(x, y - arm), QPointF(x, y + arm))
                    p.setPen(Qt.PenStyle.NoPen)
            elif layer >= 1.0:
                p.setBrush(QColor(156, 224, 255, max(10, alpha // 3)))
                p.drawEllipse(QPointF(x, y), r * 1.55, r * 1.55)
                p.setBrush(QColor(232, 248, 255, alpha))
                p.drawEllipse(QPointF(x, y), r, r)
            else:
                p.setBrush(QColor(210, 238, 255, alpha))
                p.drawEllipse(QPointF(x, y), r, r)

        # 3. Back translucent glacial ridge (subtle depth behind main snowbank)
        back_path = self._build_snowbank_path(w, h, offset_y=2.2, scale=1.18)
        back_grad = QLinearGradient(0.0, h - self.MAX_DRIFT_HEIGHT * 1.25, 0.0, h)
        back_grad.setColorAt(0.0, QColor(148, 216, 250, 88))
        back_grad.setColorAt(1.0, QColor(88, 174, 224, 128))
        p.setBrush(back_grad)
        p.drawPath(back_path)

        # 4. Foreground accumulated snowbank flush to the bottom edge across 100% width
        front_path = self._build_snowbank_path(w, h, offset_y=0.0, scale=1.0)
        front_grad = QLinearGradient(0.0, h - self.MAX_DRIFT_HEIGHT, 0.0, h)
        front_grad.setColorAt(0.0, QColor(246, 252, 255, 240))
        front_grad.setColorAt(0.45, QColor(218, 243, 255, 228))
        front_grad.setColorAt(1.0, QColor(162, 218, 248, 215))
        p.setBrush(front_grad)
        p.drawPath(front_path)

        # Crisp icy specular crest along the foreground snowbank
        n = len(self._bins)
        pts = [QPointF((i / max(1, n - 1)) * w, max(4.0, h - self._bins[i])) for i in range(n)]
        crest = QPainterPath(pts[0])
        for i in range(len(pts) - 1):
            mid = QPointF((pts[i].x() + pts[i + 1].x()) * 0.5, (pts[i].y() + pts[i + 1].y()) * 0.5)
            crest.quadTo(pts[i], mid)
        crest.lineTo(pts[-1])
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 195), 1.35))
        p.drawPath(crest)
        p.setPen(Qt.PenStyle.NoPen)

        # Subtle glinting frost sparkles resting on the snowbank
        for gx, rel_y, gphase in self._glints:
            twinkle = 0.5 + 0.5 * math.sin(self._phase * 2.1 + gphase)
            if twinkle < 0.55:
                continue
            ga = int(190 * ((twinkle - 0.55) / 0.45))
            dh = self._drift_height_at(gx)
            gy = h - dh * rel_y
            p.setBrush(QColor(255, 255, 255, ga))
            p.drawEllipse(QPointF(gx * w, gy), 1.25, 1.25)

        p.end()

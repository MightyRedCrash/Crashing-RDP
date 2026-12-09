"""Hover-expandable Auto refresh timer widget (default 2s, hover/click reveals 1s / 2s / 5s)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QPushButton, QWidget

from app.ui.theme import Colors, svg_icon


class RefreshTimerControl(QWidget):
    """Shows [x] Auto [2s]; hovering or clicking [2s] expands inline to [1s] [2s] [5s]."""

    interval_changed = Signal(int)  # seconds: 1, 2, or 5
    auto_toggled = Signal(bool)

    OPTIONS = (1, 2, 5)

    def __init__(self, initial_sec: int = 2, checked: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._seconds = initial_sec if initial_sec in self.OPTIONS else 2
        self._expanded = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        self.chk_auto = QCheckBox("Auto")
        self.chk_auto.setChecked(checked)
        self.chk_auto.toggled.connect(self.auto_toggled.emit)
        root.addWidget(self.chk_auto)

        # Hover container holding compact [2s] button and inline [1s | 2s | 5s] choices
        self._pill_wrap = QFrame()
        self._pill_wrap.setStyleSheet("QFrame { background: transparent; border: none; }")
        pl = QHBoxLayout(self._pill_wrap)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(3)

        self.btn_current = QPushButton(f" {self._seconds}s")
        self.btn_current.setObjectName("TimerBtn")
        self.btn_current.setFixedHeight(26)
        self.btn_current.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_current.setToolTip("Parate acá o hacé clic para cambiar entre 1s, 2s y 5s")
        self.btn_current.clicked.connect(lambda: self._set_expanded(True))
        pl.addWidget(self.btn_current)

        self._opt_btns: dict[int, QPushButton] = {}
        for sec in self.OPTIONS:
            b = QPushButton(f"{sec}s")
            b.setObjectName("PillBtn")
            b.setFixedHeight(26)
            b.setMinimumWidth(34)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setVisible(False)
            b.clicked.connect(lambda _=False, s=sec: self._pick(s))
            pl.addWidget(b)
            self._opt_btns[sec] = b

        root.addWidget(self._pill_wrap)

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(260)
        self._collapse_timer.timeout.connect(lambda: self._set_expanded(False))

        self._pill_wrap.setMouseTracking(True)
        self.setMouseTracking(True)
        self.btn_current.installEventFilter(self)
        self._pill_wrap.installEventFilter(self)
        self.refresh_theme()

    def eventFilter(self, obj, event) -> bool:
        from PySide6.QtCore import QEvent

        if obj in (self.btn_current, self._pill_wrap):
            if event.type() == QEvent.Type.Enter:
                self._collapse_timer.stop()
                self._set_expanded(True)
            elif event.type() == QEvent.Type.Leave:
                self._collapse_timer.start()
        return super().eventFilter(obj, event)

    @property
    def seconds(self) -> int:
        return self._seconds

    @property
    def interval_ms(self) -> int:
        return self._seconds * 1000

    def is_auto_enabled(self) -> bool:
        return self.chk_auto.isChecked()

    def set_auto_enabled(self, enabled: bool) -> None:
        self.chk_auto.setChecked(enabled)

    def set_seconds(self, sec: int, emit: bool = False) -> None:
        if sec not in self.OPTIONS:
            return
        changed = sec != self._seconds
        self._seconds = sec
        self.btn_current.setText(f" {self._seconds}s")
        self._sync_option_styles()
        if emit and changed:
            self.interval_changed.emit(self._seconds)

    def _pick(self, sec: int) -> None:
        self.set_seconds(sec, emit=True)
        self._set_expanded(False)

    def _set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self.btn_current.setVisible(not expanded)
        for b in self._opt_btns.values():
            b.setVisible(expanded)
        self._sync_option_styles()

    def _sync_option_styles(self) -> None:
        for sec, b in self._opt_btns.items():
            b.setProperty("active", "true" if sec == self._seconds else "false")
            b.style().unpolish(b)
            b.style().polish(b)

    def refresh_theme(self) -> None:
        self.btn_current.setIcon(svg_icon("clock", Colors.ACCENT, 12))
        self._sync_option_styles()

    def enterEvent(self, event) -> None:
        self._collapse_timer.stop()
        if self._pill_wrap.underMouse() or self.btn_current.underMouse():
            self._set_expanded(True)
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._pill_wrap.geometry().contains(event.position().toPoint()):
            self._collapse_timer.stop()
            if not self._expanded:
                self._set_expanded(True)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._expanded:
            self._collapse_timer.start()
        super().leaveEvent(event)

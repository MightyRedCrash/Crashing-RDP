"""Chrome-style draggable tab strip with collapsible color-coded tab groups.

Drop-in replacement for QTabWidget in MainWindow:
- Tab 0 (Inicio / Home) is pinned, non-closable, non-draggable, and non-groupable.
- RDP tabs (1..N) can be reordered by dragging before/after other tabs, or dragged
  onto the center (~40%) of another RDP tab to merge into a group (or onto an
  existing Group Header Pill).
- Group Header Pills can be dragged to move the entire group contiguously, clicked
  to collapse/expand (minimizar / expandir) with live member count badge, double-
  clicked to rename, or right-clicked for rename/color/collapse/ungroup/close actions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional
import uuid

from PySide6.QtCore import QEvent, QMimeData, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.ui.theme import Colors, svg_icon

MIME_TAB_ID = "application/x-crdp-tab-id"
MIME_GROUP_ID = "application/x-crdp-group-id"

GROUP_PALETTE: list[tuple[str, str, str]] = [
    ("#3B82F6", "Azul", "Blue"),
    ("#22C55E", "Verde", "Green"),
    ("#F59E0B", "Ámbar", "Amber"),
    ("#A855F7", "Violeta", "Purple"),
    ("#06B6D4", "Cian", "Cyan"),
    ("#EC4899", "Rosa", "Pink"),
    ("#EF4444", "Rojo", "Red"),
]


def _rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    if not c.isValid():
        c = QColor("#3B82F6")
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha:.3f})"


@dataclass
class TabGroup:
    group_id: str
    name: str
    color_hex: str
    collapsed: bool = False


@dataclass
class TabItem:
    tab_id: str
    widget: QWidget
    icon: QIcon
    text: str
    pinned: bool = False
    group_id: Optional[str] = None


class _TabChip(QFrame):
    """Single tab chip (pinned Inicio or draggable/closable RDP tab)."""

    clicked = Signal(str)
    close_clicked = Signal(str)
    context_menu_requested = Signal(str, QPoint)

    def __init__(self, item: TabItem, strip: "_TabStripContainer") -> None:
        super().__init__(strip)
        self.tab_id = item.tab_id
        self.pinned = item.pinned
        self._strip = strip
        self._selected = False
        self._group_color: Optional[str] = None
        self._drag_start_pos: Optional[QPoint] = None
        self._drop_zone: str = ""  # "", "before", "after", "center"

        self.setObjectName("ChromeTabChip")
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 6 if not item.pinned else 10, 0)
        lay.setSpacing(5)

        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(15, 15)
        self.lbl_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.lbl_icon)

        self.lbl_text = QLabel()
        self.lbl_text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.lbl_text)

        self.btn_close: Optional[QPushButton] = None
        if not item.pinned:
            btn = QPushButton()
            btn.setFixedSize(18, 18)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tr("Cerrar pestaña", "Close tab"))
            btn.clicked.connect(lambda: self.close_clicked.emit(self.tab_id))
            self.btn_close = btn
            lay.addWidget(btn)

        self.update_content(item, selected=False, group_color=None)

    def update_content(self, item: TabItem, selected: bool, group_color: Optional[str]) -> None:
        self._selected = selected
        self._group_color = group_color
        pm = item.icon.pixmap(14, 14) if not item.icon.isNull() else None
        if pm is not None and not pm.isNull():
            self.lbl_icon.setPixmap(pm)
            self.lbl_icon.setVisible(True)
        else:
            self.lbl_icon.setVisible(False)
        txt = item.text.strip()
        self.lbl_text.setText(txt)
        self.setToolTip(txt)
        self.lbl_text.setMaximumWidth(200 if not item.pinned else 140)
        self.refresh_style()

    def set_drop_zone(self, zone: str) -> None:
        if self._drop_zone != zone:
            self._drop_zone = zone
            self.update()

    def refresh_style(self) -> None:
        gc = self._group_color
        if self._selected:
            bg = _rgba(gc, 0.22) if gc else Colors.BG_ELEVATED
            border_top = f"2px solid {gc}" if gc else f"2px solid {Colors.ACCENT}"
            border_bot = f"2px solid {gc}" if gc else f"2px solid {Colors.ACCENT}"
            fg = Colors.TEXT_PRIMARY
            fw = "600"
        else:
            bg = _rgba(gc, 0.10) if gc else "transparent"
            border_top = f"2px solid {_rgba(gc, 0.70)}" if gc else "2px solid transparent"
            border_bot = "1px solid transparent"
            fg = Colors.TEXT_SECONDARY
            fw = "500"

        hover_bg = _rgba(gc, 0.18) if gc else Colors.BG_HOVER
        side_border = _rgba(gc, 0.35) if gc else Colors.BORDER_SUBTLE
        self.setStyleSheet(
            f"QFrame#ChromeTabChip {{"
            f"  background-color: {bg};"
            f"  border-top: {border_top};"
            f"  border-bottom: {border_bot};"
            f"  border-left: 1px solid {side_border};"
            f"  border-right: 1px solid {side_border};"
            f"  border-top-left-radius: 7px;"
            f"  border-top-right-radius: 7px;"
            f"}}"
            f"QFrame#ChromeTabChip:hover {{ background-color: {hover_bg}; }}"
        )
        self.lbl_text.setStyleSheet(
            f"background: transparent; border: none; color: {fg}; font-size: 11.5px; font-weight: {fw};"
        )
        if self.btn_close is not None:
            self.btn_close.setIcon(svg_icon("close", Colors.TEXT_SECONDARY if not self._selected else Colors.TEXT_PRIMARY, 10))
            self.btn_close.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; border-radius: 4px; padding: 0; }}"
                f"QPushButton:hover {{ background-color: rgba(239, 68, 68, 0.25); }}"
            )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
            if self.pinned:
                self.clicked.emit(self.tab_id)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton and not self.pinned:
            self.context_menu_requested.emit(self.tab_id, event.globalPosition().toPoint())
            event.accept()
            return
        if event.button() == Qt.MouseButton.MiddleButton and not self.pinned:
            self.close_clicked.emit(self.tab_id)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.pinned or self._drag_start_pos is None:
            return
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        dist = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
        if dist < QApplication.startDragDistance():
            return
        self._drag_start_pos = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_TAB_ID, self.tab_id.encode("utf-8"))
        drag.setMimeData(mime)
        pm = self.grab()
        if not pm.isNull():
            drag.setPixmap(pm)
            drag.setHotSpot(QPoint(min(pm.width() // 2, 48), pm.height() // 2))
        self._strip.begin_drag_session()
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._strip.end_drag_session()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_pos is not None:
            self._drag_start_pos = None
            if not self.pinned:
                self.clicked.emit(self.tab_id)
            event.accept()
            return
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._drop_zone:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(self._group_color or Colors.ACCENT)
        if self._drop_zone == "before":
            p.setPen(QPen(accent, 3))
            p.drawLine(2, 2, 2, self.height() - 2)
        elif self._drop_zone == "after":
            p.setPen(QPen(accent, 3))
            p.drawLine(self.width() - 2, 2, self.width() - 2, self.height() - 2)
        elif self._drop_zone == "center":
            fill = QColor(accent)
            fill.setAlpha(48)
            p.fillRect(self.rect().adjusted(1, 1, -1, -1), fill)
            p.setPen(QPen(accent, 2))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        p.end()


class _GroupPill(QFrame):
    """Chrome-style collapsible, draggable color-coded tab group pill."""

    clicked = Signal(str)
    double_clicked = Signal(str)
    context_menu_requested = Signal(str, QPoint)

    def __init__(self, group: TabGroup, member_count: int, strip: "_TabStripContainer") -> None:
        super().__init__(strip)
        self.group_id = group.group_id
        self._group = group
        self._member_count = member_count
        self._strip = strip
        self._drag_start_pos: Optional[QPoint] = None
        self._drop_zone: str = ""  # "", "before", "after", "center"

        self.setObjectName("ChromeGroupPill")
        self.setFixedHeight(26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(4)

        self.lbl_chev = QLabel()
        self.lbl_chev.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.lbl_chev)

        self.lbl_name = QLabel()
        self.lbl_name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.lbl_name)

        self.lbl_count = QLabel()
        self.lbl_count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.lbl_count)

        self.update_content(group, member_count)

    def update_content(self, group: TabGroup, member_count: int) -> None:
        self._group = group
        self._member_count = member_count
        chev = "▸" if group.collapsed else "▾"
        self.lbl_chev.setText(chev)
        self.lbl_name.setText(group.name)
        self.lbl_count.setText(str(member_count))
        self.lbl_count.setVisible(group.collapsed or member_count > 0)
        tip_state = tr("Clic para expandir", "Click to expand") if group.collapsed else tr("Clic para minimizar", "Click to collapse")
        self.setToolTip(
            f"{group.name} ({member_count}) · {tip_state} · "
            + tr("Clic derecho para opciones", "Right-click for options")
        )
        self.refresh_style()

    def set_drop_zone(self, zone: str) -> None:
        if self._drop_zone != zone:
            self._drop_zone = zone
            self.update()

    def refresh_style(self) -> None:
        c = self._group.color_hex
        self.setStyleSheet(
            f"QFrame#ChromeGroupPill {{"
            f"  background-color: {c};"
            f"  border: 1px solid {_rgba('#FFFFFF', 0.25)};"
            f"  border-radius: 6px;"
            f"}}"
            f"QFrame#ChromeGroupPill:hover {{"
            f"  background-color: {_rgba(c, 0.88)};"
            f"}}"
        )
        self.lbl_chev.setStyleSheet("color: #FFFFFF; font-size: 10px; font-weight: 700; background: transparent; border: none;")
        self.lbl_name.setStyleSheet("color: #FFFFFF; font-size: 11px; font-weight: 700; background: transparent; border: none;")
        self.lbl_count.setStyleSheet(
            "color: #FFFFFF; font-size: 10px; font-weight: 600; "
            "background: rgba(0,0,0,0.22); border-radius: 7px; padding: 0 4px; border: none;"
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.context_menu_requested.emit(self.group_id, event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_pos is not None:
            self._drag_start_pos = None
            self.clicked.emit(self.group_id)
            event.accept()
            return
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = None
            self.double_clicked.emit(self.group_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start_pos is None:
            return
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        dist = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
        if dist < QApplication.startDragDistance():
            return
        self._drag_start_pos = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_GROUP_ID, self.group_id.encode("utf-8"))
        drag.setMimeData(mime)
        pm = self.grab()
        if not pm.isNull():
            drag.setPixmap(pm)
            drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        self._strip.begin_drag_session()
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._strip.end_drag_session()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._drop_zone:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(Colors.TEXT_PRIMARY)
        if self._drop_zone == "before":
            p.setPen(QPen(accent, 3))
            p.drawLine(1, 2, 1, self.height() - 2)
        elif self._drop_zone == "after":
            p.setPen(QPen(accent, 3))
            p.drawLine(self.width() - 2, 2, self.width() - 2, self.height() - 2)
        elif self._drop_zone == "center":
            p.setPen(QPen(accent, 2))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        p.end()


class _TabStripContainer(QWidget):
    """Horizontal container accepting drag/drop for tabs and group header pills."""

    def __init__(self, owner: "ChromeWorkspaceTabs") -> None:
        super().__init__(owner)
        self._owner = owner
        self.setAcceptDrops(True)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 8, 0)
        self._layout.setSpacing(4)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        self._chips: dict[str, _TabChip] = {}
        self._pills: dict[str, _GroupPill] = {}

    def begin_drag_session(self) -> None:
        self._clear_indicators()

    def end_drag_session(self) -> None:
        self._clear_indicators()

    def _clear_indicators(self) -> None:
        for chip in self._chips.values():
            chip.set_drop_zone("")
        for pill in self._pills.values():
            pill.set_drop_zone("")

    def _hit_test(self, pos: QPoint, is_group_drag: bool) -> tuple[Optional[QWidget], str]:
        """Returns (widget, zone) where zone is 'before', 'after', or 'center'."""
        # Check group pills first
        for pill in self._pills.values():
            if pill.isVisible() and pill.geometry().contains(pos):
                if is_group_drag:
                    mid = pill.geometry().center().x()
                    return pill, ("before" if pos.x() < mid else "after")
                return pill, "center"

        # Check non-pinned tab chips
        best_chip: Optional[_TabChip] = None
        for chip in self._chips.values():
            if chip.pinned or not chip.isVisible():
                continue
            r: QRect = chip.geometry()
            if r.contains(pos):
                best_chip = chip
                break
        if best_chip is not None:
            r = best_chip.geometry()
            rel = (pos.x() - r.left()) / max(1, r.width())
            if is_group_drag:
                return best_chip, ("before" if rel < 0.5 else "after")
            if rel < 0.30:
                return best_chip, "before"
            if rel > 0.70:
                return best_chip, "after"
            return best_chip, "center"

        return None, ""

    def dragEnterEvent(self, event) -> None:
        md = event.mimeData()
        if md.hasFormat(MIME_TAB_ID) or md.hasFormat(MIME_GROUP_ID):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        md = event.mimeData()
        is_group = md.hasFormat(MIME_GROUP_ID)
        if not (is_group or md.hasFormat(MIME_TAB_ID)):
            event.ignore()
            return
        self._clear_indicators()
        pos = event.position().toPoint()
        target, zone = self._hit_test(pos, is_group)
        if target is not None and zone:
            target.set_drop_zone(zone)  # type: ignore[attr-defined]
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._clear_indicators()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._clear_indicators()
        md = event.mimeData()
        pos = event.position().toPoint()

        if md.hasFormat(MIME_GROUP_ID):
            src_gid = bytes(md.data(MIME_GROUP_ID)).decode("utf-8", errors="ignore")
            target, zone = self._hit_test(pos, is_group_drag=True)
            if isinstance(target, _GroupPill) and target.group_id != src_gid:
                self._owner.move_group_to(src_gid, target.group_id, is_target_group=True, after=(zone == "after"))
            elif isinstance(target, _TabChip):
                self._owner.move_group_to(src_gid, target.tab_id, is_target_group=False, after=(zone == "after"))
            elif target is None:
                self._owner.move_group_to_end(src_gid)
            event.acceptProposedAction()
            return

        if md.hasFormat(MIME_TAB_ID):
            src_tid = bytes(md.data(MIME_TAB_ID)).decode("utf-8", errors="ignore")
            target, zone = self._hit_test(pos, is_group_drag=False)
            if isinstance(target, _GroupPill):
                self._owner.add_tab_to_group(src_tid, target.group_id)
            elif isinstance(target, _TabChip) and target.tab_id != src_tid:
                self._owner.move_tab_to(src_tid, target.tab_id, zone or "after")
            elif target is None:
                self._owner.move_tab_to_end(src_tid)
            event.acceptProposedAction()
            return

        event.ignore()


class _HorizontalScrollArea(QScrollArea):
    """Frameless horizontal scroll strip mapping vertical mouse wheel to horizontal scroll."""

    def wheelEvent(self, event) -> None:
        bar = self.horizontalScrollBar()
        if bar is not None and bar.maximum() > 0:
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta:
                bar.setValue(bar.value() - int(delta * 0.6))
                event.accept()
                return
        super().wheelEvent(event)


class ChromeWorkspaceTabs(QWidget):
    """Chrome-style workspace tab widget with draggable tabs and collapsible groups."""

    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ChromeWorkspaceTabs")

        self._tabs: list[TabItem] = []
        self._groups: dict[str, TabGroup] = {}
        self._current_index: int = -1
        self._next_group_num: int = 1
        self._color_cursor: int = 0
        self._before_switch_hook: Optional[Callable[[], None]] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._bar_frame = QFrame(self)
        self._bar_frame.setObjectName("ChromeTabBarFrame")
        self._bar_frame.setFixedHeight(36)
        bf_lay = QHBoxLayout(self._bar_frame)
        bf_lay.setContentsMargins(0, 0, 0, 0)
        bf_lay.setSpacing(0)

        self._scroll = _HorizontalScrollArea(self._bar_frame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setFixedHeight(36)

        self._strip = _TabStripContainer(self)
        self._scroll.setWidget(self._strip)
        bf_lay.addWidget(self._scroll, 1)

        root.addWidget(self._bar_frame)

        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, 1)

        self.refresh_theme()

    # --- Hook for hiding active Win32 RdpHost cleanly before tab switches / menus ---
    def set_before_switch_hook(self, callback: Optional[Callable[[], None]]) -> None:
        self._before_switch_hook = callback

    def _run_before_switch_hook(self) -> None:
        if callable(self._before_switch_hook):
            try:
                self._before_switch_hook()
            except Exception:
                pass

    # --- QTabWidget-compatible API ---
    def count(self) -> int:
        return len(self._tabs)

    def currentIndex(self) -> int:
        return self._current_index

    def currentWidget(self) -> Optional[QWidget]:
        return self.widget(self._current_index)

    def widget(self, index: int) -> Optional[QWidget]:
        if 0 <= index < len(self._tabs):
            return self._tabs[index].widget
        return None

    def indexOf(self, widget: Optional[QWidget]) -> int:
        if widget is None:
            return -1
        for i, item in enumerate(self._tabs):
            if item.widget is widget:
                return i
        return -1

    def addTab(self, widget: QWidget, icon_or_text, text: Optional[str] = None) -> int:
        if isinstance(icon_or_text, QIcon):
            icon = icon_or_text
            label = text or ""
        else:
            icon = QIcon()
            label = str(icon_or_text or "")
        pinned = len(self._tabs) == 0
        item = TabItem(
            tab_id=f"tab_{uuid.uuid4().hex[:10]}",
            widget=widget,
            icon=icon,
            text=label,
            pinned=pinned,
            group_id=None,
        )
        self._tabs.append(item)
        self._stack.addWidget(widget)
        idx = len(self._tabs) - 1
        self._rebuild_strip()
        if self._current_index == -1:
            self._current_index = 0
            self._stack.setCurrentWidget(widget)
            self._rebuild_strip()
            self.currentChanged.emit(0)
        return idx

    def removeTab(self, index: int) -> None:
        if index < 0 or index >= len(self._tabs):
            return
        item = self._tabs.pop(index)
        old_gid = item.group_id
        self._stack.removeWidget(item.widget)
        if old_gid:
            self._cleanup_empty_groups()

        if not self._tabs:
            self._current_index = -1
            self._rebuild_strip()
            self.currentChanged.emit(-1)
            return

        if index < self._current_index:
            self._current_index -= 1
        elif index == self._current_index:
            new_idx = min(index, len(self._tabs) - 1)
            self._current_index = new_idx
            self._stack.setCurrentWidget(self._tabs[new_idx].widget)
            self._rebuild_strip()
            self.currentChanged.emit(new_idx)
            return
        self._rebuild_strip()

    def setCurrentIndex(self, index: int) -> None:
        if index < 0 or index >= len(self._tabs):
            return
        item = self._tabs[index]
        # Auto-expand collapsed group when selecting a member tab programmatically
        if item.group_id and item.group_id in self._groups and self._groups[item.group_id].collapsed:
            self._groups[item.group_id].collapsed = False
        changed = (index != self._current_index)
        if changed:
            self._run_before_switch_hook()
        self._current_index = index
        self._stack.setCurrentWidget(item.widget)
        self._rebuild_strip()
        if changed:
            self.currentChanged.emit(index)

    def tabText(self, index: int) -> str:
        if 0 <= index < len(self._tabs):
            return self._tabs[index].text
        return ""

    def setTabText(self, index: int, text: str) -> None:
        if 0 <= index < len(self._tabs):
            self._tabs[index].text = text
            self._rebuild_strip()

    def setTabIcon(self, index: int, icon: QIcon) -> None:
        if 0 <= index < len(self._tabs):
            self._tabs[index].icon = icon
            self._rebuild_strip()

    def refresh_theme(self) -> None:
        self._bar_frame.setStyleSheet(
            f"QFrame#ChromeTabBarFrame {{"
            f"  background-color: {Colors.BG_TITLEBAR};"
            f"  border-bottom: 1px solid {Colors.BORDER_SUBTLE};"
            f"}}"
        )
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:horizontal { height: 4px; background: transparent; }"
            f"QScrollBar::handle:horizontal {{ background: {Colors.SCROLL_HANDLE}; border-radius: 2px; }}"
            "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }"
        )
        self._strip.setStyleSheet("background: transparent;")
        for chip in self._strip._chips.values():
            chip.refresh_style()
        for pill in self._strip._pills.values():
            pill.refresh_style()

    # --- Helpers / Introspection ---
    def _find_tab_index(self, tab_id: str) -> int:
        for i, item in enumerate(self._tabs):
            if item.tab_id == tab_id:
                return i
        return -1

    def _group_member_indices(self, group_id: str) -> list[int]:
        return [i for i, item in enumerate(self._tabs) if item.group_id == group_id]

    def tab_ids_in_order(self) -> list[str]:
        return [t.tab_id for t in self._tabs]

    def group_of_tab(self, tab_id: str) -> Optional[TabGroup]:
        idx = self._find_tab_index(tab_id)
        if idx < 0:
            return None
        gid = self._tabs[idx].group_id
        return self._groups.get(gid) if gid else None

    def groups(self) -> list[TabGroup]:
        seen: list[str] = []
        for item in self._tabs:
            if item.group_id and item.group_id in self._groups and item.group_id not in seen:
                seen.append(item.group_id)
        return [self._groups[gid] for gid in seen]

    def _next_color(self) -> str:
        hex_c = GROUP_PALETTE[self._color_cursor % len(GROUP_PALETTE)][0]
        self._color_cursor += 1
        return hex_c

    def _cleanup_empty_groups(self) -> None:
        used = {t.group_id for t in self._tabs if t.group_id}
        for gid in list(self._groups.keys()):
            if gid not in used:
                self._groups.pop(gid, None)

    def _remember_current_widget(self) -> Optional[QWidget]:
        return self.widget(self._current_index)

    def _sync_current_index_to_widget(self, cur_widget: Optional[QWidget]) -> None:
        if cur_widget is not None:
            new_idx = self.indexOf(cur_widget)
            if new_idx >= 0:
                self._current_index = new_idx
                return
        if self._tabs:
            self._current_index = min(max(0, self._current_index), len(self._tabs) - 1)
        else:
            self._current_index = -1

    # --- Group & Reorder Operations (Chrome semantics) ---
    def create_group_with_tabs(self, tab_ids: list[str], name: str = "", color_hex: str = "") -> str:
        valid_items = [self._tabs[self._find_tab_index(tid)] for tid in tab_ids if self._find_tab_index(tid) > 0]
        if not valid_items:
            return ""
        gid = f"grp_{uuid.uuid4().hex[:8]}"
        grp_name = name.strip() or f"{tr('Grupo', 'Group')} {self._next_group_num}"
        self._next_group_num += 1
        grp_color = color_hex or self._next_color()
        self._groups[gid] = TabGroup(group_id=gid, name=grp_name, color_hex=grp_color, collapsed=False)

        cur_w = self._remember_current_widget()
        anchor_idx = self._tabs.index(valid_items[0])
        for it in valid_items:
            it.group_id = gid
        # Make members contiguous at anchor position
        rest = [it for it in self._tabs if it.group_id != gid]
        members = [it for it in self._tabs if it.group_id == gid]
        insert_pos = max(1, min(anchor_idx, len(rest)))
        self._tabs = rest[:insert_pos] + members + rest[insert_pos:]
        self._cleanup_empty_groups()
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()
        return gid

    def add_tab_to_group(self, tab_id: str, group_id: str) -> None:
        if group_id not in self._groups:
            return
        idx = self._find_tab_index(tab_id)
        if idx <= 0:
            return
        cur_w = self._remember_current_widget()
        item = self._tabs.pop(idx)
        item.group_id = group_id
        self._groups[group_id].collapsed = False
        members = self._group_member_indices(group_id)
        if members:
            insert_at = members[-1] + 1
        else:
            insert_at = len(self._tabs)
        self._tabs.insert(insert_at, item)
        self._cleanup_empty_groups()
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()

    def remove_tab_from_group(self, tab_id: str) -> None:
        idx = self._find_tab_index(tab_id)
        if idx <= 0:
            return
        item = self._tabs[idx]
        gid = item.group_id
        if not gid:
            return
        cur_w = self._remember_current_widget()
        item.group_id = None
        # Move tab immediately after the remaining members of its former group
        members = self._group_member_indices(gid)
        if members:
            self._tabs.pop(idx)
            after_pos = max(i for i, t in enumerate(self._tabs) if t.group_id == gid) + 1
            self._tabs.insert(after_pos, item)
        self._cleanup_empty_groups()
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()

    def move_tab_to(self, src_tab_id: str, target_tab_id: str, zone: str = "before") -> None:
        if src_tab_id == target_tab_id:
            return
        src_idx = self._find_tab_index(src_tab_id)
        tgt_idx = self._find_tab_index(target_tab_id)
        if src_idx <= 0 or tgt_idx <= 0:
            return

        tgt_item = self._tabs[tgt_idx]
        if zone == "center":
            if tgt_item.group_id and tgt_item.group_id in self._groups:
                self.add_tab_to_group(src_tab_id, tgt_item.group_id)
            else:
                self.create_group_with_tabs([tgt_item.tab_id, src_tab_id])
            return

        cur_w = self._remember_current_widget()
        src_item = self._tabs.pop(src_idx)
        new_tgt_idx = self._find_tab_index(target_tab_id)
        insert_pos = new_tgt_idx if zone == "before" else new_tgt_idx + 1
        insert_pos = max(1, min(insert_pos, len(self._tabs)))

        # Decide group membership based on adjacent neighbors (Chrome-like)
        prev_gid = self._tabs[insert_pos - 1].group_id if insert_pos - 1 >= 1 else None
        next_gid = self._tabs[insert_pos].group_id if insert_pos < len(self._tabs) else None
        if tgt_item.group_id and not self._groups.get(tgt_item.group_id, TabGroup("", "", "")).collapsed:
            if prev_gid == tgt_item.group_id and next_gid == tgt_item.group_id:
                src_item.group_id = tgt_item.group_id
            elif zone == "before" and next_gid == tgt_item.group_id:
                src_item.group_id = tgt_item.group_id
            elif zone == "after" and prev_gid == tgt_item.group_id:
                src_item.group_id = tgt_item.group_id
            else:
                src_item.group_id = None
        else:
            src_item.group_id = prev_gid if (prev_gid and prev_gid == next_gid) else None

        self._tabs.insert(insert_pos, src_item)
        self._cleanup_empty_groups()
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()

    def move_tab_to_end(self, src_tab_id: str) -> None:
        src_idx = self._find_tab_index(src_tab_id)
        if src_idx <= 0:
            return
        cur_w = self._remember_current_widget()
        item = self._tabs.pop(src_idx)
        item.group_id = None
        self._tabs.append(item)
        self._cleanup_empty_groups()
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()

    def move_group_to(self, src_group_id: str, target_id: str, is_target_group: bool, after: bool = False) -> None:
        if src_group_id not in self._groups:
            return
        if is_target_group and target_id == src_group_id:
            return
        cur_w = self._remember_current_widget()
        members = [t for t in self._tabs if t.group_id == src_group_id]
        if not members:
            return
        rest = [t for t in self._tabs if t.group_id != src_group_id]
        if is_target_group:
            tgt_positions = [i for i, t in enumerate(rest) if t.group_id == target_id]
            if not tgt_positions:
                return
            insert_pos = (tgt_positions[-1] + 1) if after else tgt_positions[0]
        else:
            tgt_idx = next((i for i, t in enumerate(rest) if t.tab_id == target_id), -1)
            if tgt_idx <= 0:
                return
            insert_pos = tgt_idx + 1 if after else tgt_idx
        insert_pos = max(1, min(insert_pos, len(rest)))
        self._tabs = rest[:insert_pos] + members + rest[insert_pos:]
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()

    def move_group_to_end(self, src_group_id: str) -> None:
        if src_group_id not in self._groups:
            return
        cur_w = self._remember_current_widget()
        members = [t for t in self._tabs if t.group_id == src_group_id]
        rest = [t for t in self._tabs if t.group_id != src_group_id]
        self._tabs = rest + members
        self._sync_current_index_to_widget(cur_w)
        self._rebuild_strip()

    def toggle_group_collapsed(self, group_id: str) -> None:
        grp = self._groups.get(group_id)
        if grp is None:
            return
        new_state = not grp.collapsed
        grp.collapsed = new_state
        if new_state:
            cur_item = self._tabs[self._current_index] if 0 <= self._current_index < len(self._tabs) else None
            if cur_item is not None and cur_item.group_id == group_id:
                self._run_before_switch_hook()
                self._current_index = 0
                self._stack.setCurrentWidget(self._tabs[0].widget)
                self._rebuild_strip()
                self.currentChanged.emit(0)
                return
        self._rebuild_strip()

    def rename_group(self, group_id: str, new_name: str) -> None:
        grp = self._groups.get(group_id)
        cleaned = new_name.strip()
        if grp is not None and cleaned:
            grp.name = cleaned
            self._rebuild_strip()

    def recolor_group(self, group_id: str, color_hex: str) -> None:
        grp = self._groups.get(group_id)
        if grp is not None and color_hex:
            grp.color_hex = color_hex
            self._rebuild_strip()

    def ungroup(self, group_id: str) -> None:
        if group_id not in self._groups:
            return
        for item in self._tabs:
            if item.group_id == group_id:
                item.group_id = None
        self._groups.pop(group_id, None)
        self._rebuild_strip()

    def close_group_tabs(self, group_id: str) -> None:
        indices = sorted(self._group_member_indices(group_id), reverse=True)
        for idx in indices:
            if idx > 0:
                self.tabCloseRequested.emit(idx)

    # --- UI callbacks & menus ---
    def _on_chip_clicked(self, tab_id: str) -> None:
        idx = self._find_tab_index(tab_id)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def _on_chip_close(self, tab_id: str) -> None:
        idx = self._find_tab_index(tab_id)
        if idx > 0:
            self.tabCloseRequested.emit(idx)

    def _prompt_rename_group(self, group_id: str) -> None:
        grp = self._groups.get(group_id)
        if grp is None:
            return
        self._run_before_switch_hook()
        text, ok = QInputDialog.getText(
            self,
            tr("Renombrar grupo", "Rename group"),
            tr("Nombre del grupo:", "Group name:"),
            text=grp.name,
        )
        if ok and text.strip():
            self.rename_group(group_id, text.strip())

    def _open_tab_context_menu(self, tab_id: str, global_pos: QPoint) -> None:
        idx = self._find_tab_index(tab_id)
        if idx <= 0:
            return
        self._run_before_switch_hook()
        item = self._tabs[idx]
        menu = QMenu(self)

        act_new_grp = menu.addAction(tr("Agregar a nuevo grupo...", "Add to new group..."))
        sub_add: Optional[QMenu] = None
        other_groups = [g for g in self.groups() if g.group_id != item.group_id]
        if other_groups:
            sub_add = menu.addMenu(tr("Agregar al grupo", "Add to group"))
            for g in other_groups:
                a = sub_add.addAction(g.name)
                a.setData(("add", g.group_id))

        act_ungroup = None
        if item.group_id:
            act_ungroup = menu.addAction(tr("Quitar del grupo", "Remove from group"))

        menu.addSeparator()
        act_close = menu.addAction(tr("Cerrar pestaña", "Close tab"))

        chosen = menu.exec(global_pos)
        if chosen is act_new_grp:
            name, ok = QInputDialog.getText(
                self,
                tr("Nuevo grupo de pestañas", "New tab group"),
                tr("Nombre del grupo:", "Group name:"),
                text=f"{tr('Grupo', 'Group')} {self._next_group_num}",
            )
            if ok:
                self.create_group_with_tabs([tab_id], name=name)
        elif chosen is act_ungroup:
            self.remove_tab_from_group(tab_id)
        elif chosen is act_close:
            self._on_chip_close(tab_id)
        elif chosen is not None and isinstance(chosen.data(), tuple) and chosen.data()[0] == "add":
            self.add_tab_to_group(tab_id, chosen.data()[1])
        menu.deleteLater()

    def _open_group_context_menu(self, group_id: str, global_pos: QPoint) -> None:
        grp = self._groups.get(group_id)
        if grp is None:
            return
        self._run_before_switch_hook()
        menu = QMenu(self)
        act_rename = menu.addAction(tr("Renombrar grupo...", "Rename group..."))

        color_menu = menu.addMenu(tr("Color del grupo", "Group color"))
        for hex_c, name_es, name_en in GROUP_PALETTE:
            a = color_menu.addAction(tr(name_es, name_en))
            a.setData(("color", hex_c))

        toggle_lbl = tr("Expandir grupo", "Expand group") if grp.collapsed else tr("Minimizar grupo", "Collapse group")
        act_toggle = menu.addAction(toggle_lbl)
        act_ungroup = menu.addAction(tr("Desagrupar", "Ungroup"))
        menu.addSeparator()
        act_close_grp = menu.addAction(tr("Cerrar pestañas del grupo", "Close group tabs"))

        chosen = menu.exec(global_pos)
        if chosen is act_rename:
            self._prompt_rename_group(group_id)
        elif chosen is act_toggle:
            self.toggle_group_collapsed(group_id)
        elif chosen is act_ungroup:
            self.ungroup(group_id)
        elif chosen is act_close_grp:
            self.close_group_tabs(group_id)
        elif chosen is not None and isinstance(chosen.data(), tuple) and chosen.data()[0] == "color":
            self.recolor_group(group_id, chosen.data()[1])
        menu.deleteLater()

    # --- Strip rebuild ---
    def _rebuild_strip(self) -> None:
        lay = self._strip._layout
        while lay.count():
            child = lay.takeAt(0)
            w = child.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._strip._chips.clear()
        self._strip._pills.clear()

        rendered_groups: set[str] = set()
        for idx, item in enumerate(self._tabs):
            gid = item.group_id if (not item.pinned and item.group_id in self._groups) else None
            if gid is not None and gid not in rendered_groups:
                rendered_groups.add(gid)
                grp = self._groups[gid]
                member_count = len(self._group_member_indices(gid))
                pill = _GroupPill(grp, member_count, self._strip)
                pill.clicked.connect(self.toggle_group_collapsed)
                pill.double_clicked.connect(self._prompt_rename_group)
                pill.context_menu_requested.connect(self._open_group_context_menu)
                self._strip._pills[gid] = pill
                lay.addWidget(pill)

            if gid is not None and self._groups[gid].collapsed:
                continue

            chip = _TabChip(item, self._strip)
            gc = self._groups[gid].color_hex if gid is not None else None
            chip.update_content(item, selected=(idx == self._current_index), group_color=gc)
            chip.clicked.connect(self._on_chip_clicked)
            chip.close_clicked.connect(self._on_chip_close)
            chip.context_menu_requested.connect(self._open_tab_context_menu)
            self._strip._chips[item.tab_id] = chip
            lay.addWidget(chip)

        lay.addStretch(1)

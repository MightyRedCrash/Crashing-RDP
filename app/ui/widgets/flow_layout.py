"""Reusable responsive wrapping flow layout for toolbars and button strips."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy


class WrapFlowLayout(QLayout):
    """Left-to-right wrapping layout with vertically centered controls per row."""

    def __init__(self, parent=None, margin: int = 0, h_spacing: int = 8, v_spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self._hfw_cache: dict[int, int] = {}
        self._min_cache: Optional[QSize] = None
        self.setContentsMargins(margin, margin, margin, margin)

    def invalidate(self) -> None:
        self._hfw_cache.clear()
        self._min_cache = None
        super().invalidate()

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)
        self._hfw_cache.clear()
        self._min_cache = None

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            self._hfw_cache.clear()
            self._min_cache = None
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        w = max(120, int(width))
        cached = self._hfw_cache.get(w)
        if cached is not None:
            return cached
        val = self._do_layout(QRect(0, 0, w, 0), test_only=True)
        if len(self._hfw_cache) >= 64:
            self._hfw_cache.clear()
        self._hfw_cache[w] = val
        return val

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        if self._min_cache is not None:
            return self._min_cache
        size = QSize(0, 0)
        parent_w = self.parentWidget()
        for item in self._items:
            w = item.widget()
            if w is not None and parent_w is not None and not w.isVisibleTo(parent_w):
                continue
            size = size.expandedTo(item.minimumSize())
        l, t, r, b = self.getContentsMargins()
        size += QSize(l + r, t + b)
        self._min_cache = size
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        eff = rect.adjusted(left, top, -right, -bottom)
        avail_w = max(80, eff.width())
        parent_w = self.parentWidget()

        rows: list[list[tuple[QLayoutItem, QSize, bool]]] = []
        curr_row: list[tuple[QLayoutItem, QSize, bool]] = []
        curr_w = 0

        for item in self._items:
            w = item.widget()
            if w is not None and parent_w is not None and not w.isVisibleTo(parent_w):
                continue
            hint = item.sizeHint()
            min_sz = item.minimumSize()
            req_w = max(min_sz.width(), hint.width())
            req_h = max(min_sz.height(), hint.height())
            sz = QSize(min(req_w, avail_w), req_h)
            is_exp = (item.expandingDirections() & Qt.Orientation.Horizontal) != 0 and (
                w is None or w.maximumWidth() > req_w
            )

            next_w = sz.width() if not curr_row else (curr_w + self._h_spacing + sz.width())
            if curr_row and next_w > avail_w:
                rows.append(curr_row)
                curr_row = [(item, sz, is_exp)]
                curr_w = sz.width()
            else:
                curr_row.append((item, sz, is_exp))
                curr_w = next_w

        if curr_row:
            rows.append(curr_row)

        y = eff.y()
        for r_idx, row in enumerate(rows):
            row_h = max(sz.height() for _, sz, _ in row)
            used_w = sum(sz.width() for _, sz, _ in row) + self._h_spacing * max(0, len(row) - 1)
            extra = max(0, avail_w - used_w)
            exp_count = sum(1 for _, _, exp in row if exp)

            if not test_only:
                x = eff.x()
                rem_extra = extra
                rem_exp = exp_count
                for item, sz, is_exp in row:
                    item_w = sz.width()
                    if is_exp and rem_exp > 0:
                        share = rem_extra // rem_exp
                        w = item.widget()
                        max_w = w.maximumWidth() if w is not None else 16777215
                        capped = min(max_w, item_w + share)
                        rem_extra -= (capped - item_w)
                        rem_exp -= 1
                        item_w = capped
                    iy = y + max(0, (row_h - sz.height()) // 2)
                    item.setGeometry(QRect(QPoint(x, iy), QSize(item_w, sz.height())))
                    x += item_w + self._h_spacing

            y += row_h
            if r_idx < len(rows) - 1:
                y += self._v_spacing

        return (y - rect.y()) + bottom

"""Compatibility shim allowing Crashing-RDP to run on both PySide6 (Win 10+/Linux/Mac) and PySide2 (Win Server 2012)."""

from __future__ import annotations

import sys
import types


class _ScopedEnumProxy:
    """Forwards PySide6 scoped enum access (e.g. Qt.WindowType.FramelessWindowHint) to PySide2 flat enums."""

    def __init__(self, target_cls: object) -> None:
        self._target = target_cls

    def __getattr__(self, name: str):
        return getattr(self._target, name)


_QT_SCOPED_GROUPS = (
    "AlignmentFlag",
    "ApplicationAttribute",
    "AspectRatioMode",
    "BrushStyle",
    "CaseSensitivity",
    "CheckState",
    "ContextMenuPolicy",
    "CursorShape",
    "FocusPolicy",
    "GlobalColor",
    "HighDpiScaleFactorRoundingPolicy",
    "ItemDataRole",
    "ItemFlag",
    "Key",
    "KeyboardModifier",
    "MatchFlag",
    "MouseButton",
    "Orientation",
    "PenStyle",
    "ScrollBarPolicy",
    "ShortcutContext",
    "TextElideMode",
    "TextFlag",
    "TimerType",
    "ToolButtonStyle",
    "TransformationMode",
    "WidgetAttribute",
    "WindowState",
    "WindowType",
)

_CLASS_SCOPED_GROUPS = {
    "QtCore": {
        "QEasingCurve": ("Type",),
        "QEvent": ("Type",),
        "QIODevice": ("OpenModeFlag",),
    },
    "QtGui": {
        "QFont": ("Weight", "StyleHint"),
        "QImage": ("Format",),
        "QPainter": ("RenderHint",),
        "QPalette": ("ColorRole", "ColorGroup"),
        "QTextCursor": ("MoveOperation", "MoveMode"),
    },
    "QtWidgets": {
        "QDialog": ("DialogCode",),
        "QFrame": ("Shape", "Shadow"),
        "QHeaderView": ("ResizeMode",),
        "QLineEdit": ("EchoMode",),
        "QMessageBox": ("StandardButton", "Icon"),
        "QSizePolicy": ("Policy",),
        "QTabBar": ("ButtonPosition",),
        "QTableWidget": ("EditTrigger", "SelectionBehavior", "SelectionMode"),
        "QAbstractItemView": ("EditTrigger", "SelectionBehavior", "SelectionMode"),
    },
}


def install_qt_compat() -> bool:
    """Registers PySide2 under PySide6 module names when PySide6 is unavailable. Returns True if using PySide2."""
    try:
        import PySide6  # noqa: F401
        return False
    except ImportError:
        pass

    import PySide2
    from PySide2 import QtCore, QtGui, QtSvg, QtWidgets

    # Map Qt.ScopedEnum -> Qt
    qt_proxy = _ScopedEnumProxy(QtCore.Qt)
    for grp in _QT_SCOPED_GROUPS:
        if not hasattr(QtCore.Qt, grp):
            setattr(QtCore.Qt, grp, qt_proxy)

    # Map Class.ScopedEnum -> Class on PySide2 classes
    mod_map = {"QtCore": QtCore, "QtGui": QtGui, "QtWidgets": QtWidgets}
    for mod_name, classes in _CLASS_SCOPED_GROUPS.items():
        mod = mod_map[mod_name]
        for cls_name, groups in classes.items():
            cls = getattr(mod, cls_name, None)
            if cls is None:
                continue
            proxy = _ScopedEnumProxy(cls)
            for grp in groups:
                if not hasattr(cls, grp):
                    setattr(cls, grp, proxy)

    # Qt5 -> Qt6 class relocations
    if not hasattr(QtGui, "QShortcut") and hasattr(QtWidgets, "QShortcut"):
        QtGui.QShortcut = QtWidgets.QShortcut
    if not hasattr(QtGui, "QAction") and hasattr(QtWidgets, "QAction"):
        QtGui.QAction = QtWidgets.QAction

    # .exec() aliases for Qt5 .exec_()
    for cls in (
        QtWidgets.QApplication,
        QtWidgets.QDialog,
        QtWidgets.QMenu,
        QtWidgets.QMessageBox,
        QtWidgets.QInputDialog,
        QtWidgets.QFileDialog,
        QtWidgets.QColorDialog,
        QtCore.QEventLoop,
    ):
        if cls is not None and not hasattr(cls, "exec") and hasattr(cls, "exec_"):
            cls.exec = cls.exec_

    # Event position() / globalPosition() aliases returning QPointF
    if not hasattr(QtGui.QMouseEvent, "position"):
        QtGui.QMouseEvent.position = lambda self: QtCore.QPointF(self.pos())
    if not hasattr(QtGui.QMouseEvent, "globalPosition"):
        QtGui.QMouseEvent.globalPosition = lambda self: QtCore.QPointF(self.globalPos())
    if hasattr(QtGui, "QHoverEvent") and not hasattr(QtGui.QHoverEvent, "position"):
        QtGui.QHoverEvent.position = lambda self: QtCore.QPointF(self.pos())
    if hasattr(QtGui, "QWheelEvent") and not hasattr(QtGui.QWheelEvent, "position"):
        QtGui.QWheelEvent.position = lambda self: QtCore.QPointF(self.pos())

    # Register fake PySide6 package pointing to PySide2 submodules
    shim_pkg = types.ModuleType("PySide6")
    shim_pkg.__path__ = getattr(PySide2, "__path__", [])
    shim_pkg.__version__ = getattr(PySide2, "__version__", "5.15")
    shim_pkg.QtCore = QtCore
    shim_pkg.QtGui = QtGui
    shim_pkg.QtWidgets = QtWidgets
    shim_pkg.QtSvg = QtSvg

    sys.modules["PySide6"] = shim_pkg
    sys.modules["PySide6.QtCore"] = QtCore
    sys.modules["PySide6.QtGui"] = QtGui
    sys.modules["PySide6.QtWidgets"] = QtWidgets
    sys.modules["PySide6.QtSvg"] = QtSvg
    return True

"""Minimalist Antigravity-inspired frameless window titlebar with Theme & Focus Color picker."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QWidget,
)

from app.ui.theme import (
    ACCENT_PRESETS,
    THEME_GROUPS,
    THEME_PRESETS,
    Colors,
    build_themed_logo_pixmap,
    get_theme_group,
    svg_icon,
)


class AntigravityTitleBar(QWidget):
    """Slim 40px top bar with sidebar toggle, brand, compact search, guide, theme picker, and window controls."""

    toggle_sidebar_clicked = Signal()
    search_changed = Signal(str)
    add_server_clicked = Signal()
    profile_clicked = Signal()
    guide_clicked = Signal()
    theme_changed = Signal(str)   # "dark", "matrix", "scifi", "portal2", "older_brother", "vapewave"
    accent_changed = Signal(str)  # "blue", "green", "red", "yellow", "magenta"
    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setFixedHeight(40)
        self._drag_pos: QPoint | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 6, 0)
        layout.setSpacing(7)

        self.btn_menu = QPushButton()
        self.btn_menu.setObjectName("IconBtn")
        self.btn_menu.setFixedSize(28, 28)
        self.btn_menu.setToolTip("Desplegar / contraer menú (Ctrl+B)")
        self.btn_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_menu.clicked.connect(self.toggle_sidebar_clicked.emit)
        layout.addWidget(self.btn_menu)

        self.logo_lbl = QLabel()
        self.logo_lbl.setFixedSize(20, 20)
        layout.addWidget(self.logo_lbl)

        self.title_lbl = QLabel("Crashing-RDP 2.5.7")
        layout.addWidget(self.title_lbl)

        layout.addStretch(1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar...")
        self.search_input.setMinimumWidth(110)
        self.search_input.setMaximumWidth(250)
        self.search_input.setFixedHeight(27)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.search_changed.emit)
        layout.addWidget(self.search_input, 1)

        layout.addStretch(1)

        # Export / Import encrypted profile button
        self.btn_profile = QPushButton()
        self.btn_profile.setObjectName("IconBtn")
        self.btn_profile.setFixedSize(28, 28)
        self.btn_profile.setToolTip("Exportar / Importar perfil cifrado (.crdp.txt)")
        self.btn_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_profile.clicked.connect(self.profile_clicked.emit)
        layout.addWidget(self.btn_profile)

        # Integrated User Guide button right next to Theme switcher
        self.btn_guide = QPushButton()
        self.btn_guide.setObjectName("IconBtn")
        self.btn_guide.setFixedSize(28, 28)
        self.btn_guide.setToolTip("Guía de usuario, conexión, seguridad y funciones (F1)")
        self.btn_guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_guide.clicked.connect(self.guide_clicked.emit)
        layout.addWidget(self.btn_guide)

        # Theme & focus color switcher icon
        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("IconBtn")
        self.btn_theme.setFixedSize(28, 28)
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.clicked.connect(self._open_theme_menu)
        layout.addWidget(self.btn_theme)

        self.btn_add = QPushButton(" Nueva")
        self.btn_add.setObjectName("PrimaryBtn")
        self.btn_add.setFixedHeight(26)
        self.btn_add.setToolTip("Nueva conexión RDP (Ctrl+N)")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(self.add_server_clicked.emit)
        layout.addWidget(self.btn_add)

        self.btn_min = QPushButton()
        self.btn_min.setObjectName("WinBtn")
        self.btn_min.setToolTip("Minimizar")
        self.btn_min.clicked.connect(self.minimize_clicked.emit)
        layout.addWidget(self.btn_min)

        self.btn_max = QPushButton()
        self.btn_max.setObjectName("WinBtn")
        self.btn_max.setToolTip("Maximizar / Restaurar")
        self.btn_max.clicked.connect(self.maximize_clicked.emit)
        layout.addWidget(self.btn_max)

        self.btn_close = QPushButton()
        self.btn_close.setObjectName("WinCloseBtn")
        self.btn_close.setToolTip("Cerrar")
        self.btn_close.clicked.connect(self.close_clicked.emit)
        layout.addWidget(self.btn_close)

        self.refresh_theme()

    def refresh_theme(self) -> None:
        self.btn_menu.setIcon(svg_icon("sidebar", Colors.TEXT_SECONDARY, 16))
        self.logo_lbl.setPixmap(build_themed_logo_pixmap(20))

        tid = Colors.CURRENT_THEME
        if tid == "matrix":
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13px; font-weight: 700; "
                f"letter-spacing: 0.7px; color: {Colors.TEXT_PRIMARY};"
            )
        elif tid == "vapewave":
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13.5px; font-weight: 700; "
                f"font-style: italic; letter-spacing: 0.8px; color: {Colors.CYAN};"
            )
        elif tid == "portal2":
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13px; font-weight: 700; "
                f"letter-spacing: 0.6px; color: {Colors.TEXT_PRIMARY};"
            )
        elif tid == "black_mesa":
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13.5px; font-weight: 700; "
                f"letter-spacing: 0.8px; color: {Colors.ACCENT_BORDER};"
            )
        elif tid == "older_brother":
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13px; font-weight: 700; "
                f"letter-spacing: 0.3px; color: {Colors.ACCENT_BORDER};"
            )
        elif tid == "frost_throne":
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13.5px; font-weight: 700; "
                f"letter-spacing: 0.9px; color: {Colors.PILL_TEXT};"
            )
        else:
            title_css = (
                f"font-family: {Colors.FONT_FAMILY}; font-size: 13px; font-weight: 600; "
                f"color: {Colors.TEXT_PRIMARY};"
            )
        self.title_lbl.setStyleSheet(title_css)

        self.search_input.setStyleSheet(
            f"QLineEdit {{ background-color: {Colors.BG_SURFACE}; border: 1px solid {Colors.BORDER_SUBTLE}; "
            f"border-radius: {Colors.RADIUS_CTRL}; padding: 0 10px; font-size: 12px; color: {Colors.TEXT_PRIMARY}; }}"
            f"QLineEdit:focus {{ border-color: {Colors.ACCENT}; }}"
        )

        self.btn_profile.setIcon(svg_icon("transfer", Colors.ACCENT_BORDER, 15))
        self.btn_guide.setIcon(svg_icon("book", Colors.CYAN, 15))

        theme_meta = THEME_PRESETS.get(Colors.CURRENT_THEME, THEME_PRESETS["dark"])
        grp = get_theme_group(Colors.CURRENT_THEME)
        ico_name = theme_meta["icon"]
        self.btn_theme.setIcon(svg_icon(ico_name, Colors.ACCENT, 16))
        if len(grp["styles"]) > 1:
            active_lbl = f"{grp['label']} · {theme_meta['label']}"
            tip_suffix = " o estilo"
        else:
            active_lbl = grp["label"]
            tip_suffix = " o color de énfasis" if Colors.SUPPORTS_ACCENT else ""
        self.btn_theme.setToolTip(f"Tema: {active_lbl} · Clic para cambiar tema{tip_suffix}")

        self.btn_add.setIcon(svg_icon("plus", Colors.ON_ACCENT, 13))
        self.btn_add.setStyleSheet(f"padding: 0 10px; font-size: 12px; border-radius: {Colors.RADIUS_CTRL};")

        self.btn_min.setIcon(svg_icon("minimize", Colors.TEXT_SECONDARY, 13))
        self.btn_max.setIcon(svg_icon("maximize", Colors.TEXT_SECONDARY, 13))
        self.btn_close.setIcon(svg_icon("close", Colors.TEXT_SECONDARY, 13))

    def _open_theme_menu(self) -> None:
        menu = QMenu(self)

        hdr_t = menu.addAction("Tema visual")
        hdr_t.setEnabled(False)

        active_group = get_theme_group(Colors.CURRENT_THEME)

        for grp in THEME_GROUPS:
            is_active_grp = grp["id"] == active_group["id"]
            mark = "✓ " if is_active_grp else "   "
            ico_col = Colors.ACCENT if is_active_grp else Colors.TEXT_SECONDARY
            target_style = Colors.CURRENT_THEME if is_active_grp else grp["default_style"]
            act = menu.addAction(svg_icon(grp["icon"], ico_col, 14), f"{mark}{grp['label']}")
            act.setData(("theme", target_style))

        if Colors.SUPPORTS_ACCENT:
            menu.addSeparator()
            hdr_a = menu.addAction("Color de énfasis (Default)")
            hdr_a.setEnabled(False)

            for aid, ameta in ACCENT_PRESETS.items():
                mark = "✓ " if aid == Colors.CURRENT_ACCENT else "   "
                act = menu.addAction(svg_icon("dot", ameta["swatch"], 13), f"{mark}{ameta['label']}")
                act.setData(("accent", aid))
        elif len(active_group["styles"]) > 1:
            menu.addSeparator()
            hdr_s = menu.addAction(f"Estilo ({active_group['label']})")
            hdr_s.setEnabled(False)

            for sid in active_group["styles"]:
                smeta = THEME_PRESETS[sid]
                is_cur = sid == Colors.CURRENT_THEME
                mark = "✓ " if is_cur else "   "
                ico_col = Colors.ACCENT if is_cur else Colors.TEXT_SECONDARY
                act = menu.addAction(svg_icon(smeta["icon"], ico_col, 14), f"{mark}{smeta['label']}")
                act.setData(("theme", sid))

        chosen = menu.exec(self.btn_theme.mapToGlobal(QPoint(0, self.btn_theme.height() + 4)))
        payload = chosen.data() if chosen is not None else None
        menu.deleteLater()
        if isinstance(payload, tuple) and len(payload) == 2:
            kind, val = payload
            if kind == "theme":
                QTimer.singleShot(0, lambda v=val: self.theme_changed.emit(v))
            elif kind == "accent":
                QTimer.singleShot(0, lambda v=val: self.accent_changed.emit(v))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win and not win.isMaximized():
                import sys
                if sys.platform != "win32":
                    wh = win.windowHandle()
                    if wh is not None and wh.startSystemMove():
                        event.accept()
                        return
                self._drag_pos = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            win = self.window()
            if win and not win.isMaximized():
                win.move(event.globalPosition().toPoint() - self._drag_pos)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximize_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

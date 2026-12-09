"""Collapsible per-server Shared Notepad & Clipboard History drawer for RDP sessions."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.notes_store import ServerNotesStore
from app.ui.theme import Colors, svg_icon


class _ClipboardItemCard(QFrame):
    """Compact clickable card showing one copied/pasted snippet from this server's history."""

    copy_requested = Signal(str)
    append_note_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, entry: dict, parent=None) -> None:
        super().__init__(parent)
        self.entry_id = str(entry["id"])
        self.full_text = str(entry["text"])
        self.source = str(entry.get("source") or "Compartido")
        self.ts = str(entry.get("ts") or "")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(self.full_text[:1200] + ("…" if len(self.full_text) > 1200 else ""))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 8, 8)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        src_color = Colors.CYAN if self.source == "Remoto" else Colors.ACCENT
        self.lbl_meta = QLabel(f"{self.ts} · {self.source}")
        self.lbl_meta.setStyleSheet(
            f"font-size: 10.5px; font-weight: 600; color: {src_color}; background: transparent;"
        )
        top.addWidget(self.lbl_meta)

        self.lbl_copied = QLabel("¡Copiado!")
        self.lbl_copied.setVisible(False)
        self.lbl_copied.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {Colors.SUCCESS}; background: transparent;"
        )
        top.addWidget(self.lbl_copied)
        top.addStretch(1)

        btn_copy = QPushButton()
        btn_copy.setObjectName("IconBtn")
        btn_copy.setFixedSize(22, 22)
        btn_copy.setIcon(svg_icon("copy", Colors.TEXT_SECONDARY, 12))
        btn_copy.setToolTip("Copiar al portapapeles compartido (listo para Ctrl+V)")
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.clicked.connect(self._trigger_copy)
        top.addWidget(btn_copy)

        btn_note = QPushButton()
        btn_note.setObjectName("IconBtn")
        btn_note.setFixedSize(22, 22)
        btn_note.setIcon(svg_icon("plus", Colors.TEXT_SECONDARY, 12))
        btn_note.setToolTip("Agregar al bloc de notas")
        btn_note.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_note.clicked.connect(lambda: self.append_note_requested.emit(self.full_text))
        top.addWidget(btn_note)

        btn_del = QPushButton()
        btn_del.setObjectName("IconBtn")
        btn_del.setFixedSize(22, 22)
        btn_del.setIcon(svg_icon("close", Colors.TEXT_MUTED, 11))
        btn_del.setToolTip("Quitar del historial")
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.clicked.connect(lambda: self.delete_requested.emit(self.entry_id))
        top.addWidget(btn_del)

        lay.addLayout(top)

        # Compact 3-line preview
        lines = [ln.rstrip() for ln in self.full_text.splitlines()]
        preview_lines = lines[:3]
        preview = "\n".join(preview_lines)
        if len(preview) > 200:
            preview = preview[:197] + "…"
        elif len(lines) > 3:
            preview += "\n…"

        self.lbl_preview = QLabel(preview)
        self.lbl_preview.setObjectName("Mono")
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet(
            f"font-size: 11.5px; color: {Colors.TEXT_PRIMARY}; background: transparent;"
        )
        lay.addWidget(self.lbl_preview)

        self._apply_card_style()

    def _apply_card_style(self) -> None:
        self.setStyleSheet(
            f"_ClipboardItemCard {{ background-color: {Colors.BG_SURFACE}; "
            f"border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: {Colors.RADIUS_CTRL}; }}"
            f"_ClipboardItemCard:hover {{ background-color: {Colors.BG_CARD_HOVER}; "
            f"border-color: {Colors.ACCENT_SOFT_BORDER}; }}"
        )

    def _trigger_copy(self) -> None:
        self.copy_requested.emit(self.full_text)
        self.lbl_copied.setVisible(True)
        QTimer.singleShot(1400, lambda: self.lbl_copied.setVisible(False))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._trigger_copy()
        super().mousePressEvent(event)


class SharedNotesPanel(QFrame):
    """Per-server Shared Notepad + live Copy/Paste Clipboard History side panel."""

    close_requested = Signal()
    clipboard_pushed = Signal(str)
    notes_saved = Signal(str)

    def __init__(self, server_id: str, server_label: str, parent=None) -> None:
        super().__init__(parent)
        self.server_id = server_id
        self.server_label = server_label
        self.notes_store = ServerNotesStore()
        self._history_items: list[dict] = []
        self._filter_query = ""
        self._loading = False

        self.setMinimumWidth(280)
        self.setMaximumWidth(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(7)
        self.lbl_ico = QLabel()
        hdr.addWidget(self.lbl_ico)

        self.lbl_title = QLabel("Bloc compartido")
        hdr.addWidget(self.lbl_title)

        self.lbl_srv = QLabel(server_label)
        self.lbl_srv.setObjectName("Mono")
        hdr.addWidget(self.lbl_srv)
        hdr.addStretch(1)

        self.btn_close = QPushButton()
        self.btn_close.setObjectName("IconBtn")
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.setToolTip("Cerrar bloc compartido")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.close_requested.emit)
        hdr.addWidget(self.btn_close)
        root.addLayout(hdr)

        # Shared Notepad section header
        nh = QHBoxLayout()
        nh.setSpacing(6)
        self.lbl_notes_hdr = QLabel("NOTAS DEL SERVIDOR")
        self.lbl_notes_hdr.setObjectName("SectionLabel")
        nh.addWidget(self.lbl_notes_hdr)

        self.lbl_saved = QLabel("")
        nh.addWidget(self.lbl_saved)
        nh.addStretch(1)

        self.btn_paste_note = QPushButton("Pegar")
        self.btn_paste_note.setObjectName("GhostBtn")
        self.btn_paste_note.setFixedHeight(22)
        self.btn_paste_note.setToolTip("Pegar portapapeles actual en las notas")
        self.btn_paste_note.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste_note.clicked.connect(self._paste_clipboard_into_notes)
        nh.addWidget(self.btn_paste_note)

        self.btn_copy_note = QPushButton("Copiar")
        self.btn_copy_note.setObjectName("GhostBtn")
        self.btn_copy_note.setFixedHeight(22)
        self.btn_copy_note.setToolTip("Copiar notas al portapapeles compartido (Ctrl+V en el servidor)")
        self.btn_copy_note.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_note.clicked.connect(self._copy_notes_to_clipboard)
        nh.addWidget(self.btn_copy_note)
        root.addLayout(nh)

        # Notepad editor
        self.ed_notes = QPlainTextEdit()
        self.ed_notes.setPlaceholderText(
            "Notas compartidas para este servidor...\n"
            "Escribí comandos, rutas, scripts o pegá texto para tenerlo siempre a mano."
        )
        self.ed_notes.setMinimumHeight(145)
        self.ed_notes.textChanged.connect(self._on_notes_edited)
        root.addWidget(self.ed_notes, 2)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(350)
        self._save_timer.timeout.connect(self._flush_notes)

        # Divider
        self._div = QFrame()
        self._div.setFixedHeight(1)
        root.addWidget(self._div)

        # Clipboard history header
        hh = QHBoxLayout()
        hh.setSpacing(6)
        self.lbl_hist_hdr = QLabel("HISTORIAL DE PORTAPAPELES (0)")
        self.lbl_hist_hdr.setObjectName("SectionLabel")
        hh.addWidget(self.lbl_hist_hdr)
        hh.addStretch(1)

        self.btn_clear_hist = QPushButton()
        self.btn_clear_hist.setObjectName("IconBtn")
        self.btn_clear_hist.setFixedSize(22, 22)
        self.btn_clear_hist.setToolTip("Limpiar historial de este servidor")
        self.btn_clear_hist.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_hist.clicked.connect(self._clear_history)
        hh.addWidget(self.btn_clear_hist)
        root.addLayout(hh)

        # Search filter for clipboard history
        self.ed_filter = QLineEdit()
        self.ed_filter.setPlaceholderText("Filtrar copiado / pegado...")
        self.ed_filter.setFixedHeight(26)
        self.ed_filter.setClearButtonEnabled(True)
        self.ed_filter.textChanged.connect(self._on_filter_changed)
        root.addWidget(self.ed_filter)

        # Scrollable list of clipboard history items
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.hist_host = QWidget()
        self.hist_host.setStyleSheet("background: transparent;")
        self.hist_lay = QVBoxLayout(self.hist_host)
        self.hist_lay.setContentsMargins(0, 2, 2, 4)
        self.hist_lay.setSpacing(6)
        self.hist_lay.addStretch(1)
        self.scroll.setWidget(self.hist_host)
        root.addWidget(self.scroll, 3)

        self.lbl_empty_hist = QLabel(
            "Todavía no hay historial para este servidor.\n"
            "Todo lo que copies o pegues durante esta sesión aparecerá acá automáticamente."
        )
        self.lbl_empty_hist.setWordWrap(True)
        self.lbl_empty_hist.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.lbl_empty_hist)

        self.refresh_theme()
        self.reload_from_disk()

    def refresh_theme(self) -> None:
        self.setStyleSheet(
            f"SharedNotesPanel {{ background-color: {Colors.BG_SIDEBAR}; "
            f"border-left: 1px solid {Colors.BORDER}; }}"
        )
        self.lbl_ico.setPixmap(svg_icon("notepad", Colors.ACCENT, 16).pixmap(16, 16))
        self.lbl_title.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {Colors.TEXT_PRIMARY}; background: transparent;"
        )
        self.lbl_srv.setStyleSheet(
            f"font-size: 10.5px; color: {Colors.PILL_TEXT}; background-color: {Colors.ACCENT_SOFT}; "
            f"border: 1px solid {Colors.ACCENT_SOFT_BORDER}; border-radius: 5px; padding: 1px 6px;"
        )
        self.btn_close.setIcon(svg_icon("close", Colors.TEXT_SECONDARY, 12))
        self.btn_clear_hist.setIcon(svg_icon("trash", Colors.TEXT_MUTED, 12))
        self.lbl_saved.setStyleSheet(f"font-size: 10.5px; color: {Colors.SUCCESS}; background: transparent;")
        self._div.setStyleSheet(f"background-color: {Colors.BORDER_SUBTLE};")
        self.ed_notes.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {Colors.BG_CONSOLE}; color: {Colors.TEXT_PRIMARY}; "
            f"border: 1px solid {Colors.BORDER}; border-radius: {Colors.RADIUS_CTRL}; padding: 8px; "
            f'font-family: "SF Mono", "JetBrains Mono", "Cascadia Mono", "Consolas", monospace; font-size: 12px; }}'
            f"QPlainTextEdit:focus {{ border-color: {Colors.ACCENT}; }}"
        )
        self.ed_filter.setStyleSheet(
            f"QLineEdit {{ background-color: {Colors.BG_SURFACE}; color: {Colors.TEXT_PRIMARY}; "
            f"border: 1px solid {Colors.BORDER_SUBTLE}; border-radius: 6px; padding: 0 8px; font-size: 11.5px; }}"
            f"QLineEdit:focus {{ border-color: {Colors.ACCENT}; }}"
        )
        self.lbl_empty_hist.setStyleSheet(
            f"font-size: 11.5px; color: {Colors.TEXT_MUTED}; padding: 14px 8px; background: transparent;"
        )
        self._render_history()

    def reload_from_disk(self) -> None:
        self._loading = True
        try:
            data = self.notes_store.load(self.server_id)
            self.ed_notes.setPlainText(data["notes"])
            self._history_items = list(data["clipboard_history"])
        finally:
            self._loading = False
        self._render_history()

    def record_clipboard_text(self, text: str, source: str = "Compartido") -> bool:
        entry = self.notes_store.add_clipboard_entry(self.server_id, text, source=source)
        if entry is None:
            return False
        data = self.notes_store.load(self.server_id)
        self._history_items = list(data["clipboard_history"])
        self._render_history()
        return True

    def _on_notes_edited(self) -> None:
        if self._loading:
            return
        self.lbl_saved.setText("")
        self._save_timer.start()

    def seed_initial_notes_if_empty(self, fallback_notes: str) -> None:
        if not fallback_notes or not fallback_notes.strip():
            return
        if not self.ed_notes.toPlainText().strip():
            self._loading = True
            try:
                self.ed_notes.setPlainText(fallback_notes)
            finally:
                self._loading = False
            self.notes_store.save_notes(self.server_id, fallback_notes)

    def _flush_notes(self) -> None:
        txt = self.ed_notes.toPlainText()
        self.notes_store.save_notes(self.server_id, txt)
        self.notes_saved.emit(txt)
        self.lbl_saved.setText("Guardado")
        QTimer.singleShot(1600, lambda: self.lbl_saved.setText(""))

    def _copy_notes_to_clipboard(self) -> None:
        txt = self.ed_notes.toPlainText()
        if not txt.strip():
            return
        self._push_to_clipboard(txt)
        self.lbl_saved.setText("¡Copiado!")
        QTimer.singleShot(1400, lambda: self.lbl_saved.setText(""))

    def _paste_clipboard_into_notes(self) -> None:
        cb = QApplication.clipboard()
        txt = cb.text() if cb else ""
        if not txt:
            return
        cur = self.ed_notes.toPlainText()
        if cur and not cur.endswith("\n"):
            cur += "\n"
        self.ed_notes.setPlainText(cur + txt)
        self._flush_notes()

    def _append_to_notes(self, text: str) -> None:
        cur = self.ed_notes.toPlainText()
        if cur and not cur.endswith("\n"):
            cur += "\n"
        self.ed_notes.setPlainText(cur + text)
        self._flush_notes()

    def _push_to_clipboard(self, text: str) -> None:
        self.clipboard_pushed.emit(text)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)

    def _delete_item(self, entry_id: str) -> None:
        self.notes_store.remove_clipboard_entry(self.server_id, entry_id)
        self._history_items = [h for h in self._history_items if h["id"] != entry_id]
        self._render_history()

    def _clear_history(self) -> None:
        self.notes_store.clear_clipboard_history(self.server_id)
        self._history_items = []
        self._render_history()

    def _on_filter_changed(self, text: str) -> None:
        self._filter_query = text.strip().lower()
        self._render_history()

    def _render_history(self) -> None:
        while self.hist_lay.count() > 1:
            item = self.hist_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        q = self._filter_query
        filtered = [
            h for h in self._history_items
            if (not q) or (q in h["text"].lower()) or (q in h.get("source", "").lower())
        ]

        self.lbl_hist_hdr.setText(f"HISTORIAL DE PORTAPAPELES ({len(self._history_items)})")
        has_any = len(filtered) > 0
        self.scroll.setVisible(has_any)
        self.lbl_empty_hist.setVisible(not has_any)
        if not has_any and self._history_items and q:
            self.lbl_empty_hist.setText("No hay coincidencias con el filtro actual.")
        elif not self._history_items:
            self.lbl_empty_hist.setText(
                "Todavía no hay historial para este servidor.\n"
                "Todo lo que copies o pegues durante esta sesión aparecerá acá automáticamente."
            )

        for entry in filtered:
            card = _ClipboardItemCard(entry, self.hist_host)
            card.copy_requested.connect(self._push_to_clipboard)
            card.append_note_requested.connect(self._append_to_notes)
            card.delete_requested.connect(self._delete_item)
            self.hist_lay.insertWidget(self.hist_lay.count() - 1, card)

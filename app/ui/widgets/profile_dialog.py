"""Dialog for exporting and importing encrypted portable Crashing-RDP profiles (.crdp.txt)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.profile_transfer import export_profile_to_file, import_profile_from_file
from app.core.settings import AppSettings
from app.core.storage import ConnectionStore
from app.ui.theme import Colors, build_themed_logo_pixmap, svg_icon


class ProfileTransferDialog(QDialog):
    """Exports/imports encrypted .crdp.txt profiles carrying servers, passwords, notes, layout & alerts."""

    def __init__(self, store: ConnectionStore, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.settings = settings
        self.imported_summary: Optional[dict] = None

        self.setWindowTitle("Exportar / Importar Perfil — Crashing-RDP")
        self.setMinimumSize(540, 420)
        self.resize(580, 460)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(build_themed_logo_pixmap(24))
        hdr.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        lbl_t = QLabel("Portabilidad de Perfil (.crdp.txt)")
        lbl_t.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        lbl_s = QLabel(
            "Llevá servidores, contraseñas, diseño del Panel de Estado, notas y Crashing-Alerts! a otra PC"
        )
        lbl_s.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_MUTED};")
        lbl_s.setWordWrap(True)
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_s)
        hdr.addLayout(title_col, 1)
        root.addLayout(hdr)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_export_tab(), "Exportar perfil")
        self.tabs.addTab(self._build_import_tab(), "Importar perfil")
        root.addWidget(self.tabs, 1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_close = QPushButton("Cerrar")
        btn_close.setFixedHeight(28)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.reject)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def _build_export_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        info = QLabel(
            f"Configuración actual detectada: {len(self.store.all())} servidor(es), tema "
            f"'{self.settings.theme}' y preferencias locales.\n"
            "El archivo de texto generado (.crdp.txt) se cifra con PBKDF2-SHA256 + HMAC usando la contraseña "
            "maestra que definas abajo, de modo que las contraseñas puedan viajar seguras entre equipos."
        )
        info.setWordWrap(True)
        info.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        cl.addWidget(info)

        self.chk_inc_notes = QCheckBox("Incluir notas compartidas e historial de portapapeles")
        self.chk_inc_notes.setChecked(True)
        cl.addWidget(self.chk_inc_notes)

        self.chk_inc_alerts = QCheckBox("Incluir configuración y API key de Crashing-Alerts!")
        self.chk_inc_alerts.setChecked(True)
        cl.addWidget(self.chk_inc_alerts)

        cl.addWidget(QLabel("Contraseña maestra de cifrado (mínimo 4 caracteres):"))
        self.ed_exp_pass = QLineEdit()
        self.ed_exp_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_exp_pass.setPlaceholderText("Ingresá una contraseña maestra para proteger el archivo")
        cl.addWidget(self.ed_exp_pass)

        cl.addWidget(QLabel("Confirmar contraseña maestra:"))
        self.ed_exp_pass2 = QLineEdit()
        self.ed_exp_pass2.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_exp_pass2.setPlaceholderText("Repetí la contraseña maestra")
        cl.addWidget(self.ed_exp_pass2)

        lay.addWidget(card)
        lay.addStretch(1)

        row_btn = QHBoxLayout()
        row_btn.addStretch(1)
        btn_export = QPushButton(" Guardar archivo de perfil (.crdp.txt)")
        btn_export.setObjectName("PrimaryBtn")
        btn_export.setIcon(svg_icon("transfer", Colors.ON_ACCENT, 14))
        btn_export.setFixedHeight(32)
        btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export.clicked.connect(self._on_export)
        row_btn.addWidget(btn_export)
        lay.addLayout(row_btn)
        return w

    def _build_import_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        cl.addWidget(QLabel("Archivo de perfil (.crdp.txt):"))
        frow = QHBoxLayout()
        self.ed_imp_path = QLineEdit()
        self.ed_imp_path.setPlaceholderText("Seleccioná el archivo exportado desde otro Crashing-RDP...")
        frow.addWidget(self.ed_imp_path, 1)
        btn_browse = QPushButton("Examinar...")
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.clicked.connect(self._on_browse_import)
        frow.addWidget(btn_browse)
        cl.addLayout(frow)

        cl.addWidget(QLabel("Contraseña maestra del archivo:"))
        self.ed_imp_pass = QLineEdit()
        self.ed_imp_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_imp_pass.setPlaceholderText("Ingresá la contraseña maestra usada al exportar")
        cl.addWidget(self.ed_imp_pass)

        cl.addWidget(QLabel("Modo de importación:"))
        self.rb_merge = QRadioButton(
            "Combinar con mi configuración actual (agrega/actualiza sin borrar otros servidores locales)"
        )
        self.rb_merge.setChecked(True)
        self.rb_replace = QRadioButton(
            "Reemplazar toda mi configuración actual por la del archivo"
        )
        cl.addWidget(self.rb_merge)
        cl.addWidget(self.rb_replace)

        lay.addWidget(card)
        lay.addStretch(1)

        row_btn = QHBoxLayout()
        row_btn.addStretch(1)
        btn_import = QPushButton(" Importar perfil y aplicar")
        btn_import.setObjectName("PrimaryBtn")
        btn_import.setIcon(svg_icon("transfer", Colors.ON_ACCENT, 14))
        btn_import.setFixedHeight(32)
        btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_import.clicked.connect(self._on_import)
        row_btn.addWidget(btn_import)
        lay.addLayout(row_btn)
        return w

    def _on_browse_import(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar perfil Crashing-RDP",
            str(Path.home()),
            "Perfil Crashing-RDP (*.crdp.txt);;Archivos de texto (*.txt);;Todos (*.*)",
        )
        if path_str:
            self.ed_imp_path.setText(path_str)

    def _on_export(self) -> None:
        p1 = self.ed_exp_pass.text()
        p2 = self.ed_exp_pass2.text()
        if len(p1) < 4:
            QMessageBox.warning(self, "Contraseña inválida", "La contraseña maestra debe tener al menos 4 caracteres.")
            return
        if p1 != p2:
            QMessageBox.warning(self, "No coinciden", "Las contraseñas maestras ingresadas no coinciden.")
            return

        default_name = f"Crashing-RDP-Perfil-{datetime.now().strftime('%Y%m%d')}.crdp.txt"
        dest_str, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar perfil cifrado de Crashing-RDP",
            str(Path.home() / default_name),
            "Perfil Crashing-RDP (*.crdp.txt);;Archivos de texto (*.txt)",
        )
        if not dest_str:
            return
        dest = Path(dest_str)
        if not dest.suffix:
            dest = dest.with_suffix(".crdp.txt")

        try:
            stats = export_profile_to_file(
                dest,
                store=self.store,
                settings=self.settings,
                passphrase=p1,
                include_alerts=self.chk_inc_alerts.isChecked(),
                include_notes=self.chk_inc_notes.isChecked(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Error al exportar", str(exc))
            return

        QMessageBox.information(
            self,
            "Perfil exportado",
            f"Perfil guardado correctamente en:\n{dest}\n\n"
            f"- Servidores (con credenciales cifradas): {stats['connections']}\n"
            f"- Servidores con notas/portapapeles: {stats['notes']}\n"
            f"- Crashing-Alerts!: {'Incluido' if stats['alerts_included'] else 'Omitido'}",
        )
        self.ed_exp_pass.clear()
        self.ed_exp_pass2.clear()

    def _on_import(self) -> None:
        path_txt = self.ed_imp_path.text().strip()
        if not path_txt or not Path(path_txt).is_file():
            QMessageBox.warning(self, "Archivo no encontrado", "Seleccioná un archivo de perfil .crdp.txt válido.")
            return
        pw = self.ed_imp_pass.text()
        if not pw:
            QMessageBox.warning(self, "Falta contraseña", "Ingresá la contraseña maestra para descifrar el perfil.")
            return

        mode = "replace" if self.rb_replace.isChecked() else "merge"
        if mode == "replace":
            ans = QMessageBox.question(
                self,
                "Confirmar reemplazo total",
                "Esto reemplazará todas tus conexiones, notas, tema y alertas actuales.\n¿Deseás continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        try:
            stats = import_profile_from_file(
                Path(path_txt),
                store=self.store,
                settings=self.settings,
                passphrase=pw,
                mode=mode,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Error al importar", str(exc))
            return

        self.imported_summary = stats
        QMessageBox.information(
            self,
            "Perfil importado",
            "Configuración importada y re-cifrada para este equipo correctamente:\n\n"
            f"- Servidores importados: {stats['connections']}\n"
            f"- Notas restauradas: {stats['notes']}\n"
            f"- Crashing-Alerts!: {'Actualizado' if stats['alerts'] else 'Sin cambios'}",
        )
        self.accept()

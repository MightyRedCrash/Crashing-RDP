"""Simple Windows-Remote-Desktop-style connection dialog (Address, User, Password)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from app.core.models import ServerConnection
from app.ui.theme import Colors, svg_icon


class ServerDialog(QDialog):
    """Minimal modal matching Windows Remote Desktop: Address, User, Password."""

    def __init__(
        self,
        existing: Optional[ServerConnection] = None,
        groups: Optional[list[str]] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._existing = existing
        self.setWindowTitle("Editar conexión" if existing else "Nueva conexión remota")
        self.setMinimumWidth(460)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        header = QLabel("Editar conexión" if existing else "Nueva conexión remota")
        header.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        root.addWidget(header)

        subtitle = QLabel(
            "Ingresá el protocolo, la dirección del equipo, tu usuario y tu clave."
        )
        subtitle.setStyleSheet(f"font-size: 12.5px; color: {Colors.TEXT_SECONDARY};")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        # Core fields: Protocol, Address, Username, Password
        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.cb_protocol = QComboBox()
        self.cb_protocol.addItem("RDP (Escritorio Remoto)", "rdp")
        self.cb_protocol.addItem("VNC (RFB)", "vnc")
        self.cb_protocol.currentIndexChanged.connect(self._on_protocol_changed)
        form.addRow("Protocolo:", self.cb_protocol)

        addr_row = QHBoxLayout()
        addr_row.setSpacing(6)
        self.ed_host = QLineEdit()
        self.ed_host.setPlaceholderText("Ej: servidor.empresa.com o 192.168.1.50")
        lbl_port = QLabel("Puerto:")
        lbl_port.setStyleSheet(f"color: {Colors.TEXT_SECONDARY}; font-size: 12px;")
        self.sp_port = QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(3389)
        self.sp_port.setFixedWidth(92)
        self.sp_port.setToolTip(
            "Puerto de conexión (por defecto 3389 para RDP, 5900 para VNC; editable libremente)"
        )
        addr_row.addWidget(self.ed_host, 1)
        addr_row.addWidget(lbl_port)
        addr_row.addWidget(self.sp_port)
        form.addRow("Equipo / Dirección:", addr_row)

        self.ed_user = QLineEdit()
        self.ed_user.setPlaceholderText("Ej: usuario, DOMINIO\\usuario o usuario@dominio")
        form.addRow("Usuario:", self.ed_user)

        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(6)
        self.ed_pass = QLineEdit()
        self.ed_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pass.setPlaceholderText("Dejá vacío si preferís que Windows te la pida")
        self.btn_show_pwd = QPushButton("Mostrar")
        self.btn_show_pwd.setFixedWidth(86)
        self.btn_show_pwd.setCheckable(True)
        self.btn_show_pwd.toggled.connect(self._toggle_pwd_echo)
        pwd_row.addWidget(self.ed_pass, 1)
        pwd_row.addWidget(self.btn_show_pwd)
        form.addRow("Clave:", pwd_row)

        root.addLayout(form)

        # Essential checkboxes
        checks_row = QHBoxLayout()
        checks_row.setSpacing(18)
        self.chk_remember = QCheckBox("Recordar credenciales")
        self.chk_remember.setChecked(True)
        self.chk_fav = QCheckBox("Favorito ★")
        checks_row.addWidget(self.chk_remember)
        checks_row.addWidget(self.chk_fav)
        checks_row.addStretch(1)
        root.addLayout(checks_row)

        # Optional collapsible "More options" (hidden by default to keep it ultra-clean)
        self.btn_more = QPushButton("Opciones adicionales (nombre, grupo, discos) ▸")
        self.btn_more.setObjectName("GhostBtn")
        self.btn_more.setCheckable(True)
        self.btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more.setStyleSheet(
            f"QPushButton {{ text-align: left; color: {Colors.TEXT_MUTED}; font-size: 12px; padding: 4px 2px; border: none; }}"
            f"QPushButton:hover {{ color: {Colors.TEXT_PRIMARY}; }}"
        )
        self.btn_more.toggled.connect(self._toggle_advanced)
        root.addWidget(self.btn_more)

        self.adv_panel = QFrame()
        self.adv_panel.setVisible(False)
        self.adv_panel.setStyleSheet(
            f"QFrame {{ background-color: {Colors.BG_SURFACE}; border: 1px solid {Colors.BORDER}; border-radius: 10px; }}"
        )
        adv_lay = QVBoxLayout(self.adv_panel)
        adv_lay.setContentsMargins(14, 12, 14, 12)
        adv_lay.setSpacing(10)

        adv_form = QFormLayout()
        adv_form.setSpacing(8)
        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("Opcional (por defecto usa la dirección)")
        adv_form.addRow("Nombre visible:", self.ed_name)

        self.cb_group = QComboBox()
        self.cb_group.setEditable(True)
        base_groups = ["General", "Producción", "Desarrollo", "Infraestructura", "Clientes"]
        merged = list(dict.fromkeys(base_groups + (groups or [])))
        self.cb_group.addItems(merged)
        adv_form.addRow("Grupo:", self.cb_group)

        self.cb_monitor = QComboBox()
        self.cb_monitor.addItem("Automático (WMI + WinRM)", "auto")
        self.cb_monitor.addItem("Solo WMI / DCOM", "wmi")
        self.cb_monitor.addItem("Solo WinRM / CIM", "winrm")
        adv_form.addRow("Monitoreo:", self.cb_monitor)
        adv_lay.addLayout(adv_form)

        opts_row = QHBoxLayout()
        opts_row.setSpacing(14)
        self.chk_clipboard = QCheckBox("Portapapeles")
        self.chk_clipboard.setChecked(True)
        self.chk_drives = QCheckBox("Discos locales")
        self.chk_smart_sizing = QCheckBox("Smart Sizing")
        self.chk_smart_sizing.setChecked(True)
        opts_row.addWidget(self.chk_clipboard)
        opts_row.addWidget(self.chk_drives)
        opts_row.addWidget(self.chk_smart_sizing)
        opts_row.addStretch(1)
        adv_lay.addLayout(opts_row)

        root.addWidget(self.adv_panel)

        # Action buttons
        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("  Guardar")
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setIcon(svg_icon("lock", "#FFFFFF", 14))
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._on_accept)

        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        root.addLayout(btns)

        if existing:
            self._populate(existing)
        self._on_protocol_changed()
        self.ed_host.setFocus()

    def _on_protocol_changed(self) -> None:
        is_vnc = str(self.cb_protocol.currentData() or "rdp") == "vnc"
        if is_vnc:
            if self.sp_port.value() == 3389:
                self.sp_port.setValue(5900)
            self.ed_host.setPlaceholderText("Ej: 192.168.1.50 (cambiá el puerto libremente a la derecha)")
            self.ed_user.setPlaceholderText("Opcional (VNC clásico solo requiere clave)")
            self.ed_pass.setPlaceholderText("Clave VNC (dejá vacío si no tiene clave)")
            self.chk_drives.setEnabled(False)
            self.chk_drives.setToolTip("Disponible solo para sesiones RDP")
        else:
            if self.sp_port.value() == 5900:
                self.sp_port.setValue(3389)
            self.ed_host.setPlaceholderText("Ej: servidor.empresa.com o 192.168.1.50")
            self.ed_user.setPlaceholderText("Ej: usuario, DOMINIO\\usuario o usuario@dominio")
            self.ed_pass.setPlaceholderText("Dejá vacío si preferís que Windows te la pida")
            self.chk_drives.setEnabled(True)
            self.chk_drives.setToolTip("")

    def _toggle_pwd_echo(self, checked: bool) -> None:
        self.ed_pass.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.btn_show_pwd.setText("Ocultar" if checked else "Mostrar")

    def _toggle_advanced(self, checked: bool) -> None:
        self.adv_panel.setVisible(checked)
        arrow = "▾" if checked else "▸"
        self.btn_more.setText(f"Opciones adicionales (nombre, grupo, discos) {arrow}")
        self.adjustSize()

    def _populate(self, conn: ServerConnection) -> None:
        proto_idx = self.cb_protocol.findData("vnc" if conn.is_vnc else "rdp")
        if proto_idx >= 0:
            self.cb_protocol.setCurrentIndex(proto_idx)
        default_port = 5900 if conn.is_vnc else 3389
        self.ed_host.setText(conn.host)
        self.sp_port.setValue(int(conn.port or default_port))
        # Preserve legacy split domain\username as single Windows-style user field
        self.ed_user.setText(conn.full_username)
        self.ed_pass.setText(conn.password)
        self.chk_remember.setChecked(conn.remember_credentials)
        self.chk_fav.setChecked(conn.is_favorite)
        if conn.name and conn.name != conn.host:
            self.ed_name.setText(conn.name)
        self.cb_group.setCurrentText(conn.group or "General")
        self.chk_smart_sizing.setChecked(conn.smart_sizing)
        self.chk_clipboard.setChecked(conn.redirect_clipboard)
        self.chk_drives.setChecked(conn.redirect_drives)
        idx = self.cb_monitor.findData(conn.monitor_method)
        if idx >= 0:
            self.cb_monitor.setCurrentIndex(idx)

    def _on_accept(self) -> None:
        if not self.ed_host.text().strip():
            QMessageBox.warning(self, "Campo requerido", "Ingresá la dirección del equipo o IP.")
            self.ed_host.setFocus()
            return
        self.accept()

    @staticmethod
    def _parse_host_port(raw: str, default_port: int = 3389) -> tuple[str, int]:
        text = raw.strip()
        # Allow host:port (ignore IPv6 multi-colon)
        if text.count(":") == 1:
            host_part, port_part = text.rsplit(":", 1)
            if port_part.isdigit():
                p = int(port_part)
                if 1 <= p <= 65535:
                    return host_part.strip(), p
        return text, default_port

    def build_connection(self) -> ServerConnection:
        protocol = str(self.cb_protocol.currentData() or "rdp")
        selected_port = int(self.sp_port.value())
        host, port = self._parse_host_port(self.ed_host.text(), selected_port)
        name = self.ed_name.text().strip() or host
        base = self._existing if self._existing else ServerConnection()
        return ServerConnection(
            id=base.id,
            name=name,
            protocol=protocol,
            host=host,
            port=port,
            username=self.ed_user.text().strip(),
            password=self.ed_pass.text(),
            domain="",  # Windows Remote Desktop takes user or DOMAIN\user or user@domain directly
            remember_credentials=self.chk_remember.isChecked(),
            is_favorite=self.chk_fav.isChecked(),
            is_pinned_monitor=base.is_pinned_monitor,
            group=self.cb_group.currentText().strip() or "General",
            notes=base.notes,
            smart_sizing=self.chk_smart_sizing.isChecked(),
            color_depth=32,
            redirect_clipboard=self.chk_clipboard.isChecked(),
            redirect_drives=self.chk_drives.isChecked(),
            monitor_method=str(self.cb_monitor.currentData() or "auto"),
            last_connected=base.last_connected,
            thumbnail_file=base.thumbnail_file,
            created_at=base.created_at,
        )

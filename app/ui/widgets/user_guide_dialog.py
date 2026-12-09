"""Integrated User Guide, Security & Perks viewer accessible from the top TitleBar (F1)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from app.ui.theme import Colors, build_themed_logo_pixmap, svg_icon


_GUIDE_SECTIONS: list[tuple[str, str, str]] = [
    (
        "1. Inicio rápido y uso",
        "grid",
        """
<h2>Bienvenido a Crashing-RDP 2.5.7</h2>
<p><b>Crashing-RDP</b> es un gestor portable de escritorio remoto (RDP), monitoreo sin agente y diagnóstico de red para equipos y servidores Windows.</p>

<h3>Primeros pasos</h3>
<ul>
  <li><b>Agregar servidor:</b> tocá <b>+ Nueva</b> en la barra superior (o <code>Ctrl+N</code>), completá <i>Nombre/Alias</i>, <i>Host o IP</i>, puerto (por defecto <code>3389</code>), grupo y credenciales opcionales.</li>
  <li><b>Renombrar alias:</b> podés cambiar el nombre visible de cualquier conexión sin alterar su IP/host real desde el menú <code>⋮</code> de la tarjeta, clic derecho en <i>Favoritos</i> de la barra lateral o menú <code>⋮</code> dentro de una pestaña RDP (<b>Renombrar alias...</b>).</li>
  <li><b>Organización y búsqueda:</b> usá la barra de búsqueda superior (<code>Ctrl+F</code> en Inicio) para filtrar por alias, IP, usuario, grupo o notas. Marcá con ★ tus servidores frecuentes para tenerlos siempre en la barra lateral.</li>
  <li><b>Portabilidad total:</b> toda tu configuración se guarda en la carpeta <code>data/</code> al lado de <code>Crashing-RDP.exe</code> (sin instalaciones ni cambios en el registro).</li>
</ul>
""",
    ),
    (
        "2. Conexión RDP y controles",
        "monitor",
        """
<h2>Sesiones RDP embebidas y controles avanzados</h2>
<p>Al hacer clic en <b>Conectar</b>, cada servidor se abre en su propia pestaña integrada dentro de Crashing-RDP usando el motor nativo <code>RdpHost.exe</code> (WinForms AxHost sobre <code>mstscax.dll</code>) con escalado DPI Per-Monitor V2 y resolución dinámica.</p>

<h3>Tecla Windows y atajos inteligentes (Local vs Remoto)</h3>
<ul>
  <li><b>Clic dentro del escritorio remoto:</b> el indicador superior pasa a <b>Remoto</b>. Las teclas especiales (<code>Win</code>, <code>Win+R</code>, <code>Win+E</code>, <code>Win+D</code>, <code>Alt+Tab</code>, <code>Ctrl+Shift+Esc</code>) se envían directamente al servidor conectado. Al tocar la tecla <b>Windows</b> se abre el menú Inicio del servidor remoto.</li>
  <li><b>Clic fuera del escritorio remoto:</b> el indicador vuelve a <b>Local</b> y todos los atajos vuelven instantáneamente a tu PC.</li>
  <li>También podés alternar manualmente haciendo clic en el botón <b>Local / Remoto</b> o lanzar el Menú Inicio remoto desde el menú <code>⋮</code>.</li>
</ul>

<h3>Botón Anti-inactividad (Zz tachado)</h3>
<ul>
  <li>En la barra de cada pestaña RDP encontrás el ícono <b>Zz tachado</b>.</li>
  <li>Al activarlo (se resalta en verde), cada <b>45 segundos</b> envía un micro-movimiento silencioso de <b>1 píxel</b> dentro de la sesión remota cuando no estás escribiendo ni moviendo el cursor en ese servidor.</li>
  <li><b>Sin interferencias:</b> no hace clic, no escribe, no roba foco y no mueve tu mouse físico local; solo reinicia el contador de inactividad de Windows Server / RDS mientras la pestaña siga abierta.</li>
</ul>

<h3>Barra superior de sesión</h3>
<ul>
  <li><b>Cámara:</b> captura una miniatura actualizada del escritorio remoto para la tarjeta de Inicio.</li>
  <li><b>Bloc compartido:</b> abre/cierra el bloc de notas e historial de portapapeles exclusivo de ese servidor.</li>
  <li><b>Reconectar:</b> reinicia la sesión al instante (el cierre anterior ocurre en segundo plano sin congelar la app).</li>
  <li><b>Menú ⋮:</b> Ping, Puertos, Monitor, Menú Inicio remoto, Ajustar resolución, Pantalla completa, Renombrar alias, Cambiar credenciales, Abrir en <code>mstsc.exe</code> externo y Desconectar.</li>
</ul>
""",
    ),
    (
        "3. Bloc compartido y portapapeles",
        "notepad",
        """
<h2>Bloc de notas compartido e historial de portapapeles</h2>
<p>Cada servidor dispone de su propio espacio lateral acoplado (ubicado entre los botones de <b>Capturar miniatura</b> y <b>Reconectar</b>).</p>
<ul>
  <li><b>Notas por servidor:</b> guardá comandos, rutas, puertos internos o procedimientos del servidor. Se guarda automáticamente al escribir y queda sincronizado con el buscador global.</li>
  <li><b>Historial de portapapeles:</b> registra lo que copiás y pegás mientras trabajás en esa pestaña (hasta 60 entradas recientes por servidor) para reutilizar comandos o textos con un clic.</li>
  <li><b>Búsqueda rápida:</b> presioná <code>Ctrl+F</code> estando en una pestaña RDP para abrir y filtrar directamente el historial de ese servidor.</li>
  <li><b>Limpieza automática:</b> al eliminar un servidor de Crashing-RDP, su archivo cifrado de notas e historial también se elimina de disco.</li>
</ul>
""",
    ),
    (
        "4. Panel de Estado y Monitor",
        "layout",
        """
<h2>Monitoreo sin agente y Panel de Estado</h2>
<p>Crashing-RDP monitorea <b>CPU, RAM, Discos lógicos, Red entrante/saliente (↓ RX / ↑ TX)</b> y la <b>hora actual real de cada servidor</b> sin instalar ningún agente en el destino.</p>

<h3>Reloj en vivo y distribución libre</h3>
<ul>
  <li><b>Hora actual por servidor:</b> cada recuadro muestra una insignia con el reloj propio del sistema operativo del servidor (obtenido de <code>Win32_OperatingSystem.LocalDateTime</code>), útil para detectar desfases horarios o servidores en otras zonas.</li>
  <li><b>Redimensionar y reordenar:</b> arrastrá la esquina inferior derecha de cualquier recuadro para agrandarlo (al estirarlo verticalmente revela CPU y detalle de discos) o arrastralo desde su barra superior para cambiarlo de lugar.</li>
  <li><b>Botón Reacomodar:</b> restaura tamaños y orden manuales en un clic, organizando todos los servidores fijados en columnas responsivas uniformes adaptadas al ancho de tu ventana.</li>
  <li><b>Frecuencia de refresco:</b> por defecto cada <b>2s</b>; pasá el cursor o hacé clic sobre el selector <code>2s</code> para elegir <code>1s</code>, <code>2s</code> o <code>5s</code> (o pausar el refresco automático).</li>
</ul>

<h3>Protocolos remotos soportados</h3>
<p>Para servidores remotos intenta automáticamente en cascada:</p>
<ol>
  <li><b>WMI / DCOM endurecido</b> (<code>PktPrivacy</code> compatible con KB5004442 y autoridad <code>ntlmdomain:</code>).</li>
  <li><b>PowerShell CIM / DCOM</b>.</li>
  <li><b>WinRM HTTP (5985)</b> y <b>WinRM HTTPS (5986)</b>.</li>
</ol>
<p><i>Tip para PCs fuera de dominio (Workgroup):</i> si WMI está bloqueado por firewall y necesitás usar WinRM, ejecutá una sola vez en PowerShell como Administrador:</p>
<pre>En tu PC:       Set-Item WSMan:\\localhost\\Client\\TrustedHosts -Value "*" -Force
En el servidor: Enable-PSRemoting -Force</pre>
""",
    ),
    (
        "5. Diagnóstico de red",
        "activity",
        """
<h2>Ping ICMP nativo y Escáner de Puertos TCP</h2>
<h3>Prueba de Ping</h3>
<ul>
  <li>Usa la API nativa de Windows (<code>iphlpapi.dll / IcmpSendEcho</code>) sin abrir ventanas de consola.</li>
  <li>Muestra gráfica de latencia en vivo, último RTT, promedio/mínimo/máximo, porcentaje de pérdida de paquetes y <b>Jitter</b> (estabilidad del enlace).</li>
  <li>Soporta modo continuo o ráfagas configurables (4, 10, 25, 100 paquetes) e intervalo personalizable.</li>
</ul>

<h3>Escáner de Puertos</h3>
<ul>
  <li>Escaneo paralelo de alta velocidad que informa tanto puertos <b>abiertos</b> como <b>cerrados</b>, servicio detectado, latencia y banner TCP.</li>
  <li>Incluye presets listos (<i>Windows &amp; RDP</i>, <i>Top 35 Comunes</i>, <i>Web &amp; APIs</i>, <i>Bases de Datos</i>) y rangos manuales (ej: <code>22, 80, 443, 3389, 8000-8020</code>).</li>
</ul>

<h3>Búsqueda de Archivos (Discos Locales y Externos)</h3>
<ul>
  <li>Elegí cualquier servidor en el menú <b>Búsqueda</b>, filtrá por todos los discos, solo locales, solo externos/red o una unidad puntual (<code>C:\\</code>, <code>D:\\</code>, etc.) y buscá por nombre o comodín (ej: <code>*.pdf</code>, <code>factura</code>).</li>
  <li>Usá el botón de la derecha (<b>Ruta: Local (C:\\)</b> / <b>Ruta: Remota (C$)</b>) para intercalar en vivo cómo se muestran las rutas y copiarlas tanto en formato local (<code>C:\\...</code>) como remoto administrativo (<code>\\\\servidor\\C$\\...</code>).</li>
</ul>
""",
    ),
    (
        "6. Seguridad y privacidad",
        "lock",
        """
<h2>Seguridad, cifrado y manejo de credenciales</h2>
<ul>
  <li><b>Cifrado Windows DPAPI (CurrentUser):</b> todas las contraseñas en <code>data/connections.json</code> y el contenido sensible de <code>data/notes/&lt;id&gt;.json</code> (notas e historial de portapapeles) se cifran con <code>CryptProtectData</code> atado a tu cuenta de Windows.</li>
  <li><b>Protección al mover archivos:</b> si alguien copia tu carpeta <code>data/</code> a otra PC u otro usuario de Windows, las claves y notas cifradas <b>no pueden descifrarse</b>; deberás reingresar la clave una sola vez en el nuevo equipo.</li>
  <li><b>Credenciales opcionales:</b> podés destildar <i>Recordar credenciales</i> para pedir usuario y clave en cada conexión sin guardarlos en disco.</li>
  <li><b>WMI endurecido (KB5004442):</b> todas las consultas WMI/DCOM fuerzan <code>AuthenticationLevel = 6 (PktPrivacy)</code> con cifrado de paquetes en tránsito.</li>
  <li><b>Cero telemetría:</b> Crashing-RDP no envía datos a servidores externos ni requiere cuenta en la nube; todo el tráfico va únicamente entre tu PC y tus servidores.</li>
  <li><b>Escritura atómica y tolerancia a fallos:</b> los archivos JSON se guardan mediante reemplazo atómico (<code>.tmp → .json</code>) y la app se recupera automáticamente si un archivo sufre un corte de energía.</li>
</ul>
""",
    ),
    (
        "7. Perks, temas y atajos",
        "zap",
        """
<h2>Perks, personalización y arquitectura</h2>
<h3>Temas visuales, estilos y colores de énfasis</h3>
<ul>
  <li><b>6 temas en el desplegable:</b> <b>Default</b>, <b>Valves</b> (estilos <i>Aperture</i> y <i>Black Mesa</i>), <b>Retro</b> (consola), <b>2007</b> (estilos translúcidos <i>Aero</i> y <i>Dark OBC</i>), <b>Vape VI</b> (synthwave neón) y <b>Frost Throne</b> (Warcraft III: The Frozen Throne con animación de nieve inferior en el HUD).</li>
  <li><b>5 colores de énfasis:</b> <i>Azul original</i>, <i>Verde</i>, <i>Rojo</i>, <i>Amarillo</i> y <b>Magenta</b> disponibles al usar el tema <b>Default</b>.</li>
  <li><b>Logo e ícono adaptables:</b> el logotipo de la barra superior, la tipografía del título y el ícono de ventana/barra de tareas cambian automáticamente según tu tema y color de énfasis elegido.</li>
</ul>

<h3>Arquitectura anticongelamiento</h3>
<ul>
  <li>Todos los hilos de monitoreo, ping y escaneo de puertos usan retiro asíncrono sin bloqueo: cambiar de servidor, detener pruebas o cerrar pestañas responde en <b>menos de 10 ms</b> incluso si un servidor remoto no responde o está detrás de un firewall.</li>
</ul>

<h3>Atajos de teclado</h3>
<ul>
  <li><code>Ctrl+N</code> — Nueva conexión RDP</li>
  <li><code>Ctrl+F</code> — Buscar servidores (en Inicio) o buscar en Bloc/Portapapeles (en pestaña RDP)</li>
  <li><code>Ctrl+B</code> — Desplegar / contraer barra lateral</li>
  <li><code>Esc</code> — Salir de la vista detallada del Panel de Estado</li>
  <li><code>F1</code> — Abrir esta Guía de Usuario</li>
</ul>
""",
    ),
]


class UserGuideDialog(QDialog):
    """Theme-aware integrated User Guide with section navigation and instant search."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Guía de Usuario — Crashing-RDP 2.5.7")
        self.setMinimumSize(820, 560)
        self.resize(900, 620)
        self.setModal(False)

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
        lbl_t = QLabel("Guía de Usuario · Crashing-RDP 2.5.7")
        lbl_t.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        lbl_s = QLabel("Forma de uso, conexiones RDP, seguridad DPAPI, monitoreo y perks")
        lbl_s.setStyleSheet(f"font-size: 11.5px; color: {Colors.TEXT_SECONDARY};")
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_s)
        hdr.addLayout(title_col, 1)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Filtrar tema o palabra clave...")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setFixedWidth(230)
        self.ed_search.setFixedHeight(28)
        self.ed_search.textChanged.connect(self._on_search)
        hdr.addWidget(self.ed_search)
        root.addLayout(hdr)

        # Body: left TOC + right rich browser
        body = QHBoxLayout()
        body.setSpacing(12)

        self.toc = QListWidget()
        self.toc.setFixedWidth(230)
        self.toc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toc.setStyleSheet(
            f"QListWidget {{ background-color: {Colors.BG_SURFACE}; border: 1px solid {Colors.BORDER}; "
            f"border-radius: {Colors.RADIUS_CTRL}; padding: 6px; outline: none; }}"
            f"QListWidget::item {{ padding: 8px 10px; border-radius: 6px; color: {Colors.TEXT_SECONDARY}; }}"
            f"QListWidget::item:selected {{ background-color: {Colors.ACCENT_SOFT}; "
            f"color: {Colors.TEXT_PRIMARY}; font-weight: 600; border: 1px solid {Colors.ACCENT_SOFT_BORDER}; }}"
            f"QListWidget::item:hover {{ background-color: {Colors.BG_HOVER}; color: {Colors.TEXT_PRIMARY}; }}"
        )
        for title, icon_name, _html in _GUIDE_SECTIONS:
            it = QListWidgetItem(svg_icon(icon_name, Colors.CYAN, 14), title)
            self.toc.addItem(it)
        self.toc.currentRowChanged.connect(self._render_section)
        body.addWidget(self.toc)

        frame = QFrame()
        frame.setObjectName("MetricCard")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(14, 12, 14, 12)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet(
            f"QTextBrowser {{ background: transparent; border: none; color: {Colors.TEXT_PRIMARY}; "
            f"font-family: {Colors.FONT_FAMILY}; font-size: 13px; }}"
        )
        fl.addWidget(self.browser)
        body.addWidget(frame, 1)
        root.addLayout(body, 1)

        # Footer
        foot = QHBoxLayout()
        lbl_ver = QLabel("Crashing-RDP Versión 2.5.7 · Portable · Sin telemetría · Cifrado DPAPI")
        lbl_ver.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_MUTED};")
        foot.addWidget(lbl_ver, 1)

        btn_close = QPushButton("Cerrar")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.setFixedHeight(28)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.close)
        foot.addWidget(btn_close)
        root.addLayout(foot)

        self.toc.setCurrentRow(0)

    def _styled_html(self, inner_html: str) -> str:
        return f"""
        <html><head><style>
          body {{ color: {Colors.TEXT_PRIMARY}; font-family: {Colors.FONT_FAMILY}; line-height: 1.5; }}
          h2 {{ color: {Colors.ACCENT_BORDER}; font-size: 17px; margin-top: 2px; margin-bottom: 8px; }}
          h3 {{ color: {Colors.CYAN}; font-size: 13.5px; margin-top: 14px; margin-bottom: 6px; }}
          p, li {{ color: {Colors.TEXT_PRIMARY}; font-size: 12.8px; margin-bottom: 5px; }}
          ul, ol {{ margin-left: 16px; }}
          code {{
              background-color: {Colors.BG_ELEVATED};
              color: {Colors.PILL_TEXT};
              padding: 1px 5px;
              border-radius: 4px;
              font-family: Consolas, monospace;
              font-size: 12px;
          }}
          pre {{
              background-color: {Colors.BG_CONSOLE};
              color: {Colors.CYAN};
              padding: 10px 12px;
              border: 1px solid {Colors.BORDER};
              border-radius: 6px;
              font-family: Consolas, monospace;
              font-size: 11.5px;
          }}
        </style></head><body>{inner_html}</body></html>
        """

    def _render_section(self, row: int) -> None:
        if 0 <= row < len(_GUIDE_SECTIONS):
            self.browser.setHtml(self._styled_html(_GUIDE_SECTIONS[row][2]))

    def _on_search(self, text: str) -> None:
        q = text.strip().lower()
        if not q:
            for i in range(self.toc.count()):
                self.toc.item(i).setHidden(False)
            self._render_section(max(0, self.toc.currentRow()))
            return

        matches: list[str] = []
        for idx, (title, _ico, html) in enumerate(_GUIDE_SECTIONS):
            hit = q in title.lower() or q in html.lower()
            self.toc.item(idx).setHidden(not hit)
            if hit:
                matches.append(html)

        if matches:
            self.browser.setHtml(self._styled_html("<hr/>".join(matches)))
        else:
            self.browser.setHtml(
                self._styled_html(
                    f"<h2>Sin resultados</h2><p>No se encontraron coincidencias para <code>{text}</code>.</p>"
                )
            )

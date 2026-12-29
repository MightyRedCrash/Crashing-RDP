"""Integrated User Guide, Security, File Search, Perks & Info viewer accessible from TitleBar (F1)."""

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

from app.core.version import APP_LAST_MODIFIED, APP_VERSION
from app.ui.theme import Colors, build_themed_logo_pixmap, svg_icon


_GUIDE_SECTIONS: list[tuple[str, str, str]] = [
    (
        "1. Inicio rápido y uso",
        "grid",
        f"""
<h2>Bienvenido a Crashing-RDP {APP_VERSION}</h2>
<p><b>Crashing-RDP</b> es un gestor portable de escritorio remoto (<b>RDP</b> y <b>VNC / RFB</b>), monitoreo sin agente y diagnóstico de red para equipos y servidores Windows.</p>

<h3>Primeros pasos</h3>
<ul>
  <li><b>Agregar servidor:</b> tocá <b>+ Nueva</b> en la barra superior (o <code>Ctrl+N</code>), completá <i>Nombre/Alias</i>, <i>Protocolo</i> (<b>RDP</b> puerto <code>3389</code> o <b>VNC</b> puerto <code>5900</code>), <i>Host o IP</i>, grupo y credenciales opcionales.</li>
  <li><b>Renombrar alias:</b> podés cambiar el nombre visible de cualquier conexión sin alterar su IP/host real desde el menú <code>⋮</code> de la tarjeta, clic derecho en <i>Favoritos</i> de la barra lateral o menú <code>⋮</code> dentro de una pestaña RDP/VNC (<b>Renombrar alias...</b>).</li>
  <li><b>Organización y búsqueda:</b> usá la barra de búsqueda superior (<code>Ctrl+F</code> en Inicio) para filtrar por alias, IP, usuario, grupo o notas. Marcá con ★ tus servidores frecuentes para tenerlos siempre en la barra lateral.</li>
  <li><b>Exportar / Importar Perfil (<code>.crdp.txt</code>):</b> usá el botón de intercambio en la barra superior para llevar tu configuración completa (servidores, contraseñas, notas, diseño del Panel de Estado y Crashing-Alerts!) a otra PC en un archivo de texto cifrado con contraseña maestra, eligiendo modo <i>Combinar</i> o <i>Reemplazar</i> al importar.</li>
  <li><b>Portabilidad total:</b> toda tu configuración se guarda en la carpeta <code>data/</code> al lado de <code>Crashing-RDP.exe</code> (sin instalaciones ni cambios en el registro).</li>
</ul>
""",
    ),
    (
        "2. Conexiones RDP / VNC y controles",
        "monitor",
        """
<h2>Sesiones RDP embebidas y controles avanzados</h2>
<p>Al hacer clic en <b>Conectar</b>, cada servidor se abre en su propia pestaña integrada dentro de Crashing-RDP usando el motor nativo <code>RdpHost.exe</code> (WinForms AxHost sobre <code>mstscax.dll</code>) con escalado DPI Per-Monitor V2 y resolución dinámica.</p>

<h3>Pestañas arrastrables y grupos colapsables (estilo Chrome)</h3>
<ul>
  <li><b>Reordenar:</b> arrastrá cualquier pestaña RDP/VNC hacia la izquierda o derecha de otra para ordenarla a gusto (la pestaña <b>Inicio</b> queda siempre fija al principio).</li>
  <li><b>Agrupar:</b> soltá una pestaña sobre el <b>centro</b> de otra pestaña (o sobre una etiqueta de grupo existente) para crear o ampliar un <b>grupo con color</b>. También podés usar clic derecho sobre la pestaña → <i>Agregar a nuevo grupo...</i> / <i>Agregar al grupo</i>.</li>
  <li><b>Minimizar / Expandir grupos:</b> hacé clic en la etiqueta de color del grupo para contraer o expandir sus pestañas manteniendo vivas las sesiones conectadas; doble clic para renombrar; clic derecho para renombrar, cambiar color, desagrupar o cerrar todo el grupo; arrastrá la etiqueta para mover el grupo completo.</li>
</ul>

<h3>Drag &amp; Drop de archivos a sesiones RDP</h3>
<ul>
  <li><b>Guiño visual al arrastrar:</b> arrastrá cualquier archivo o carpeta desde tu PC directamente sobre la pestaña o ventana remota; aparece un overlay translúcido con borde punteado celeste (<b>Soltá aquí para transferir...</b>) y se resalta la barra superior de la sesión.</li>
  <li><b>Barra de progreso en vivo:</b> al soltar, se muestra el porcentaje, archivo actual, velocidad (<code>MB/s</code>) y botón <b>Cancelar</b> por encima del escritorio remoto (se oculta automáticamente tras <code>4.5 s</code> al completar).</li>
  <li><b>Motor híbrido SMB + Portapapeles RDP:</b> copia directamente al Escritorio remoto vía <b>SMB</b> (<code>\\\\servidor\\C$</code>) con renombrado automático sin sobrescribir (<code>doc.pdf</code> → <code>doc (1).pdf</code>). Si el puerto <code>445</code> está bloqueado, utiliza automáticamente el portapapeles RDP (<code>Ctrl+V</code>).</li>
</ul>

<h3>Conexiones VNC (RFB) integradas</h3>
<ul>
  <li><b>Cómo agregar:</b> en <b>+ Nueva</b> (<code>Ctrl+N</code>), seleccioná el protocolo <b>VNC</b> (puerto predeterminado <code>5900</code>). Se identifica con la insignia <b>VNC</b> en la tarjeta y el prefijo <code>[VNC]</code> en la pestaña.</li>
  <li><b>Funciones incluidas:</b> ajuste de pantalla (<i>Smart Sizing</i>), envío de <code>Ctrl+Alt+Del</code>, portapapeles sincronizado, miniatura, bloc de notas compartido y transmisión asíncrona con coalescencia de mouse pensada para VPNs lentas sin trabar la interfaz.</li>
</ul>

<h3>Tecla Windows y atajos inteligentes (Local vs Remoto)</h3>
<ul>
  <li><b>Clic dentro del escritorio remoto:</b> el indicador superior pasa a <b>Remoto</b>. Las teclas especiales (<code>Win</code>, <code>Win+R</code>, <code>Win+E</code>, <code>Win+D</code>, <code>Alt+Tab</code>, <code>Ctrl+Shift+Esc</code>) se envían directamente al servidor conectado. Al tocar la tecla <b>Windows</b> se abre el menú Inicio del servidor remoto.</li>
  <li><b>Clic fuera del escritorio remoto:</b> el indicador vuelve a <b>Local</b> y todos los atajos vuelven instantáneamente a tu PC.</li>
  <li>También podés alternar manualmente haciendo clic en el botón <b>Local / Remoto</b> o lanzar el Menú Inicio remoto desde el menú <code>⋮</code>.</li>
</ul>

<h3>Botón Anti-inactividad (Zz tachado) y Suspender conexión RDP al minimizar</h3>
<ul>
  <li><b>Anti-inactividad (Zz tachado):</b> en la barra de cada pestaña RDP; al activarlo (verde), cada <b>45 segundos</b> envía un micro-movimiento silencioso de <b>1 píxel</b> dentro de la sesión remota cuando no estás operando activamente esa ventana. No hace clic, no escribe, no roba foco y no mueve tu mouse físico local; solo reinicia el contador de inactividad de Windows Server / RDS mientras la pestaña siga abierta.</li>
  <li><b>Conexión RDP sin interrupciones al minimizar (por defecto):</b> al minimizar Crashing-RDP a la barra de tareas, las conexiones RDP abiertas siguen activas sin interrupciones (con <i>Keep-Alive</i> nativo cada 30s).</li>
  <li><b>Botón opcional Suspender conexión RDP al minimizar:</b> ubicado justo al lado de <b>Zz tachado</b> (desactivado por defecto). Al activarlo (ámbar), suspende únicamente la conexión RDP local al minimizar la ventana para ahorrar ancho de banda o recursos gráficos, sin suspender jamás el equipo remoto.</li>
</ul>

<h3>Barra superior de sesión</h3>
<ul>
  <li><b>Ctrl+Alt+Supr:</b> envía la secuencia segura <code>Ctrl+Alt+Supr</code> (<code>Ctrl+Alt+Del</code>) directamente al servidor conectado sin sacar la sesión del modo <b>Remoto</b> (mediante scan codes nativos formato RDCMan en <code>IMsRdpClientNonScriptable::SendKeys</code>).</li>
  <li><b>Enviar mensaje a usuarios:</b> abre el diálogo con desplegable clickeable de usuarios conectados (o <i>Todos los usuarios</i> / <i>Escribir usuario manualmente...</i>) para enviar avisos emergentes con título y mensaje personalizado estilo Administrador de tareas, además del botón <b>Abrir en servidor (TaskMgr)</b>.</li>
  <li><b>Cámara:</b> captura una miniatura actualizada del escritorio remoto para la tarjeta de Inicio.</li>
  <li><b>Bloc compartido:</b> abre/cierra el bloc de notas e historial de portapapeles exclusivo de ese servidor.</li>
  <li><b>Reconectar:</b> reinicia la sesión al instante (el cierre anterior ocurre en segundo plano sin congelar la app).</li>
  <li><b>Menú ⋮:</b> Ping, Puertos, Monitor, Menú Inicio remoto, Ajustar resolución, Pantalla completa, Renombrar alias, Cambiar credenciales, Abrir en <code>mstsc.exe</code> externo y Desconectar.</li>
</ul>

<h3>Chequeo de Windows Update desde Conexiones</h3>
<ul>
  <li>Cada tarjeta de servidor incluye a la derecha un botón de actualización (<i>tooltip</i>: <b>Chequear Windows Update</b>) y una leyenda estilo consola debajo indicando si <b>tiene actualizaciones pendientes</b>, <b>requiere reinicio</b> o está al día, sin abrir sesión RDP.</li>
  <li>Al iniciar Crashing-RDP se realiza un chequeo automático de todas las conexiones disponibles, y en la parte superior disponés del botón <b>Chequear Updates</b> para volver a consultar todas las tarjetas visibles en pantalla.</li>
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

<h3>Reloj en vivo, distribución libre y memoria entre sesiones</h3>
<ul>
  <li><b>Hora actual por servidor:</b> cada recuadro muestra una insignia con el reloj propio del sistema operativo del servidor (obtenido de <code>Win32_OperatingSystem.LocalDateTime</code>), útil para detectar desfases horarios o servidores en otras zonas.</li>
  <li><b>Redimensionar y reordenar:</b> arrastrá la esquina inferior derecha de cualquier recuadro para agrandarlo (al estirarlo verticalmente revela CPU y detalle de discos) o arrastralo desde su barra superior para cambiarlo de lugar.</li>
  <li><b>Memoria persistente entre sesiones:</b> al cerrar y volver a abrir Crashing-RDP, conserva automáticamente las dimensiones exactas y el orden en que dejaste alineados todos los servidores, junto con el tamaño/posición/estado maximizado de la ventana y si la barra lateral estaba expandida o contraída.</li>
  <li><b>Botón Reacomodar:</b> restaura tamaños y orden manuales en un clic, organizando todos los servidores fijados en columnas responsivas uniformes adaptadas al ancho de tu ventana.</li>
  <li><b>Frecuencia de refresco:</b> por defecto cada <b>2s</b>; pasá el cursor o hacé clic sobre el selector <code>2s</code> para elegir <code>1s</code>, <code>2s</code> o <code>5s</code> (o pausar el refresco automático).</li>
  <li><b>Procesos en ejecución y consumo real:</b> debajo de discos se muestra la tabla en vivo <b>PROCESOS EN EJECUCIÓN</b> (por ejemplo <code>EXCEL.EXE</code>, <code>Dynamics.exe</code>, <code>sqlservr.exe</code>) con columnas redimensionables (<i>Proceso</i>, <i>PID</i>, <i>CPU %</i>, <i>RAM MB</i>, <i>Usuario</i>), filtro instantáneo y ordenamiento numérico real. Funciona tanto en PC local (<code>psutil</code>) como en servidores remotos Windows 2012–2025 vía WMI/WinRM, refrescándose cada <code>6 s</code> sin frenar los gráficos.</li>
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
  <li><b>Resolución DNS en vivo:</b> resuelve en segundo plano IP directa y nombre DNS inverso (PTR), mostrando una insignia <code>DNS: &lt;fqdn&gt; (&lt;ip&gt;)</code> además de registrarlo en consola.</li>
  <li><b>Modo Paralelo (2–3 servidores):</b> alterná con el botón <b>Paralelo (2-3)</b> para monitorear 2 o 3 destinos en simultáneo (cada panel con su propio DNS, KPIs, gráfica y consola), con controles <i>Iniciar todos</i> / <i>Detener todos</i> y adaptación automática a vertical en ventanas angostas.</li>
  <li>Muestra gráfica de latencia en vivo, último RTT, promedio/mínimo/máximo, porcentaje de pérdida de paquetes y <b>Jitter</b> (estabilidad del enlace).</li>
  <li>Soporta modo continuo o ráfagas configurables (4, 10, 25, 100 paquetes) e intervalo personalizable.</li>
</ul>

<h3>Escáner de Puertos y Comparador Multi-Servidor</h3>
<ul>
  <li>Escaneo paralelo de alta velocidad que informa tanto puertos <b>abiertos</b> como <b>cerrados</b>, servicio detectado, latencia y banner TCP.</li>
  <li>Incluye presets listos (<i>Windows &amp; RDP</i>, <i>Top 35 Comunes</i>, <i>Web &amp; APIs</i>, <i>Bases de Datos</i>) y rangos manuales (ej: <code>22, 80, 443, 3389, 5985-5986</code>).</li>
  <li><b>Comparar servidores (2–3):</b> botón superior para enfrentar dos o tres servidores lado a lado con pestañas <b>Todos</b>, <b>Abiertos</b>, <b>Cerrados</b> y <b>Diferencias</b> (resalta en ámbar los puertos donde los servidores no coinciden).</li>
  <li><b>Puertos de monitoreo destacados:</b> remarca siempre con estrella cian (<code>★</code>) los puertos utilizados por Crashing-RDP para monitorear recursos (<code>135</code> WMI/RPC, <code>5985</code> WinRM HTTP y <code>5986</code> WinRM HTTPS).</li>
</ul>
""",
    ),
    (
        "6. Búsqueda de archivos",
        "search",
        """
<h2>Búsqueda de archivos en discos locales y externos</h2>
<p>El módulo <b>Búsqueda</b> permite localizar archivos, documentos y carpetas (por ejemplo <code>*.pdf</code>, <code>*.txt</code>, <code>factura</code>) tanto en tu equipo local como en servidores Windows remotos a través de sus discos locales y externos (<code>C:\\</code>, <code>D:\\</code>, <code>E:\\</code>, etc.).</p>

<h3>Alcance de discos y orden inteligente de escaneo</h3>
<ul>
  <li><b>Filtro de unidades:</b> elegí escanear <i>Todos los discos</i>, <i>Solo discos locales</i>, <i>Solo externos / red</i> o una unidad puntual (<code>C:\\</code>, <code>D:\\</code>, etc.).</li>
  <li><b>Orden priorizado por perfil:</b> para encontrar archivos de trabajo al instante, la búsqueda arranca primero por el perfil de la sesión conectada (<code>C:\\Users\\&lt;usuario&gt;</code> — <i>Desktop/Escritorio</i>, <i>Documents/Documentos</i> y <i>Downloads/Descargas</i> primero), sigue por los perfiles <code>Administrator</code> / <code>Administrador</code>, continúa con el resto de carpetas dentro de <code>Users</code>, y finalmente recorre el resto de <code>C:\\</code> y los discos externos (<code>D:\\</code>, <code>E:\\</code>...).</li>
  <li><b>Transportes automáticos:</b> usa <b>WinRM</b> en servidor cuando está disponible o recursos administrativos <b>SMB</b> paralelos (<code>\\\\servidor\\C$</code>, <code>D$</code>...) con tus credenciales guardadas. Saltea <code>Windows</code> y <code>AppData</code> por defecto para máxima velocidad (opcional si se tilda).</li>
</ul>

<h3>Visualización de rutas, copia, filtros y orden</h3>
<ul>
  <li><b>Selector de vista superior:</b> alterná arriba entre ver la tabla en formato <b>Ruta Remota (<code>\\\\servidor\\C$\\...</code>)</b> o <b>Ruta Normal (<code>C:\\...</code>)</b>. Al seleccionar un servidor remoto se muestra automáticamente el indicador de conexión remota.</li>
  <li><b>Elección al copiar:</b> al querer copiar una coincidencia podés elegir si querés copiar la dirección en formato <b>Local (<code>C:\\...</code>)</b> o en formato <b>Remoto (<code>\\\\servidor\\C$\\...</code>)</b>, copiar solo la carpeta contenedora o abrirla directamente en el Explorador de Windows.</li>
  <li><b>Grilla adaptable, filtros y ordenamiento:</b> arrastrá y ensanchá las columnas para visualizar rutas completas sin recortes, filtrá los resultados en vivo y ordená por fecha de modificación, nombre o tamaño.</li>
</ul>
""",
    ),
    (
        "7. Crashing-POWER",
        "terminal",
        """
<h2>Crashing-POWER — Consola integrada PowerShell y CMD</h2>
<p>Ubicada en <b>HERRAMIENTAS</b> directamente arriba de <b>Crashing-Alerts!</b>, <b>Crashing-POWER</b> te permite trabajar con <b>PowerShell</b> y <b>CMD</b> directamente dentro de Crashing-RDP sin abrir ventanas externas.</p>

<h3>Multi-shell auto-detectado y resaltado de sintaxis en vivo</h3>
<ul>
  <li><b>Detección automática de motores:</b> alterná en caliente entre <b>Windows PowerShell 5.1</b>, <b>PowerShell 7+ (<code>pwsh</code>)</b> (si está instalado) y <b>CMD (Símbolo del sistema)</b>.</li>
  <li><b>Identificación visual inmediata:</b> cada shell tiene su propio color de pantalla y badge superior — <b>PS 5.1</b> en azul marino oscuro (<code>#05162E</code>), <b>PS 7+</b> en azul noche (<code>#07101F</code>) y <b>CMD</b> en negro clásico (<code>#0C0C0C</code>).</li>
  <li><b>Coloreado estilo PSReadLine:</b> mientras escribís resalta comandos y cmdlets reconocibles (<code>ping</code>, <code>ipconfig</code>, <code>Get-Process</code>, <code>Select-Object</code>, etc.) en amarillo, parámetros (<code>-Name</code>, <code>/all</code>) en gris, strings en cian, variables y palabras clave en verde, operadores en lavanda y números/IPs en ámbar.</li>
</ul>

<h3>Escritura directa, equipo remoto, UAC y accesos rápidos</h3>
<ul>
  <li><b>Experiencia de consola real:</b> escribí directamente al lado del prompt con historial <code>↑</code>/<code>↓</code>, <code>Esc</code> (limpia la línea), <code>Home</code>, <code>Tab</code> (autocompletado de rutas e historial), <code>Ctrl+C</code> (copiar si hay selección o reiniciar si no), <code>Ctrl+L</code> / <code>cls</code> y protección para no borrar el prompt.</li>
  <li><b>Equipo local o servidor conectado:</b> el selector superior muestra <i>Equipo local (esta PC)</i>, los servidores actualmente conectados (<code>● Conectado</code>) y los guardados. En servidores remotos abre una sesión persistente <b>WinRM (<code>New-PSSession</code>)</b> protegiendo tus credenciales (archivos temporales autoeliminables, nunca expuestas en CLI ni logs).</li>
  <li><b>Interruptor Admin (UAC):</b> activalo para reiniciar la consola integrada con privilegios de Administrador mediante un puente local autenticado (sin ventanas externas visibles).</li>
  <li><b>Menú Accesos rápidos:</b> se adapta automáticamente al shell activo (cmdlets de PowerShell en PS vs. <code>tasklist</code>, <code>sc query</code>, <code>systeminfo</code> y <code>netstat</code> en CMD).</li>
</ul>
""",
    ),
    (
        "8. Crashing-Alerts!",
        "alert_excl",
        """
<h2>Crashing-Alerts! — Alertas WhatsApp y Resúmenes Programados</h2>
<p>Integrado dentro de <b>HERRAMIENTAS</b> (debajo de <b>Crashing-POWER</b>) con el ícono de admiración <code>!</code> rojo <code>#FF1E2D</code> dentro de un recuadro redondeado, <b>Crashing-Alerts!</b> vigila en paralelo los servidores seleccionados (o este equipo local) y envía avisos automáticos a tu <b>WhatsApp</b>.</p>

<h3>Alertas por picos sostenidos (&gt;5 segundos)</h3>
<ul>
  <li><b>Umbrales configurables:</b> definí porcentajes independientes para <b>Procesador/CPU</b> y <b>Memoria RAM</b>, duración mínima sostenida (por defecto <code>5 s</code>), intervalo de muestreo (<code>1s</code>/<code>2s</code>), <i>cooldown</i> anti-spam y aviso de recuperación.</li>
  <li><b>Porcentaje real medido:</b> cada mensaje comienza con <code>Mensaje automático enviado por Crashing Alerts!</code> e informa qué servidor superó qué recurso junto al <b>porcentaje real actual medido</b> (combinando CPU + RAM en un único mensaje cuando ambos picos coinciden).</li>
  <li><b>Monitoreo continuo:</b> sigue vigilando incluso mientras trabajás en pestañas RDP o minimizás Crashing-RDP.</li>
  <li><b>Pasarelas y seguridad:</b> soporta <b>CallMeBot</b> (validando confirmación real de encolado/envío), <b>WhatsApp Cloud API (Meta)</b> y <b>Webhook JSON</b>, con claves/tokens cifrados en disco vía <b>Windows DPAPI</b>.</li>
  <li><b>Múltiples líneas de destino (<code>+ Agregar línea</code>):</b> podés cargar líneas adicionales de WhatsApp (por ejemplo tu jefe o guardia) para recibir alertas y resúmenes en paralelo. Cada línea se configura por separado, tiene su propio botón <b>Probar</b> y guarda su API key cifrada con Windows DPAPI.</li>
</ul>

<h3>Resúmenes programados (ej. lunes con promedios del fin de semana)</h3>
<ul>
  <li><b>Días y horario a elección:</b> activá <i>Resumen programado</i>, elegí uno o varios días de envío (por defecto <b>Lunes 09:00</b>) y probalo en cualquier momento con <b>Enviar resumen ahora</b>.</li>
  <li><b>Períodos disponibles:</b> <i>Fin de semana (Sáb y Dom)</i>, <i>Últimas 24 horas</i>, <i>Últimas 48 horas</i>, <i>Últimos 7 días</i>, <i>Semana laboral (Lun a Vie)</i> o <i>Días específicos (últimos 7 días)</i>, calculando promedios y máximos desde el historial local <code>metrics_history.db</code>.</li>
</ul>
""",
    ),
    (
        "9. Seguridad y privacidad",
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
        "10. Perks, temas y atajos",
        "zap",
        """
<h2>Perks, personalización y arquitectura</h2>
<h3>Temas visuales, estilos y colores de énfasis</h3>
<ul>
  <li><b>6 temas en el desplegable:</b> <b>Default</b>, <b>Valves</b> (estilos <i>Aperture</i> y <i>Black Mesa</i>), <b>Retro</b> (consola), <b>2007</b> (estilos translúcidos <i>Aero</i> y <i>Dark OBC</i>), <b>Vape VI</b> (synthwave neón) y <b>Frost Throne</b> (Warcraft III: The Frozen Throne con bordes cristalinos congelados y nieve acumulada inferior estilo Antigravity).</li>
  <li><b>5 colores de énfasis:</b> <i>Azul original</i>, <i>Verde</i>, <i>Rojo</i>, <i>Amarillo</i> y <b>Magenta</b> disponibles al usar el tema <b>Default</b>.</li>
  <li><b>Logo e ícono en barra de tareas sincronizados (Windows 11):</b> el logotipo superior, la tipografía del título y el ícono multi-resolución (<code>BMP+PNG</code>) de la ventana, barra de tareas y accesos fijados (<code>IPropertyStore</code>) cambian automáticamente al tema elegido.</li>
  <li><b>Herramienta integrada Crashing-Alerts! + módulo Crashing-Search:</b> alertas y resúmenes programados por WhatsApp integrados directamente bajo <code>HERRAMIENTAS</code> (ícono <code>!</code> rojo) más búsqueda rápida en disco compartiendo credenciales DPAPI.</li>
</ul>

<h3>Arquitectura anticongelamiento</h3>
<ul>
  <li>Todos los hilos de monitoreo, ping, búsqueda y escaneo de puertos usan retiro asíncrono sin bloqueo: cambiar de servidor, detener pruebas o cerrar pestañas responde en <b>menos de 10 ms</b> incluso si un servidor remoto no responde o está detrás de un firewall.</li>
</ul>

<h3>Actualizaciones, idioma y cliente RDP predeterminado</h3>
<ul>
  <li><b>Auto-actualización desde GitHub (<code>Reiniciar para actualizar →</code> / <code>Restart to Update →</code>):</b> al iniciar, consulta GitHub Releases en segundo plano; si hay una versión nueva, muestra la píldora en la barra superior sin interrumpir tu trabajo. Al aceptarla, el actualizador oculto en <b>PowerShell UTF-8</b> descarga el ZIP oficial, reemplaza <code>Crashing-RDP.exe</code> y <code>_internal/</code> conservando intacta la carpeta <code>data/</code>, relanza la app y muestra un resumen clasificado (<b>Correcciones de bugs</b>, <b>Nuevas funciones / Features</b> y <b>Nuevos contenidos</b>).</li>
  <li><b>Idioma Español / English con autodetección:</b> en el primer inicio detecta automáticamente el idioma del sistema operativo (<b>Español</b> si el SO está en español; <b>Inglés</b> en inglés u otros idiomas) y permite cambiar en vivo desde <i>Menú de Sistema → Idioma / Language</i>.</li>
  <li><b>Aplicación RDP predeterminada de Windows (<code>.rdp</code> y <code>rdp://</code>):</b> desde <i>Menú de Sistema → Establecer como aplicación RDP predeterminada</i> podés asociar Crashing-RDP (previa confirmación y solicitud UAC) para que archivos <code>.rdp</code> y enlaces <code>rdp://</code> se abran directamente en una pestaña del gestor.</li>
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
    (
        "11. Info",
        "info",
        f"""
<h2>Información de la versión</h2>
<ul>
  <li><b>Aplicación:</b> Crashing-RDP</li>
  <li><b>Desarrollado por:</b> Crashing Games</li>
  <li><b>Versión actual:</b> <code>{APP_VERSION}</code></li>
  <li><b>Última fecha de modificación:</b> <code>{APP_LAST_MODIFIED}</code></li>
  <li><b>Arquitectura:</b> Portable para Windows · PySide6 + motor nativo <code>RdpHost.exe</code> + Cifrado Windows DPAPI</li>
  <li><b>Política de documentación:</b> cada nueva mejora o funcionalidad incorporada a Crashing-RDP suma su propio apartado en esta Guía de Usuario junto con la actualización de versión y fecha.</li>
</ul>

<h3>Novedades recientes ({APP_VERSION} · {APP_LAST_MODIFIED})</h3>
<ul>
  <li><b>Optimización integral de rendimiento y código (2.6.6):</b> vistas secundarias <i>lazy</i> (−74.7% de widgets al iniciar y cambio de tema <b>2.47×</b> más rápido), cliente VNC con buffer de <code>64 KB</code> y decodificación CPIXEL/ZRLE vectorizada (<b>~50×</b> más rápida), caché de miniaturas e ícono de app, poda de reglas QSS muertas, caché de <code>is_local_host()</code>, mejoras de consola en <b>Crashing-POWER</b> (<code>maximumBlockCount=1500</code>, caché de formatos) y tabla de <b>Monitor</b>, liberación COM segura y corrección de leak de <code>QTimer</code> en <b>Crashing-Alerts!</b>.</li>
  <li><b>Logo tipográfico personalizado en barra superior:</b> nuevo wordmark vectorial SVG HiDPI 2× con geometría chamfered/rounded (<code>build_wordmark_svg</code> / <code>build_wordmark_pixmap</code>) que se adapta automáticamente a todos los temas y colores de énfasis, junto a un badge compacto de versión.</li>
  <li><b>Panel de Estado → Expandir abre el Monitor completo:</b> al expandir un servidor fijado (o <b>PC local</b>), navega directo al <b>Monitor</b> de ese equipo con sus gráficas y tabla de <b>procesos en ejecución</b> en vivo.</li>
  <li><b>Selector libre de puerto en conexiones VNC/RDP:</b> campo numérico <b>Puerto</b> (<code>1–65535</code>) en el diálogo de conexión para usar cualquier puerto no estándar en VNC o RDP (con auto-ajuste <code>3389 ↔ 5900</code> sin pisar puertos personalizados).</li>
  <li><b>Enviar mensaje a usuarios RDP:</b> nuevo botón único en la barra superior de cada pestaña RDP para enviar mensajes emergentes con título personalizado a uno o todos los usuarios conectados (desplegable clickeable de sesiones activas, opción manual y acceso directo <i>Abrir en servidor (TaskMgr)</i>). Prioriza <b>WMI PktPrivacy</b> para cargar rápido sin esperar timeouts de WTS, con respaldo WTS+IPC$, WinRM y <code>msg.exe</code>.</li>
  <li><b>Atajo <code>Ctrl+Alt+Supr</code> y mejoras de teclado remoto:</b> botón directo en la barra superior con scan codes nativos formato RDCMan (<code>PackScanCode</code>, <code>Delete = 0x153</code>) en <code>IMsRdpClientNonScriptable::SendKeys</code> y guarda de foco de la barra de sesión (<code>IsPointInsideSessionToolbar</code>) para que hacer clic en sus controles no saque la sesión de <b>Remoto</b> a <b>Local</b>.</li>
  <li><b>Crashing-POWER integrado (PowerShell 5.1, PowerShell 7+ y CMD):</b> nueva consola interactiva directa dentro de Crashing-RDP con autodetección de motores, diferenciación visual inmediata (<code>#05162E</code> PS 5.1, <code>#07101F</code> PS 7+, <code>#0C0C0C</code> CMD), resaltado de sintaxis en vivo estilo PSReadLine, historial <code>↑</code>/<code>↓</code>, <code>Tab</code>/<code>Esc</code>/<code>Ctrl+C</code>/<code>Ctrl+L</code>, selector <b>Equipo local</b> vs. servidores conectados (WinRM persistente), interruptor <b>Admin (UAC)</b> y menú <b>Accesos rápidos</b> adaptado a cada shell.</li>
  <li><b>Monitor de Recursos con procesos en vivo:</b> nueva tabla <b>PROCESOS EN EJECUCIÓN</b> (<i>Proceso</i>, <i>PID</i>, <i>CPU %</i>, <i>RAM MB</i>, <i>Usuario</i>) con filtro instantáneo y ordenamiento numérico real para detectar consumos de Excel, Great Plains/Dynamics, SQL, etc., en local (<code>psutil</code>) o Windows Server 2012–2025 (WMI/WinRM).</li>
  <li><b>Ping con resolución DNS y modo Paralelo (2–3 servidores):</b> muestra el nombre DNS/PTR e IP con la que responde cada host y permite monitorear hasta 3 servidores en paralelo en la misma ventana con adaptación responsive.</li>
  <li><b>Sidebar e ícono de Crashing-Alerts! pulidos:</b> <b>Crashing-POWER</b> ubicado arriba de <b>Crashing-Alerts!</b> e ícono <code>!</code> rojo <code>#FF1E2D</code> centrado dentro de un recuadro con bordes redondeados.</li>
  <li><b>Búsqueda de archivos documentada y priorizada:</b> escaneo en discos locales/externos empezando por el perfil de la sesión conectada (<code>Users\\&lt;usuario&gt;</code>) y <code>Administrator</code>, con vista intercalable y copia a elección entre ruta normal (<code>C:\\</code>) y remota (<code>C$</code>).</li>
  <li><b>Memoria de alineación en Panel de Estado:</b> guarda y restaura entre sesiones las dimensiones y orden exacto de cada servidor fijado, tamaño/estado de ventana y barra lateral.</li>
  <li><b>Sincronización de ícono en Windows 11:</b> actualización automática del ícono según tema tanto en la ventana abierta como en accesos anclados en la barra de tareas y Escritorio.</li>
  <li><b>Crashing-Alerts! integrado en HERRAMIENTAS:</b> acceso directo desde la barra izquierda con ícono de signo de admiración <code>!</code> rojo, alertas por WhatsApp con porcentaje real medido, programación de resúmenes (como los lunes con promedios de CPU/RAM del fin de semana) y soporte de <b>múltiples líneas de destino</b> (<code>+ Agregar línea</code> para avisar simultáneamente a más de un teléfono/jefe con prueba individual).</li>
  <li><b>Frost Throne renovado:</b> bordes y esquinas cristalinas congeladas en toda la ventana junto a nevada reactiva y nieve acumulada en todo el borde inferior.</li>
  <li><b>Comparador de puertos y respuesta ágil:</b> comparación simultánea de 2 o 3 servidores en Puertos con pestaña <b>Diferencias</b> y puertos de monitoreo (<code>135</code>, <code>5985</code>, <code>5986</code>) siempre remarcados; diseño <i>responsive</i> en toda la app y cambio de pestañas RDP sin bloqueos.</li>
  <li><b>Chequeo de Windows Update en Conexiones:</b> botón individual y lote superior con leyenda de consola por servidor más verificación automática al iniciar la app sin abrir sesiones RDP.</li>
  <li><b>Exportar / Importar Perfil (<code>.crdp.txt</code>):</b> botón en la barra superior para generar o restaurar un archivo de texto cifrado con contraseña maestra (servidores, contraseñas, notas, diseño y Crashing-Alerts!) compatible entre Windows 10/11, Linux y macOS.</li>
  <li><b>Actualizaciones en barra superior (<code>Reiniciar para actualizar →</code> / <code>Restart to Update →</code>):</b> al iniciar consulta GitHub Releases en segundo plano y, si existe una nueva versión, muestra un botón tipo píldora en la barra superior para descargar y reemplazar el ejecutable conservando <code>data/</code>. Al reiniciar ya actualizado, detalla automáticamente si trajo <b>Correcciones de bugs</b>, <b>Nuevas funciones / Features</b> o <b>Nuevos contenidos</b>.</li>
  <li><b>Idioma bilingüe (Español / English) con autodetección:</b> al iniciarse por primera vez detecta el idioma del sistema operativo (<b>Español</b> si el SO está en español; <b>Inglés</b> en inglés u otros idiomas) y podés cambiarlo en cualquier momento desde <i>Menú de Sistema → Idioma / Language</i>.</li>
  <li><b>Aplicación RDP predeterminada de Windows (<code>.rdp</code> y <code>rdp://</code>):</b> desde el menú superior de sistema podés asociar Crashing-RDP como cliente predeterminado (con solicitud de permisos UAC) para abrir archivos <code>.rdp</code> y enlaces <code>rdp://</code> directamente en una pestaña.</li>
  <li><b>Tecla Windows nativa (<code>KeyboardHookMode = 1</code>):</b> corregido el enrutamiento nativo de <code>mstscax.dll</code> para que tocar la tecla <b>Windows</b> o el botón Inicio dentro del servidor abra siempre el menú Inicio remoto (con respaldo automático vía <code>SendRemoteAction</code> / <code>Ctrl+Esc</code> en el menú manual).</li>
  <li><b>Pestañas arrastrables y grupos colapsables estilo Chrome:</b> arrastrá cualquier pestaña RDP hacia adelante o atrás para reordenarla, o soltala sobre el centro de otra pestaña para unirlas en un <b>grupo con color</b>. Hacé clic en la etiqueta del grupo para minimizar/expandir sus pestañas (con contador), arrastrá el grupo entero o hacé clic derecho para renombrarlo, cambiar su color, desagruparlo o cerrar sus pestañas.</li>
  <li><b>Drag &amp; Drop de archivos a sesiones RDP:</b> arrastrá archivos o carpetas desde tu PC directamente hacia la ventana remota. Se muestra un guiño visual translúcido con borde punteado celeste y, al soltar, aparece una barra de progreso en vivo con velocidad (<code>MB/s</code>) y cancelación. Transfiere al Escritorio remoto vía <b>SMB</b> (renombrando sin sobrescribir) y si el puerto <code>445</code> está cerrado usa automáticamente el portapapeles RDP (<code>Ctrl+V</code>).</li>
  <li><b>Cierre automático por Sign Off, continuidad al minimizar y estabilidad:</b> al minimizar Crashing-RDP las conexiones RDP siguen activas sin interrupciones por defecto (con opción <b>Suspender conexión RDP al minimizar</b> junto a <i>Zz tachado</i>), al cerrar sesión (Sign Off) dentro de Windows Server se cierra automáticamente la pestaña RDP, y el cambio de herramientas o restauración desde minimizado funciona sin congelamientos.</li>
</ul>
""",
    ),
]


class UserGuideDialog(QDialog):
    """Theme-aware integrated User Guide with section navigation and instant search."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Guía de Usuario — Crashing-RDP {APP_VERSION}")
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
        lbl_t = QLabel(f"Guía de Usuario · Crashing-RDP {APP_VERSION}")
        lbl_t.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        lbl_s = QLabel("Forma de uso, conexiones RDP, búsqueda de archivos, seguridad DPAPI, monitoreo y perks")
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
        lbl_ver = QLabel(
            f"Crashing-RDP Versión {APP_VERSION} · Desarrollado por Crashing Games · Última modificación: {APP_LAST_MODIFIED} · Portable · Cifrado DPAPI"
        )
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

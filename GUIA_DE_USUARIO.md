# Guía de Usuario — Crashing-RDP Versión 2.6.6

**Crashing-RDP** es una herramienta portable de administración de escritorios remotos (**RDP** y **VNC / RFB**), monitoreo sin agente y diagnóstico de red para equipos y servidores Windows.

---

## 1. Inicio rápido y forma de uso
- **Ejecución portable**: descomprimí y ejecutá `Crashing-RDP.exe`. No requiere Python ni instalación. Toda la configuración se guarda en la carpeta `data/` al lado del ejecutable.
- **Agregar conexiones**: hacé clic en **+ Nueva** (`Ctrl+N`), ingresá el **Alias/Nombre**, **Host o IP**, puerto (`3389`), grupo y credenciales opcionales.
- **Renombrar alias**: podés cambiar el nombre visual de cualquier servidor sin modificar su IP/host real desde:
  - El menú `⋮` de su tarjeta en Inicio → **Renombrar alias...**
  - Clic derecho en un servidor de **Favoritos** en la barra lateral → **Renombrar alias...**
  - El menú `⋮` dentro de una pestaña RDP abierta → **Renombrar alias...**
- **Favoritos y búsqueda**: marcá con ★ los servidores frecuentes para acceder desde la barra lateral; usá `Ctrl+F` en Inicio para filtrar por alias, IP, usuario, grupo o notas.

---

## 2. Conexión RDP / VNC y controles avanzados
Cada conexión se abre en una pestaña integrada mediante el contenedor nativo `RdpHost.exe` (WinForms AxHost sobre `mstscax.dll`) con DPI Per-Monitor V2 y ajuste automático de resolución.

### Pestañas arrastrables y grupos colapsables (estilo Chrome)
- **Reordenar**: arrastrá cualquier pestaña RDP a la izquierda o derecha de otra para ordenarla a gusto (la pestaña **Inicio** queda fijada siempre primera).
- **Agrupar**: soltá una pestaña sobre el **centro** de otra pestaña RDP (o sobre una etiqueta de grupo existente) para crear o ampliar un **grupo con color**. También podés usar clic derecho sobre una pestaña → *Agregar a nuevo grupo...* / *Agregar al grupo*.
- **Minimizar / Expandir grupos**: hacé clic en la etiqueta de color del grupo para contraer o expandir sus pestañas manteniendo vivas las sesiones conectadas; doble clic para renombrar; clic derecho para renombrar, cambiar color, desagrupar o cerrar todo el grupo; arrastrá la etiqueta para mover el grupo entero.

### Drag & Drop de archivos a sesiones RDP
- **Guiño visual al arrastrar**: arrastrá cualquier archivo o carpeta desde tu PC directamente sobre la pestaña o la ventana remota; aparece un overlay translúcido con borde punteado celeste (**`⬇ Soltá aquí para transferir N archivo(s) a <servidor>`**) y se resalta la barra superior de la sesión.
- **Barra de progreso en vivo**: al soltar los archivos, aparece una barra superior (encima del área remota para que nunca quede tapada) mostrando el porcentaje, archivo actual, velocidad (`MB/s`) y botón **Cancelar** (se oculta automáticamente tras `4.5 s` al finalizar).
- **Motor híbrido SMB + Portapapeles RDP**: copia primero de forma directa al Escritorio remoto vía **SMB** (`\\servidor\C$\Users\<usuario>\Desktop`, `Administrator\Desktop` o `C:\Crashing-RDP-Transfers`) con renombrado automático no destructivo (`doc.pdf` → `doc (1).pdf`). Si el puerto `445` está bloqueado y el portapapeles está habilitado, envía automáticamente el listado por **portapapeles RDP (`Ctrl+V`)**.

### Conexiones VNC (RFB) integradas
- **Cómo crear una conexión VNC**: al agregar o editar un servidor (`+ Nueva` / `Ctrl+N`), elegí el protocolo **VNC** y ajustá libremente el selector **Puerto** (`1–65535`; por defecto `5900`, también compatible con formato `IP:puerto`). Las tarjetas muestran la insignia **VNC** y las pestañas se abren con el prefijo **`[VNC]`**.
- **Controles incluidos**: ajuste automático de pantalla (*Smart Sizing*), envío de `Ctrl+Alt+Del`, sincronización de portapapeles, captura de miniatura, bloc de notas compartido y reconexión rápida.
- **Optimizado para VPNs lentas**: transmisión asíncrona en segundo plano con coalescencia de movimientos del mouse, *keep-alive* TCP y cierre limpio sin bloquear la interfaz ni el listado de conexiones.

### Tecla Windows y atajos inteligentes (Local vs Remoto)
- **Enrutamiento nativo (`KeyboardHookMode = 1`)**: al hacer clic dentro del escritorio remoto, `mstscax.dll` enruta de forma nativa la tecla **Windows**, `Win+R`, `Win+E`, `Win+D`, `Alt+Tab` y `Ctrl+Shift+Esc` directamente al servidor conectado, abriendo el Menú Inicio remoto sin trabas.
- **Clic fuera del escritorio remoto**: el indicador vuelve a **Local** y todos los atajos regresan inmediatamente a tu computadora.

### Botón Anti-inactividad (`Zz` tachado) y Suspender conexión RDP al minimizar
- **Anti-inactividad (`Zz` tachado)**: ubicado en la barra superior de cada pestaña RDP. Al activarlo (icono resaltado en verde), envía cada **45 segundos** un micro-movimiento silencioso de **1 píxel** dentro de la sesión remota cuando no estás operando activamente esa ventana. No hace clic, no escribe, no roba foco y no mueve el mouse físico de tu PC local, evitando el cierre por inactividad de Windows Server / RDS mientras la pestaña siga abierta.
- **Conexiones activas al minimizar (por defecto)**: al minimizar Crashing-RDP a la barra de tareas, las conexiones RDP abiertas siguen activas sin interrupciones (con *Keep-Alive* RDP cada 30s).
- **Suspender conexión RDP al minimizar (opcional)**: botón ubicado justo al lado de `Zz` tachado. Viene desactivado por defecto; podés activarlo (icono en ámbar) por pestaña si querés pausar únicamente la conexión RDP local al minimizar (nunca suspende el equipo remoto) por estabilidad de red o ahorro de recursos.

### Controles de la barra de sesión
1. **Local / Remoto**: indicador y selector manual del destino de teclas especiales.
2. **Ctrl+Alt+Supr**: envía la secuencia segura `Ctrl+Alt+Supr` (`Ctrl+Alt+Del`) directamente al servidor conectado sin sacar la sesión del modo **Remoto** (mediante scan codes nativos `IMsRdpClientNonScriptable::SendKeys` formato RDCMan).
3. **Zz tachado**: activa/desactiva el modo anti-inactividad para esa conexión.
4. **Suspender conexión RDP al minimizar**: activa/desactiva la suspensión local de la conexión RDP al minimizar la aplicación (sin afectar al equipo remoto).
5. **Enviar mensaje a usuarios**: abre un diálogo con desplegable clickeable de usuarios conectados en el servidor (o **Todos los usuarios** / **Escribir manualmente...**) para enviar avisos emergentes con título y mensaje personalizado estilo Administrador de tareas, además de acceso directo **Abrir en servidor (TaskMgr)**. Usa cascada rápida **WMI `PktPrivacy` primero** → WTS+IPC$ → WinRM → `msg.exe`.
6. **Capturar miniatura**: guarda una vista previa actualizada para la tarjeta de Inicio.
7. **Bloc de notas compartido**: abre el panel lateral de notas e historial de portapapeles de ese servidor.
8. **Reconectar**: reinicia la sesión al instante sin bloquear la interfaz.
9. **Menú `⋮`**: Ping, Puertos, Monitor, Menú Inicio remoto, Ajustar resolución, Pantalla completa, Renombrar alias, Cambiar credenciales, Abrir en `mstsc.exe` externo y Desconectar.

### Chequeo de Windows Update en Conexiones (sin abrir RDP)
- Cada tarjeta de servidor tiene un botón a la derecha (*Chequear Windows Update*) y una leyenda tipo consola debajo que informa si **tiene actualizaciones pendientes**, **requiere reinicio** o está al día (vía WMI `StdRegProv` + WinRM WUA offline).
- Al iniciar **Crashing-RDP** ejecuta automáticamente el chequeo de todas las conexiones guardadas, y cuenta con el botón superior **Chequear Updates** para consultar todas las tarjetas visibles en pantalla.

---

## 3. Bloc de notas compartido e historial de portapapeles
- Cada servidor tiene su propio bloc de notas e historial de portapapeles (hasta 60 entradas recientes), accesible desde el botón entre **Capturar miniatura** y **Reconectar**.
- Las notas se guardan automáticamente y se integran con la búsqueda global.
- Presioná `Ctrl+F` dentro de una pestaña RDP para filtrar rápidamente el historial de portapapeles de ese servidor.
- Al borrar un servidor, sus notas e historial se eliminan automáticamente del disco.

---

## 4. Panel de Estado y Monitoreo sin agente
Monitorea **CPU, RAM, Discos lógicos, Red entrante/saliente (`↓ RX / ↑ TX`)** y la **hora actual real de cada servidor** sin instalar agentes.

- **Reloj por servidor**: cada tarjeta muestra una insignia con la hora actual del sistema operativo remoto (`Win32_OperatingSystem.LocalDateTime`) y corrige el cálculo de `Uptime` entre zonas horarias distintas.
- **Expandir directo al Monitor**: al tocar el ícono de expandir (o hacer doble clic en la tarjeta de un servidor fijado o **PC local**), abre automáticamente la vista **Monitor** de ese equipo con sus gráficas en tiempo real y la tabla de **procesos en ejecución**.
- **Redimensionar y reordenar**: arrastrá la esquina inferior derecha de un recuadro para cambiar su tamaño (al estirarlo verticalmente muestra CPU y detalle de discos) o arrastralo desde su barra superior para moverlo a cualquier posición.
- **Memoria persistente entre sesiones**: al cerrar y volver a abrir Crashing-RDP, conserva automáticamente las dimensiones exactas y el orden en que dejaste alineados todos los servidores, junto con el tamaño, posición y estado maximizado de la ventana y el estado de la barra lateral.
- **Botón Reacomodar**: limpia tamaños y orden manuales en un clic, acomodando todos los servidores fijados en una grilla responsiva uniforme.
- **Frecuencia configurable**: refresco por defecto cada `2s`, ajustable en vivo a `1s`, `2s` o `5s`.
- **Protocolos remotos (en cascada)**:
  1. WMI / DCOM endurecido (`PktPrivacy` KB5004442 + autoridad `ntlmdomain:`)
  2. PowerShell CIM / DCOM
  3. WinRM HTTP (`5985`) y WinRM HTTPS (`5986`)
- **PCs fuera de dominio (Workgroup)**: si WMI está bloqueado por firewall y usás WinRM, ejecutá una sola vez como Administrador:
  ```powershell
  # En tu PC:
  Set-Item WSMan:\localhost\Client\TrustedHosts -Value "*" -Force
  # En el servidor Windows destino:
  Enable-PSRemoting -Force
  ```

---

## 5. Diagnóstico de red
- **Ping ICMP nativo con DNS y Paralelo (2–3 servidores)**: basado en `iphlpapi.dll` (`IcmpSendEcho`), con resolución DNS directa + PTR en segundo plano (`DNS: <fqdn> (<ip>)`), gráfica en vivo, RTT actual/promedio/mín/máx, pérdida de paquetes, **Jitter** y modo **Paralelo (2-3)** para vigilar hasta 3 servidores simultáneamente en la misma ventana (adaptativa a vertical en pantallas angostas).
- **Escáner de Puertos TCP y Comparador Multi-Servidor**: escaneo paralelo que reporta puertos **abiertos y cerrados**, servicio, latencia y banner TCP, con presets listos y rangos personalizados. Incluye el botón **Comparar servidores (2-3)** con pestañas **Todos**, **Abiertos**, **Cerrados** y **Diferencias** (resaltando discrepancias en ámbar), y remarca siempre con `★` los puertos de monitoreo de **Crashing-RDP** (`135` WMI/RPC, `5985` WinRM HTTP y `5986` WinRM HTTPS).
- **Procesos en ejecución (Monitor de Recursos)**: tabla en vivo debajo de discos con *Proceso*, *PID*, *CPU %*, *RAM (MB)* y *Usuario*, filtro instantáneo (`excel`, `dynamics`, `sql`, etc.), ordenamiento numérico real y actualización cada `6 s` en local (`psutil`) o Windows Server 2012–2025 (WMI/WinRM).

---

## 6. Búsqueda de archivos
El módulo **Búsqueda** permite buscar archivos, documentos y carpetas (`*.pdf`, `*.txt`, `factura`, etc.) en los discos locales y externos (`C:\`, `D:\`, `E:\`, etc.) de tu PC o servidores remotos:

- **Alcance de discos**: filtrá por *Todos los discos*, *Solo discos locales*, *Solo externos / red* o una unidad específica (`C:\`, `D:\`, etc.).
- **Orden priorizado por perfil**: busca primero en el perfil de la sesión conectada (`C:\Users\<usuario>` — *Desktop/Escritorio*, *Documents/Documentos*, *Downloads/Descargas*), continúa con `Administrator` / `Administrador`, luego el resto de `Users` y después el resto de `C:\` y discos externos (`D:\`, `E:\`...), salteando `Windows` y `AppData` salvo que se tilden.
- **Transportes automáticos**: utiliza **WinRM** cuando está abierto en el servidor o **SMB** paralelo (`\\servidor\C$`, `D$`...) autenticando con tus credenciales guardadas.
- **Vista y copia en ruta Local / Remota**: botón superior para intercalar la vista entre **Ruta Remota (`\\servidor\C$\...`)** y **Ruta Normal (`C:\...`)**, más opciones al copiar para elegir **Local (`C:\`)** o **Remota (`C$`)** (archivo completo o carpeta contenedora) y apertura directa en el Explorador de Windows.
- **Grilla adaptable, filtros y ordenamiento**: columnas redimensionables para ver rutas completas, filtro en vivo y orden por fecha de modificación, nombre o tamaño.

---

## 7. Crashing-POWER (Consola integrada PowerShell y CMD)
Ubicada en **HERRAMIENTAS** directamente arriba de **Crashing-Alerts!**, permite ejecutar **PowerShell** y **CMD** integrados dentro de Crashing-RDP sin abrir ventanas externas:

- **Multi-shell auto-detectado y colores propios**: detecta **Windows PowerShell 5.1** (fondo azul marino oscuro `#05162E`), **PowerShell 7+ (`pwsh`)** (`#07101F`) y **CMD** (negro clásico `#0C0C0C`), con badge superior para distinguir al instante qué motor está activo.
- **Resaltado de sintaxis en vivo estilo PSReadLine**: comandos y cmdlets reconocibles (`ping`, `ipconfig`, `Get-Process`, etc.) en amarillo, parámetros (`-Flag`, `/all`) en gris, strings en cian, variables/palabras clave en verde, operadores en lavanda y números/IPs en ámbar.
- **Escritura directa y atajos**: escribí directo junto al prompt con historial `↑`/`↓`, `Esc` (limpia línea), `Home`, `Tab` (autocompletado de rutas e historial), `Ctrl+C` (copiar o reiniciar), `Ctrl+L` / `cls` y protección contra borrado del prompt.
- **Equipo local, servidores remotos y Admin (UAC)**: cambiá desde la barra superior entre *Equipo local*, servidores **`● Conectado`** o guardados (sesión persistente **WinRM `New-PSSession`** con `.ps1`/`.key` autoeliminables), activá **Admin (UAC)** con elevación oculta autenticada y usá el menú **Accesos rápidos** adaptado al shell activo (`Get-Process`/`Get-Service` en PS vs. `tasklist`/`sc query`/`systeminfo`/`netstat` en CMD).

---

## 8. Crashing-Alerts! (Alertas WhatsApp y Resúmenes)
Integrado directamente dentro de **HERRAMIENTAS** (debajo de **Crashing-POWER**) con el ícono de admiración `!` rojo `#FF1E2D` centrado en un recuadro redondeado:

- **Alertas por picos sostenidos (>5s)**: vigila en paralelo los servidores seleccionados (o este equipo local) y envía avisos a WhatsApp cuando **Procesador/CPU** o **Memoria RAM** superan su umbral de forma sostenida, informando siempre el **porcentaje real actual medido** y combinando picos simultáneos.
- **Resúmenes programados**: permite programar envíos automáticos (por ejemplo todos los **lunes a las 09:00** con los promedios y picos de CPU/RAM del **fin de semana**, o cualquier día/período elegido) respaldados en el historial SQLite `data/metrics_history.db`, con botón **Enviar resumen ahora**.
- **Pasarelas y seguridad**: soporta **CallMeBot** (validando respuesta real más allá de `HTTP 200`), **WhatsApp Cloud API (Meta)** y **Webhook JSON**, cifrando las claves/tokens en disco con Windows DPAPI.
- **Múltiples líneas de destino (`+ Agregar línea`)**: podés agregar líneas adicionales de WhatsApp (ej. tu jefe o guardia) para recibir alertas y resúmenes en paralelo, con configuración independiente, botón **Probar** por línea y API keys cifradas con Windows DPAPI.
- **Monitoreo continuo**: permanece activo mientras trabajás en sesiones RDP o minimizás Crashing-RDP.

---

## 9. Seguridad y privacidad
- **Cifrado Windows DPAPI (`CurrentUser`)**: contraseñas (`data/connections.json`), notas e historial de portapapeles (`data/notes/<id>.json`) se cifran con `CryptProtectData` vinculado a tu sesión de Windows. Si copiás `data/` a otra PC, los secretos no pueden descifrarse y deberás reingresar la clave una vez.
- **WMI endurecido**: siempre aplica `AuthenticationLevel = 6 (PktPrivacy)`.
- **Cero telemetría**: no se conecta a ningún servicio externo; todo el tráfico es estrictamente local entre tu PC y tus servidores.
- **Escritura atómica y tolerancia a fallos**: los archivos JSON se escriben vía `.tmp → .json` y toleran archivos truncados o corruptos sin crashear el inicio.

---

## 10. Perks, temas y atajos
- **6 temas visuales**: **Default**, **Valves** (*Aperture* y *Black Mesa*), **Retro**, **2007** (*Aero* y *Dark OBC* translúcidos en HUD), **Vape VI** y **Frost Throne** (Warcraft III: The Frozen Throne con bordes cristalinos congelados y nieve acumulada en todo el borde inferior).
- **5 colores de énfasis** (en **Default**): *Azul original*, *Verde*, *Rojo*, *Amarillo* y **Magenta**.
- **Logo y barra de tareas adaptables (Windows 11)**: el logo superior, su tipografía y el ícono multi-resolución (`BMP+PNG`) de la ventana, barra de tareas y accesos fijados (`IPropertyStore`) se adaptan en vivo al tema y color elegidos.
- **Herramienta integrada Crashing-Alerts! + Crashing-Search**: monitoreo proactivo y alertas/resúmenes por WhatsApp integrados bajo `HERRAMIENTAS` (ícono `!` rojo), con soporte para **múltiples líneas de aviso** (`+ Agregar línea` para enviar en paralelo a tu número y al de tu jefe o guardia, con prueba individual y API keys cifradas con DPAPI), además de búsqueda rápida en servidores.
- **Portabilidad entre equipos (Exportar / Importar Perfil `.crdp.txt`)**: desde el botón de intercambio en la barra superior podés exportar tus servidores (con contraseñas), notas, diseño del Panel de Estado y configuración de alertas a un archivo de texto cifrado con contraseña maestra (`PBKDF2-SHA256 + HMAC`), e importarlo en otra PC Windows (incluido **Windows Server 2012 / 2012 R2**), Linux o macOS en modo *Combinar* o *Reemplazar*.
- **Arquitectura anticongelamiento**: retiro asíncrono de hilos de red, ventana propia `WS_POPUP` para `RdpHost` sin acoplar colas Win32 y cierre automático de pestaña al hacer **Sign Off** dentro del servidor.
- **Actualizaciones automáticas con botón en barra superior (`Reiniciar para actualizar →` / `Restart to Update →`)**: al iniciar, Crashing-RDP consulta GitHub Releases (`MightyRedCrash/Crashing-RDP`) en segundo plano; si hay una versión más nueva, muestra la píldora destacada en la esquina superior derecha para instalar sin interrumpir tu trabajo, reemplazando el ejecutable y conservando intacta tu carpeta `data/`. Al reiniciar ya actualizado, exhibe un resumen clasificado indicando si incluyó **Correcciones de bugs**, **Nuevas funciones / Features** o **Nuevos contenidos**. También podés buscar actualizaciones manualmente desde el menú de sistema.
- **Idioma Español / Inglés con autodetección**: en el primer inicio adopta automáticamente el idioma del sistema operativo (**Español** si Windows está en español; **Inglés** si está en inglés u otro idioma) y permite cambiar en vivo entre **Español** e **English** desde **Menú de Sistema → Idioma / Language**.
- **Aplicación RDP predeterminada de Windows**: desde el menú de sistema en la barra superior podés establecer Crashing-RDP como cliente predeterminado para archivos `.rdp` y enlaces `rdp://`, solicitando confirmación y permisos de administrador (UAC) en Windows para abrir conexiones externas directamente en pestañas del gestor.
- **Drag & Drop de archivos a sesiones RDP**: arrastrá cualquier archivo o carpeta desde tu PC directamente sobre la pestaña o ventana remota; aparecerá un overlay visual celeste (`Soltá aquí para transferir...`) y al soltar se iniciará la transferencia con barra de progreso, velocidad (`MB/s`) y botón de cancelar. Copia directamente al Escritorio remoto vía **SMB** (renombrando automáticamente si ya existe un archivo con ese nombre) y, si el puerto `445` está bloqueado, envía automáticamente por **portapapeles RDP (`Ctrl+V`)**.
- **Atajos**: `Ctrl+N` (Nueva conexión), `Ctrl+F` (Buscar), `Ctrl+B` (Barra lateral), `Esc` (Cerrar vista ampliada), `F1` (Guía de Usuario).

---

## 11. Info
- **Aplicación**: Crashing-RDP
- **Desarrollado por**: Crashing Games
- **Versión**: `2.6.6`
- **Última fecha de modificación**: `29/12/2026`
- **Novedades v2.6.6**: **Optimización integral de rendimiento y código**: vistas secundarias *lazy* (−74.7% de widgets al arrancar, cambio de tema **2.47×** más rápido), VNC con lectura buffered `64 KB` y decodificación CPIXEL/ZRLE vectorizada (**~50×** más rápida), caché de miniaturas/íconos, poda de QSS muerto, caché de `is_local_host()`, optimizaciones en **Crashing-POWER** (`maximumBlockCount=1500`, caché de formatos) y **Monitor**, liberación COM segura y corrección de leak de `QTimer` en **Crashing-Alerts!**.
- **Novedades v2.6.5**: **Logo tipográfico personalizado en la barra superior** (wordmark vectorial SVG HiDPI 2× con geometría chamfered/rounded) adaptable automáticamente a todos los temas y colores de énfasis, junto a un badge compacto de versión.
- **Novedades v2.6.4**: **Panel de Estado → Expandir abre el Monitor completo** del servidor seleccionado (o **PC local**), mostrando gráficas y **procesos en ejecución** en vivo; y **Selector libre de puerto (`1–65535`) en conexiones VNC/RDP** con auto-ajuste `3389 ↔ 5900` sin pisar puertos personalizados (manteniendo soporte `IP:puerto`).
- **Novedades v2.6.3**: **Envío de mensajes a usuarios RDP** desde un único botón directo en la barra superior de la pestaña RDP (desplegable clickeable de hasta 18 usuarios conectados, *Todos los usuarios*, entrada manual, botón *Abrir en servidor (TaskMgr)*, ocultamiento automático de `RdpHost` durante el diálogo y cascada rápida **WMI `PktPrivacy` primero** → WTS+IPC$ → WinRM → `msg.exe`) y botón **`Ctrl+Alt+Supr`** corregido con scan codes nativos formato RDCMan (`PackScanCode`, `Delete = 0x153`) y guarda de foco `IsPointInsideSessionToolbar` para que la barra superior nunca saque la sesión de **Remoto** a **Local**.
- **Novedades v2.6.2**: **Crashing-POWER** integrado (multi-shell auto-detectado **PowerShell 5.1** `#05162E` / **PowerShell 7+** `#07101F` / **CMD** `#0C0C0C`, resaltado de sintaxis en vivo estilo PSReadLine, historial `↑`/`↓`, WinRM persistente en servidores conectados, elevación **Admin UAC** y menú **Accesos rápidos** adaptado a cada motor), **Monitor de Recursos con procesos en vivo** (`psutil` + WMI/WinRM para Server 2012–2025, filtro y orden numérico), **Ping con resolución DNS + modo Paralelo (2–3 servidores)** y refinamientos de sidebar (`Crashing-POWER` arriba de `Crashing-Alerts!` + recuadro redondeado en el ícono `!` rojo `#FF1E2D`). Además incluye todo lo de `2.6.1` (**Drag & Drop** en RDP, auto-actualizador UTF-8, VNC asíncrono, Windows Update 4 capas Server 2012–2025, grupos Chrome, bilingüe ES/EN y cliente RDP predeterminado).
- **Política de documentación**: cada nueva mejora o funcionalidad agregada se documenta en su propio apartado dentro de la Guía de Usuario integrada (`F1`) y en este manual, actualizando versión y fecha.

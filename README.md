# Crashing-RDP Versión 2.6.6

**Desarrollado por Crashing Games** · Aplicación de escritorio multiplataforma (**Windows** portable + paquetes nativos para **Linux** y **macOS**) desarrollada en **Python + PySide6** con soporte RDP/VNC multipestaña, consola integrada multi-shell (**Crashing-POWER**), monitoreo en tiempo real con procesos en vivo, alertas por WhatsApp y herramientas de administración para servidores Windows.

## Descargas (v2.6.6)

| Plataforma | Paquete | Enlace directo |
| :--- | :--- | :--- |
| **Windows 10 / 11 / Server 2016+ (Portable .exe)** | `Crashing-RDP-2.6.6.zip` | [Descargar Windows Portable](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.6.6/Crashing-RDP-2.6.6.zip) |
| **Windows Server 2012 / 2012 R2 (Legacy)** | `Crashing-RDP-2.5.7-WinServer2012.zip` | [Descargar Server 2012 / Legacy](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.5.7/Crashing-RDP-2.5.7-WinServer2012.zip) |
| **Linux (X11 / Wayland)** | `Crashing-RDP-2.6.6-Linux.zip` | [Descargar para Linux](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.6.6/Crashing-RDP-2.6.6-Linux.zip) |
| **macOS (Apple Silicon / Intel)** | `Crashing-RDP-2.6.6-Mac.zip` | [Descargar para macOS](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.6.6/Crashing-RDP-2.6.6-Mac.zip) |

También podés acceder a todas las versiones publicadas desde [GitHub Releases (`v2.6.6` / Latest)](https://github.com/MightyRedCrash/Crashing-RDP/releases/latest).

## Funcionalidades principales (v2.6.6)

- **Optimización profunda de rendimiento y estabilidad**: vistas secundarias *lazy* (**−74.7%** de widgets al arrancar y **2.47×** más rápido al cambiar de tema), cliente VNC con buffer de lectura de `64 KB` y decodificación CPIXEL/ZRLE vectorizada (**~50×** más rápida), caché de miniaturas e ícono de app, poda de reglas QSS muertas, caché de `QTextCharFormat` en **Crashing-POWER**, repintado agrupado en **Monitor**, limpieza COM y corrección de leak de `QTimer` en **Crashing-Alerts!**.

- **Logo tipográfico personalizado en barra superior**: nuevo wordmark vectorial HiDPI 2× con geometría chamfered/rounded que se adapta automáticamente a todos los temas y colores de énfasis, acompañado de un badge compacto de versión.

- **Panel de Estado → Expandir abre el Monitor completo (con procesos en vivo)** y **Selector libre de puerto en conexiones VNC/RDP**: expandir un servidor fijado (o el equipo local) navega directo al **Monitor** con gráficas y tabla de **procesos en ejecución**, y el diálogo de conexión incluye un campo numérico **`Puerto:`** (`1–65535`) con auto-ajuste `3389 ↔ 5900` sin pisar puertos personalizados.

- **Envío de mensajes a usuarios RDP y atajo `Ctrl+Alt+Supr` directo en barra de sesión**: nuevo botón en la barra superior de cada pestaña RDP para enviar mensajes emergentes con título personalizado a uno o todos los usuarios conectados (desplegable clickeable de sesiones activas, entrada manual y acceso directo a *Task Manager* remoto, en cascada **WMI `PktPrivacy` primero** → WTS+IPC$ → WinRM → `msg.exe`), junto al botón **`Ctrl+Alt+Supr`** (`IMsRdpClientNonScriptable::SendKeys` con scan codes nativos formato RDCMan y barra superior sin robo de foco `Remoto`).

- **Crashing-POWER (Consola integrada multi-shell)**: terminal interactiva directa dentro de Crashing-RDP con autodetección de **Windows PowerShell 5.1** (azul oscuro `#05162E`), **PowerShell 7+** (`#07101F`) y **CMD** (negro `#0C0C0C`), resaltado de sintaxis en vivo estilo PSReadLine (`ping`, `ipconfig`, cmdlets `Verb-Noun`, flags, strings, variables y operadores), historial `↑`/`↓`, `Esc`, `Home`, `Tab`, `Ctrl+C`/`Ctrl+L`, cambio en vivo entre **Equipo local** y servidores conectados (WinRM `New-PSSession`), elevación **Admin (UAC)** y menú **Accesos rápidos** adaptado a cada shell.
- **Monitor de Recursos con procesos en vivo**: CPU, RAM, Discos, RX/TX y nueva tabla **`PROCESOS EN EJECUCIÓN`** (filtro en vivo, ordenamiento numérico por `PID`/`CPU %`/`RAM (MB)`) compatible con PC local (`psutil`) y Windows Server 2012–2025 (WMI/WinRM).
- **Ping ICMP nativo con DNS y modo Paralelo (2–3 servidores)**: resolución DNS forward + PTR en segundo plano con insignia en vivo y vista simultánea de **2 o 3 servidores** lado a lado (adaptativa a vertical en pantallas angostas).
- **Soporte integrado RDP y VNC (RFB)**: conectá tanto a servidores **RDP** (puerto 3389) como **VNC** (puerto 5900, cliente RFB asíncrono no bloqueante sobre VPNs lentas) desde la misma ventana, con **Drag & Drop** nativo de archivos y carpetas hacia sesiones RDP.
- **Pestañas RDP arrastrables y grupos colapsables estilo Chrome**: reordená conexiones arrastrándolas o soltalas sobre otra pestaña para crear grupos con color, minimizar/expandir, renombrar y mover grupos enteros.
- **Chequeo de Windows Update (Server 2012–2025)**: cascada de 4 capas con verificación automática al iniciar, chequeo en lote o individual por tarjeta.
- **Crashing-Alerts! integrado**: ícono de admiración `!` rojo `#FF1E2D` en recuadro redondeado, monitoreo de picos de CPU/RAM (> 5 s), resúmenes programables (incluidos fines de semana los lunes) y alertas vía WhatsApp con múltiples líneas de destino.
- **Comparador de Puertos TCP y Buscador de archivos remoto prioritario**: comparación entre 2 o 3 servidores con pestaña **Diferencias** y búsqueda paralela priorizada por perfil de usuario (`C:\` o `\\host\C$\...`).
- **Temas visuales, bilingüe ES/EN, auto-actualizador y seguridad DPAPI**: 6 temas (incluyendo **Frost Throne**), ícono dinámico en Windows 11, idioma bilingüe autodetectado, cliente RDP predeterminado opcional, exportación/importación `.crdp.txt` y cifrado local **Windows DPAPI** (`dpapi:`).

## Inicio rápido por plataforma

### Windows 10 / 11 / Server 2016+ (y Windows Server 2012 / 2012 R2)
1. Si estás en **Windows 10, 11 o Server 2016–2025**, descargá `Crashing-RDP-2.6.6.zip`. Si estás en **Windows Server 2012 / 2012 R2** (o Windows 7 SP1 / 8.1), descargá `Crashing-RDP-2.5.7-WinServer2012.zip` (compilado sobre Python 3.8 + Qt 5.15; si el Server 2012 no tiene actualizaciones al día y pide CRT universal, instalá `KB2999226`).
2. Antes de descomprimir (recomendado), hacé clic derecho en el `.zip` -> **Propiedades** -> tildá **Desbloquear** -> **Aceptar**.
3. Descomprimir y, en cada PC Windows donde lo uses por primera vez, ejecutá una sola vez **`Instalar-Certificado-Crashing-Games.bat`** (incluido en el ZIP) para instalar el certificado público de firma de código de **Crashing Games** (`Crashing-Games-CodeSigning.cer`) y evitar el aviso de SmartScreen en tus equipos.
4. Ejecutar `Crashing-RDP.exe` (crea automáticamente su carpeta local `data/` junto al ejecutable).

> Tanto `Crashing-RDP.exe` como `RdpHost.exe` están firmados digitalmente por **Crashing Games** con firma Authenticode SHA-256.

### Linux
```bash
unzip Crashing-RDP-2.6.6-Linux.zip
cd Crashing-RDP-2.6.6-Linux
./run-linux.sh
```
*(Crea `.venv`, instala dependencias de `requirements.txt` y lanza `main.py`. Requiere Python 3.10+ y FreeRDP, p. ej. `freerdp2-x11` o `freerdp3-x11`).*

### macOS
1. Descomprimir `Crashing-RDP-2.6.6-Mac.zip` en `Crashing-RDP-2.6.6-Mac`.
2. Hacer doble clic en `Crashing-RDP.command` (o ejecutar `./Crashing-RDP.command` desde Terminal).
   - Si Gatekeeper bloquea la primera ejecución: clic derecho -> **Abrir**, o `xattr -dr com.apple.quarantine .` seguido de `./Crashing-RDP.command`.

## Atajos de teclado

- `Ctrl + B`: Desplegar / contraer el menú lateral
- `Ctrl + N`: Agregar nueva conexión RDP
- `Ctrl + F`: Enfocar el buscador global
- `F1`: Abrir el manual integrado (`GUIA_DE_USUARIO.md`)

## Nota sobre monitoreo remoto (WMI / WinRM)

Para consultar métricas de CPU, RAM, discos, procesos en vivo y Windows Update desde Windows (`WMI`/`WinRM`) o desde Linux/macOS (`pywinrm` en puerto `5985`), o usar sesiones remotas en **Crashing-POWER**, asegurate de usar credenciales con permisos administrativos y tener habilitado WinRM en el servidor destino:

```powershell
Enable-PSRemoting -Force
```

# Crashing-RDP Versión 2.5 — Project Memory & Architecture Guide

> Referencia técnica viva para retomar desarrollo, depuración y compilación portable sin re-explorar todo el repositorio.

## 1. Resumen del proyecto
- **Ruta raíz**: `c:\Desarrollos-IA\Crashing-RDP Versión 2.5`
- **Entorno Python**: `.venv` (Python 3.12.10 + `PySide6 6.12`, `pywin32`, `psutil`, `pyinstaller 6.22`).
- **Compilador C# nativo**: `C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe` (incluido en Windows, sin Visual Studio).
- **Estética**: HUD oscuro minimalista inspirado en Antigravity (`#0B0D12` base, `#131722` tarjetas, `#6366F1` acento índigo, `#38BDF8` cyan, `#A855F7` violeta TX). Ventana sin bordes nativos (`FramelessWindowHint`) con redimensionado en bordes vía `WM_NCHITTEST`.

## 2. Estructura de archivos clave
- `main.py`: Bootstrap Qt6 + tema Fusion oscuro + `SetCurrentProcessExplicitAppUserModelID` + `WM_SETICON` con `.ico` multi-resolución.
- `app/core/paths.py`: Resolución portable (`resource_path()` -> `sys._MEIPASS` cuando es `.exe` PyInstaller; `app_data_dir()` -> carpeta `data/` al lado del `.exe`).
- `app/core/settings.py`: Preferencias portables en `data/settings.json` (`theme`: `dark|light|matrix|scifi|portal2`, `accent`: `blue|green|red|yellow`, `refresh_sec`: `1|2|5`, `tile_sizes`: `{server_id: [w, h]}`, `tile_order`: `[server_id, ...]`).
- `app/core/models.py`: Dataclasses `ServerConnection` (incluye `is_favorite`, `is_pinned_monitor`, credenciales), `PingSample`, `PortScanItem`, `DiskMetric`, `SystemMetrics` (incluye `net_rx_kbps`, `net_tx_kbps`) y `format_net_rate()`.
- `app/core/crypto.py`: Cifrado Windows DPAPI (`CryptProtectData` / `CryptUnprotectData`, ámbito `CurrentUser`). **Importante**: al mover `data/connections.json` a otra PC, `decrypt_secret()` devuelve `""` porque DPAPI está atado al usuario/equipo origen.
- `app/core/storage.py`: Repositorio JSON (`data/connections.json`) y miniaturas (`data/thumbnails/<id>.png`).
- `app/native/RdpHost.cs` -> `app/native/RdpHost.exe`: Contenedor WinForms `AxHost` en C# que aloja `MsRdpClient11/10/9/8` (`mstscax.dll`) como ventana hija real (`WS_CHILD`, `CreateParams.Parent = qt_hwnd`) dentro de las pestañas de Crashing-RDP.
  - **Protocolo IPC (stdin/stdout)**:
    - `stdin`: `RESIZE:w,h,scale`, `FIT`, `SHOW`, `HIDE`, `RECONNECT`, `DISCONNECT`, `FULLSCREEN`, `CAPTURE:<path>`, `QUIT`.
    - `stdout` (JSON lines): `ready`, `connecting`, `connected`, `login_complete`, `disconnected`, `fatal`, `error`, `captured`.
- `app/services/rdp_launcher.py`: Lanzador auxiliar `mstsc.exe` y gestor `cmdkey` (`TERMSRV/<host>`).
- `app/services/ping_service.py`: ICMP nativo vía `iphlpapi.dll` (`IcmpSendEcho`) + `ContinuousPingWorker` y `BatchStatusPingWorker`.
- `app/services/port_scanner.py`: Escáner TCP paralelo (`ThreadPoolExecutor`) que reporta puertos abiertos y cerrados + presets.
- `app/services/monitor_service.py`: Monitoreo sin agente de CPU, RAM, Discos y Red (RX/TX):
  1. Local (`psutil` + WMI local)
  2. Remoto WMI/DCOM (`SWbemLocator` con `PktPrivacy` = `6` + `ntlmdomain:` authority + `wbemFlagConnectUseMaxWait = 0x80`)
  3. Remoto PowerShell CIM DCOM (`New-CimSession -Protocol Dcom`)
  4. Remoto WinRM WS-Man HTTP (`5985`) y HTTPS (`5986` con skip cert checks)
  - Incluye `MonitorWorker` (individual) y `BatchMonitorWorker` (paralelo para Panel de Estado).
- `app/ui/main_window.py`: Ventana principal con barra de pestañas (`Inicio` fija en tab 0 + una pestaña cerrable `EmbeddedRdpTab` por conexión RDP abierta).
- `app/ui/widgets/`: `titlebar.py`, `sidebar.py`, `server_card.py`, `server_dialog.py`, `rdp_tab.py`, `charts.py` (`SparklineWidget`, `MiniSparklineWidget`, `DonutGaugeWidget`).
- `app/ui/views/`: `dashboard_view.py`, `status_board_view.py` (recuadros fijados con mini-gráficas RX/TX + vista ampliada), `ping_view.py`, `ports_view.py`, `monitor_view.py`.
- `app/assets/crashing_rdp.ico`: Ícono azul multi-resolución (16..256 px).

## 3. Comandos de compilación y empaquetado
- **Compilar `RdpHost.exe`** (C# 5 / .NET Framework 4.x — no usar `out var`):
  ```powershell
  C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /target:winexe /platform:x64 /optimize+ "/win32icon:c:\Desarrollos-IA\Crashing-RDP Versión 2.0\app\assets\crashing_rdp.ico" "/out:c:\Desarrollos-IA\Crashing-RDP Versión 2.0\app\native\RdpHost.exe" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:Microsoft.CSharp.dll "c:\Desarrollos-IA\Crashing-RDP Versión 2.0\app\native\RdpHost.cs"
  ```
- **Compilar ejecutable portable (`dist\Crashing-RDP.exe`)**:
  ```powershell
  Set-Location "c:\Desarrollos-IA\Crashing-RDP Versión 2.0"
  & "c:\Desarrollos-IA\Crashing-RDP Versión 2.0\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean Crashing-RDP.spec
  ```
- **Generar ZIPs portables multiplataforma**:
  - Windows: `Crashing-RDP-Portable.zip` (incluye `Crashing-RDP.exe`, `Crear-Acceso-Directo.bat`, `LEEME.txt`).
  - Linux: `Crashing-RDP-Linux.zip` (código multiplataforma + `Crashing-RDP.sh` con auto-bootstrap `.venv` y `QT_QPA_PLATFORM=xcb` para FreeRDP embebido `/parent-window:`, `instalar-acceso-directo.sh`, `compilar-binario-linux.sh`, íconos PNG/SVG, `LEEME-LINUX.txt`).
  - macOS: `Crashing-RDP-macOS.zip` (bundle real `Crashing-RDP.app` con `Info.plist` + `Crashing-RDP.icns` Retina 16..1024px + auto-bootstrap `.venv`, `Crashing-RDP.command`, `compilar-app-macos.sh`, `LEEME-MACOS.txt`).
- **Despliegue local en Escritorio (requerido en cada nueva versión)**: además de actualizar `dist\Crashing-RDP.exe` y `Crashing-RDP-Portable.zip`, reemplazar siempre el ejecutable portable en el Escritorio (`C:\Users\Alexs\Desktop\Crashing-RDP.exe`) sin tocar su carpeta `data\` adyacente:
  ```powershell
  Copy-Item -LiteralPath 'c:\Desarrollos-IA\Crashing-RDP Versión 2.0\dist\Crashing-RDP.exe' -Destination 'C:\Users\Alexs\Desktop\Crashing-RDP.exe' -Force
  ```

## 4. Hallazgos técnicos y errores ya resueltos (no repetir)
1. **PySide6 `QAxWidget` no activa `MsTscAx`**: queda en pantalla blanca y nunca dispara `OnConnected`. Por eso el embebido usa `RdpHost.exe` (WinForms `AxHost`).
2. **`mstsc.exe` rechaza `SetParent` en Windows 11**: se desacopla al escritorio `(0,0)`. Solo un host WinForms propio con `CreateParams.Parent` embebe limpiamente como `WS_CHILD`.
3. **PowerShell en Windows en español usa cp850/cp1252**: siempre pasar `encoding="utf-8", errors="replace"` en `subprocess.run`.
4. **DPI Per-Monitor V2 en `RdpHost.exe`**: Qt6 usa Per-Monitor V2; `RdpHost.exe` debe activar `DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2` (`-4`) y `UpdateSessionDisplaySettings` recibe `ulPhysicalWidth`/`ulPhysicalHeight` en **milímetros** (`px * 25.4 / dpi`), no en píxeles.
5. **Monitoreo remoto desde PCs fuera de dominio (Workgroup) o con KB5004442**: WMI requiere `AuthenticationLevel = 6` (`PktPrivacy`) y autoridad `ntlmdomain:<DOM>` cuando se usa `DOM\user`; WinRM desde workgroup falla por `TrustedHosts` si no se intenta también CIM/DCOM y WinRM HTTPS.
6. **Cambio de pestaña con `WS_CHILD` nativo**: al volver a `Inicio`, ocultar explícitamente el `HWND` de cada pestaña RDP inactiva (`SW_HIDE`) y llamar `w.hide(); w.setParent(None)` al limpiar tarjetas dinámicas.

## 5. Últimos cambios aplicados
- **DPI y resolución RDP automática**: `RdpHost.cs` activó `DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2` (`-4`), pasó dimensiones físicas en milímetros (`px * 25.4 / 96`) a `UpdateSessionDisplaySettings`, agregó sincronización post-login (`_postConnectSync`), fallback a `scale = 100` y `ocx.Reconnect(w, h)`, además de resync al maximizar o plegar el sidebar.
- **Monitoreo remoto en PCs fuera de dominio**: `monitor_service.py` ahora aplica `PktPrivacy` (`AuthenticationLevel = 6`), `wbemFlagConnectUseMaxWait = 0x80`, variantes de autoridad `ntlmdomain:<DOM>`, fallback PowerShell multi-transporte (`CIM/DCOM` -> `WinRM HTTP` -> `WinRM HTTPS` con skip cert) y diagnósticos claros para DPAPI / `TrustedHosts`.
- **Timers configurables y motor de temas dinámicos**: `RefreshTimerControl` (`app/ui/widgets/timer_control.py`) establece refresco por defecto en `2s` y al pasar el cursor / clic despliega `1s | 2s | 5s` sincronizado entre `Panel de Estado` y `Monitor`. `app/ui/theme.py` soporta cambio en vivo entre `Oscuro` (`moon`), `Claro` (`sun`), `Consola Matrix` (`terminal`), `Sci-Fi Aero (Translúcido)` (`zap` con brillo Frutiger Aero y opacidad `0.93` en Inicio / `1.0` en RDP) y `Portal 2 (Aperture)` (`portal` azul/naranja Aperture Science), más 4 colores de foco (`blue`, `green`, `red`, `yellow`) para Oscuro/Claro. Botón `Conectar` en `ServerCard` usa QSS explícito por tarjeta para evitar herencia oscura de `QFrame#Card`.
- **Recuadros redimensionables y reordenables en Panel de Estado**: `ResponsiveFlowLayout` y `_TileResizeGrip` en `status_board_view.py` permiten arrastrar la esquina inferior derecha de cada servidor fijado para cambiar su ancho/alto libremente (doble clic en la esquina restaura tamaño por defecto) y arrastrar desde la barra superior (`header_bar`, cursor `OpenHandCursor`/`ClosedHandCursor`, auto-scroll y anti-oscilación) para mover cualquier recuadro a cualquier posición entre filas y columnas. Tamaños (`tile_sizes`) y orden (`tile_order`) persisten en `data/settings.json`.
- **Compatibilidad multiplataforma (Windows + Linux + macOS)**:
  - `paths.py`: soporta `CRDP_DATA_DIR`, bundles `.app` de macOS y fallback escribible en App Support / XDG.
  - `crypto.py`: mantiene DPAPI en Windows y agrega cifrado autenticado `vault1:` (SHA-256 CTR + HMAC-SHA256 con Keychain en macOS o archivo `0600` en Linux).
  - `ping_service.py`: `iphlpapi.dll` en Windows; `ping` nativo con parser Linux/macOS en Unix.
  - `monitor_service.py`: `psutil` local multi-OS (`/etc/os-release`, `sysctl`) + monitoreo remoto a servidores Windows desde Linux/macOS vía `pywinrm` (HTTP 5985 / HTTPS 5986, NTLM y Basic).
  - `rdp_tab.py` y `rdp_launcher.py`: `RdpHost.exe` en Windows; `xfreerdp3`/`xfreerdp` embebido vía `/parent-window:` + `libX11.so.6` resize + captura Qt en Linux X11/XWayland; `sdl-freerdp3`/`Windows App.app` en macOS.
  - `main_window.py` y `titlebar.py`: bordes redimensionables y arrastre nativo con `QWindow.startSystemResize`/`startSystemMove` en Linux/macOS.
- **Novedades Versión 2.5**:
  - **Tecla Windows nativa en sesión remota (`IMsRdpClientNonScriptable::SendKeys` + `SendRemoteAction`)**: `RdpHost.cs` invoca el slot 14 de la vtable COM de `IMsRdpClientNonScriptable` (`{2F079C4C-87B2-4AFD-97AB-20CDB43038AE}`) enviando secuencias atómicas de scancodes (`[LWin DOWN, LWin UP]` con respaldo `SendRemoteAction(3)`) para abrir el menú Inicio del servidor remoto al tocar la tecla Windows dentro de la sesión, además de `Win+*`, `Alt+Tab` y `Ctrl+Shift+Esc`.
  - **Reloj en vivo por servidor (`server_time`)**: `monitor_service.py` extrae la hora actual real reportada por cada servidor (`Win32_OperatingSystem.LocalDateTime` vía WMI, CIM/WinRM y equipo local) sin consultas extra de red, mostrándola en cada tarjeta de `Panel de Estado` (`clock_badge`), vista detallada e inspector de `Monitor` (corrigiendo también cálculo de `uptime` entre husos horarios distintos).
  - **Botón `Reacomodar` responsivo automático**: en el encabezado de `Panel de Estado` (`StatusBoardView.rearrange_responsive` + `AppSettings.reset_tile_layout`), limpia tamaños manuales (`tile_sizes`) y orden manual (`tile_order`) acomodando todos los servidores fijados en columnas uniformes responsivas.
  - **Blindaje anticongelamiento y anticrasheo (`app/core/thread_utils.py`)**: retiro asíncrono sin bloqueo (`retire_worker`) en `DashboardView`, `StatusBoardView`, `MonitorView`, `PingView` y `PortsView` (latencia en hilo GUI `< 5 ms` frente a bloqueos previos de `1.5s–7.5s`, cero errores `QThread: Destroyed while thread is still running`), apagado inmediato de `ThreadPoolExecutor` (`cancel_futures=True`), recolector en segundo plano para `RdpHost.exe` sin condición de carrera en reconexiones y recuperación tolerante a fallos ante JSONs corruptos/truncados.
  - **Reestructuración de temas y logotipo adaptable**: eliminado `Claro` y descartado `BrutalD`; 6 temas activos (`Default`, `Retro`, `Aero`, `Aperture`, `Dark OBC` y `Vape VI`), 5 colores de énfasis (`blue`, `green`, `red`, `yellow`, `magenta`) aplicables en `Default` y `Dark OBC`, logo de barra superior y `.ico` dinámico (`data/theme_icon_<tema>_<énfasis>.ico` + `WM_SETICON` + actualización automática de `Crashing-RDP.lnk` si existe) adaptados en vivo al tema elegido.
  - **Botón Anti-inactividad (`Zz` tachado)**: en `EmbeddedRdpTab` + `KEEPALIVE_TICK` en `RdpHost.cs`, envía cada 45s un `WM_MOUSEMOVE` de 1 px sobre `IHWindowClass` cuando la sesión no está siendo operada activamente.
  - **Renombrar alias**: acción rápida en tarjeta, favoritos de sidebar y menú de pestaña RDP que cambia el nombre visible (`conn.name`) preservando `conn.host` intacto.
  - **Guía de Usuario integrada (`app/ui/widgets/user_guide_dialog.py` + `GUIA_DE_USUARIO.md`)**: accesible desde el botón de libro junto al cambio de tema (o tecla `F1`) con buscador y 7 secciones (uso, conexión, bloc compartido, Panel de Estado, red, seguridad DPAPI y perks).
- **Novedades Versión 2.0 (base previa)**:
  - **Control inteligente de teclas especiales (`Win`, `Alt`, `Ctrl`) en sesiones RDP**: `RdpHost.cs` desactiva el hook conflictivo de `mstscax.dll` (`KeyboardHookMode = 0`, `GrabFocusOnConnect = false`) e instala hooks propios livianos `WH_MOUSE_LL` + `WH_KEYBOARD_LL` (sin `AttachThreadInput` ni rebote de foco): al hacer clic dentro del lienzo RDP (`WindowFromPoint` + `GetWindowRect`), `_remoteFocused = true` intercepta `Win`, `Win+*`, `Alt+Tab`, `Alt+Esc`, `Alt+F4`, `Ctrl+Esc`/`Ctrl+Shift+Esc` y los reenvía directamente por `PostMessage` a `IHWindowClass` de la sesión remota; al hacer clic fuera del lienzo RDP (barra, pestañas, notas, barra de tareas u otra app), `_remoteFocused = false` devuelve el 100% de los atajos a la PC local sin alertas ni pitidos. En `rdp_tab.py` no se libera foco en `ApplicationDeactivate` (para no pelear con el `WS_CHILD` multi-proceso).
  - **Bloc de notas compartido + historial de portapapeles por servidor**: botón dedicado (`btn_notes`) ubicado exactamente entre `btn_capture` (captura de miniatura) y `btn_reconnect` (refrescar conexión). Abre un panel lateral acoplado con `QSplitter` (`app/ui/widgets/shared_notes_panel.py`) persistido por servidor y **cifrado con DPAPI** en `data/notes/<server_id>.json` (`app/core/notes_store.py`), sincronizado con `ServerConnection.notes` para búsqueda global, con semilla automática del portapapeles inicial, `Ctrl+F` contextual y limpieza automática al borrar un servidor.
  - **Mejoras de auditoría QA v1.5**: hooks `WH_MOUSE_LL`/`WH_KEYBOARD_LL` dinámicos en `SHOW`/`HIDE` sin `WindowFromPoint` bloqueante; `ServerDialog` preserva `is_pinned_monitor`; `local_pinned` y `settings.json` atómico; `MonitorWorker` reintenta ante microcortes y aísla contadores RX/TX locales; colores dinámicos en las 5 vistas para todos los temas; eliminado `rdp_workspace.py` obsoleto.

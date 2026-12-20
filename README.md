# Crashing-RDP Versión 2.6.0

**Desarrollado por Crashing Games** · Aplicación de escritorio multiplataforma (**Windows** portable + paquetes nativos para **Linux** y **macOS**) desarrollada en **Python + PySide6** con soporte RDP multipestaña, monitoreo en tiempo real, alertas por WhatsApp y herramientas de administración para servidores Windows.

## Descargas (v2.6.0)

| Plataforma | Paquete | Enlace directo |
| :--- | :--- | :--- |
| **Windows 10 / 11 / Server 2016+ (Portable .exe)** | `Crashing-RDP-2.6.0.zip` | [Descargar Windows Portable](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.6.0/Crashing-RDP-2.6.0.zip) |
| **Windows Server 2012 / 2012 R2 (Legacy)** | `Crashing-RDP-2.5.7-WinServer2012.zip` | [Descargar Server 2012 / Legacy](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.5.7/Crashing-RDP-2.5.7-WinServer2012.zip) |
| **Linux (X11 / Wayland)** | `Crashing-RDP-2.6.0-Linux.zip` | [Descargar para Linux](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.6.0/Crashing-RDP-2.6.0-Linux.zip) |
| **macOS (Apple Silicon / Intel)** | `Crashing-RDP-2.6.0-Mac.zip` | [Descargar para macOS](https://github.com/MightyRedCrash/Crashing-RDP/releases/download/v2.6.0/Crashing-RDP-2.6.0-Mac.zip) |

También podés acceder a todas las versiones publicadas desde [GitHub Releases (`v2.6.0` / Latest)](https://github.com/MightyRedCrash/Crashing-RDP/releases/latest).

## Funcionalidades principales (v2.6.0)

- **Soporte integrado RDP y VNC (RFB)**: conectá tanto a servidores **RDP** (puerto 3389) como **VNC** (puerto 5900, cliente RFB integrado en Python/Qt) desde la misma ventana, con etiqueta **`VNC`** en las tarjetas, portapapeles, Smart Sizing y `Ctrl+Alt+Del`.
- **Pestañas RDP arrastrables y grupos colapsables estilo Chrome**: reordená conexiones arrastrándolas o soltalas sobre otra pestaña para crear grupos con color, minimizar/expandir, renombrar y mover grupos enteros.

- **Pestañas RDP integradas y anti-inactividad**: en Windows embebe `MsTscAx` nativo (`RdpHost.exe`) con foco de teclado inteligente (tecla `Win`, atajos locales/remotos), modo ventana externa opcional, bloc de notas compartido por servidor y botón antidormir (`Zzz`). En Linux y macOS utiliza `xfreerdp` / `xfreerdp3` / `wlfreerdp` / `sdl-freerdp` o **Microsoft Windows App**.
- **Chequeo de Windows Update en Conexiones**: verificación automática al iniciar, chequeo en lote de todos los servidores o verificación individual desde cada tarjeta.
- **Panel de Estado responsive y memoria de diseño**: tarjetas redimensionables con barra de CPU, RAM, Disco, doble gráfico RX/TX y reloj remoto del servidor.
- **Crashing-Alerts! integrado**: monitoreo de picos de CPU/RAM (> 5 s), resúmenes programables (incluidos resúmenes de fin de semana los lunes) y alertas vía WhatsApp.
- **Comparador de Puertos TCP y Ping en vivo**: escáner de puertos abiertos/cerrados con comparación simultánea entre 2 o 3 servidores, pestaña **Diferencias** y resaltado de puertos de monitoreo (`135`, `5985`, `5986`).
- **Buscador de archivos remoto prioritario**: escaneo paralelo por sesión conectada, `Administrator`, `Users` y discos locales/externos con copia en ruta local (`C:\...`) o UNC (`\\host\C$\...`).
- **Temas visuales**: **Default** (con acentos personalizables), **Valves** (Aperture / Black Mesa), **Retro**, **2007** (Aero / Dark OBC), **Vape VI** y **Frost Throne** (con animación de nieve y bordes congelados), además de sincronización de ícono dinámico en barra de tareas.
- **Seguridad DPAPI y Portabilidad de Perfil (`.crdp.txt`)**: las credenciales recordadas se cifran localmente con **Windows DPAPI** (`dpapi:`) y nunca se suben al repositorio (`data/` excluida en `.gitignore`). Desde el botón de intercambio en la barra superior podés exportar o importar toda tu configuración (servidores, contraseñas, notas, diseño y alertas) en un archivo `.crdp.txt` cifrado con contraseña maestra (`PBKDF2-SHA256 + HMAC`).

## Inicio rápido por plataforma

### Windows 10 / 11 / Server 2016+ (y Windows Server 2012 / 2012 R2)
1. Si estás en **Windows 10, 11 o Server 2016–2025**, descargá `Crashing-RDP-2.6.0.zip`. Si estás en **Windows Server 2012 / 2012 R2** (o Windows 7 SP1 / 8.1), descargá `Crashing-RDP-2.5.7-WinServer2012.zip` (compilado sobre Python 3.8 + Qt 5.15; si el Server 2012 no tiene actualizaciones al día y pide CRT universal, instalá `KB2999226`).
2. Antes de descomprimir (recomendado), hacé clic derecho en el `.zip` -> **Propiedades** -> tildá **Desbloquear** -> **Aceptar**.
2. Descomprimir y, en cada PC Windows donde lo uses por primera vez, ejecutá una sola vez **`Instalar-Certificado-Crashing-Games.bat`** (incluido en el ZIP) para instalar el certificado público de firma de código de **Crashing Games** (`Crashing-Games-CodeSigning.cer`) y evitar el aviso de SmartScreen en tus equipos.
3. Ejecutar `Crashing-RDP.exe` (crea automáticamente su carpeta local `data/` junto al ejecutable).

> Tanto `Crashing-RDP.exe` como `RdpHost.exe` están firmados digitalmente por **Crashing Games** con firma Authenticode SHA-256.

### Linux
```bash
unzip Crashing-RDP-2.6.0-Linux.zip
cd Crashing-RDP-2.6.0-Linux
./run-linux.sh
```
*(Crea `.venv`, instala dependencias de `requirements.txt` y lanza `main.py`. Requiere Python 3.10+ y FreeRDP, p. ej. `freerdp2-x11` o `freerdp3-x11`. Ver `README_LINUX.md` para acceso directo `.desktop` y compilación ELF con `build-linux-binary.sh`).*

### macOS
1. Descomprimir `Crashing-RDP-2.6.0-Mac.zip` en `Crashing-RDP-2.6.0-Mac`.
2. Hacer doble clic en `Crashing-RDP.command` (o ejecutar `./Crashing-RDP.command` desde Terminal).
   - Si Gatekeeper bloquea la primera ejecución: clic derecho -> **Abrir**, o `xattr -dr com.apple.quarantine .` seguido de `./Crashing-RDP.command`.
   - Ver `README_MAC.md` para requisitos (`brew install python freerdp` o **Windows App**) y empaquetado `.app` con `./build-mac-app.sh`.

## Atajos de teclado

- `Ctrl + B`: Desplegar / contraer el menú lateral
- `Ctrl + N`: Agregar nueva conexión RDP
- `Ctrl + F`: Enfocar el buscador global
- `F1`: Abrir el manual integrado (`GUIA_DE_USUARIO.md`)

## Nota sobre monitoreo remoto (WMI / WinRM)

Para consultar métricas de CPU, RAM, discos y Windows Update desde Windows (`WMI`/`WinRM`) o desde Linux/macOS (`pywinrm` en puerto `5985`), asegurate de usar credenciales con permisos administrativos y tener habilitado WinRM en el servidor destino:

```powershell
Enable-PSRemoting -Force
```

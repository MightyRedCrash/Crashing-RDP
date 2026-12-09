# Crashing-RDP Versión 2.0

Aplicación de escritorio multiplataforma (Windows nativa + paquetes para Linux y macOS) desarrollada en **Python + PySide6** con estética moderna inspirada en **Antigravity**.

## Funcionalidades principales

- **Pestañas integradas dentro de la ventana principal**: la pestaña **Inicio** permanece siempre fija y cada conexión RDP se abre en su propia pestaña embebida (`MsTscAx.12`, el motor nativo de Escritorio Remoto de Windows) con redimensionado **responsive** automático al tamaño de la ventana y opción de ventana externa (`mstsc.exe`).
- **Miniaturas automáticas de la última sesión**: al conectar, periódicamente durante la sesión y al desconectar/cerrar la pestaña (o manualmente con el botón de cámara), se guarda la captura y se muestra en las tarjetas de Inicio.
- **Favoritos y credenciales cifradas**: marcá servidores con `★` para fijarlos en el dashboard y en el menú lateral. Las contraseñas recordadas se cifran localmente con **Windows DPAPI** (`CryptProtectData`), vinculadas únicamente a tu usuario de Windows.
- **Menú desplegable estilo Antigravity** (`Ctrl+B`): contraible/expandible con selector de servidor activo y acceso directo a todas las herramientas de cada servidor.
- **Prueba de Ping en vivo**: ping ICMP nativo (`iphlpapi.dll`), gráfico de latencia en tiempo real, mínimo/promedio/máximo, pérdida de paquetes y jitter.
- **Escáner de Puertos TCP (Abiertos y Cerrados)**: presets listos (Windows & RDP, Top 35, Web, Bases de Datos) + rangos personalizados, mostrando puertos **abiertos y cerrados** con filtros, latencia y servicio detectado.
- **Panel de Estado (multi-servidor)**: fijá los servidores que elijas en recuadros redimensionables (arrastrando desde la esquina inferior derecha de cada tarjeta, con doble clic en la esquina para restaurar) con barras de CPU, RAM, Disco y **dos gráficas en vivo de red entrante (↓ RX) y saliente (↑ TX)**; el resto de recuadros se adapta responsivamente al espacio disponible con scroll vertical automático, refresco cada **2 segundos** por defecto (`1s / 2s / 5s`), y con `⤢` o doble clic abrís la vista ampliada completa.
- **Temas visuales y color de foco**: desde el ícono de tema en la barra superior (`luna` / `sol` / `terminal` / `rayo` / `aperture`) podés cambiar en vivo entre **Oscuro**, **Claro**, **Consola Matrix**, **Sci-Fi Aero (Translúcido)** y **Portal 2 (Aperture)**, y personalizar el color de foco en Oscuro/Claro (**Azul original**, **Verde**, **Rojo** o **Amarillo**).
- **Monitor de Recursos sin agente (CPU, RAM, Discos y Red RX/TX)**: consulta en tiempo real vía **WMI / DCOM** con respaldo automático por **WinRM / CIM**, además de soporte inmediato para el equipo local (`localhost`).
- **Ejecutable portable (`dist\Crashing-RDP.exe`)**: compilado en un solo archivo con todas sus dependencias, motor RDP embebido e ícono azul integrados. Guarda la carpeta `data\` junto al `.exe` para poder copiarlo y moverlo libremente entre equipos Windows.

## Cómo iniciar Crashing-RDP

Hacé doble clic en `launch.bat` o ejecutá desde PowerShell:

```powershell
& "c:\Desarrollos-IA\Crashing-RDP Versión 2.0\.venv\Scripts\python.exe" "c:\Desarrollos-IA\Crashing-RDP Versión 2.0\main.py"
```

## Atajos de teclado

- `Ctrl + B`: Desplegar / contraer el menú lateral
- `Ctrl + N`: Agregar nueva conexión RDP
- `Ctrl + F`: Enfocar el buscador global

## Nota sobre monitoreo remoto (WMI / WinRM)

Para monitorear CPU, RAM y discos en un servidor Windows remoto sin instalar agentes, asegurate de usar credenciales con permisos de administrador y tener habilitado WMI o WinRM en el equipo destino:

```powershell
Enable-PSRemoting -Force
```

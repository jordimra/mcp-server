# Proposal

## Why

Actualmente el servidor MCP y su instalador asumen rutas fijas bajo `/opt` (`/opt/mcp-server`, `/opt/ellazobot`, `/opt/proyectos`), lo que impide clonar el repositorio con `git clone` y ejecutarlo directamente desde cualquier ubicación o entorno. Eliminar esta dependencia permite desplegar y ejecutar el servicio de forma portable desde el directorio donde se clone o lance, manteniendo la seguridad mediante configuración explícita.

## What Changes

- **Rutas por defecto dinámicas en Python**:
  - `app/memory.py`: `MCP_DB_PATH` pasará a tomar por defecto `<directorio_base>/data/memory.db` (relativo al directorio del proyecto/ejecución) en lugar de `/opt/mcp-server/data/memory.db`.
  - `app/filesystem.py`: `MCP_ALLOWED_ROOTS` pasará a tomar por defecto el directorio de ejecución/proyecto actual cuando no esté definido, en lugar de `/opt/ellazobot:/opt/mcp-server:/opt/proyectos`. **BREAKING** para despliegues que dependían de las tres rutas `/opt/*` sin definir `MCP_ALLOWED_ROOTS`.
- **Instalador y unidad systemd portables**:
  - `install.sh` detectará automáticamente `APP_DIR` a partir de la ubicación del propio script, generará `/etc/systemd/system/mcp-server.service` (o sustituirá las rutas desde plantilla) con `WorkingDirectory`, `ExecStart` y `ReadWritePaths` apuntando a la ruta real de instalación y a las raíces configuradas, y no exigirá `/opt/ellazobot` ni `/opt/proyectos` si se usan otras raíces.
  - `mcp-server.service` pasará a ser una plantilla o referencia parametrizada (sin `/opt/mcp-server` fijo como única opción).
- **Documentación de ejecución y creación del servicio**:
  - Actualizar `README.md` y `AGENTS.md` para explicar cómo clonar (`git clone`), ejecutar manualmente desde cualquier ruta y crear/instalar el servicio systemd adaptado a la ruta elegida.

### Fuera de alcance

- Cambios en las herramientas MCP (`memory_*`, `fs_*`), en la autenticación Bearer (`/mcp`, `/healthz`) o en el esquema SQLite.
- Soporte para servicios nativos de Windows (NSSM/Task Scheduler); la creación del servicio documentada sigue orientada a Linux/systemd.
- Migración automática de bases de datos existentes en `/opt/mcp-server/data/memory.db`.

## Capabilities

### New Capabilities

<!-- Ninguna capacidad nueva; se modifican capacidades existentes. -->

### Modified Capabilities

- `shared-memory`: Cambiar la ruta por defecto de `MCP_DB_PATH` para que derive del directorio de ejecución/proyecto en lugar de `/opt/mcp-server/data/memory.db`.
- `filesystem-access`: Cambiar el valor por defecto de `MCP_ALLOWED_ROOTS` para que use el directorio de ejecución/proyecto en lugar de `/opt/ellazobot:/opt/mcp-server:/opt/proyectos`.
- `deployment-and-service`: Adaptar `install.sh`, `mcp-server.service` y la documentación para instalar y registrar el servicio systemd desde cualquier directorio clonado con `git clone`.

## Impact

- **Código afectado**: `app/memory.py`, `app/filesystem.py`, `install.sh`, `mcp-server.service`.
- **Documentación afectada**: `README.md`, `AGENTS.md`.
- **Riesgos de seguridad y despliegue**:
  - *Exposición de rutas no deseadas*: Si `MCP_ALLOWED_ROOTS` toma por defecto el directorio del proyecto/ejecución, un usuario que ejecute el servidor desde `/` o `$HOME` sin configurar `MCP_ALLOWED_ROOTS` podría exponer más ficheros de los previstos; debe mitigarse usando la raíz del repositorio (no `cwd` arbitrario) o exigiendo configuración explícita en servicio, y documentando el riesgo.
  - *Compatibilidad con despliegues previos en `/opt`*: Quienes actualicen un entorno existente en `/opt/mcp-server` sin `MCP_ALLOWED_ROOTS` explícito perderán acceso a `/opt/ellazobot` y `/opt/proyectos` hasta definirlo en `/etc/mcp-server.env`.
  - *Permisos systemd (`ProtectHome=true`)*: Si el repositorio se clona dentro de `/home/<usuario>`, `mcp-server.service` con `ProtectHome=true` bloqueará el acceso al servicio systemd a menos que se ajuste o se documente dónde clonar / cómo configurar `ProtectHome`.

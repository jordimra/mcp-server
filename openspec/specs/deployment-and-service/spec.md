# Especificación: Despliegue y servicio systemd

## Purpose

Describe el comportamiento observado del instalador (`install.sh`) y la unidad systemd (`mcp-server.service`) para Ubuntu 24.04.

## Requirements

### Requirement: Prerrequisitos del instalador

`install.sh` MUST ejecutarse como `root` (`EUID == 0`), determinar automáticamente `APP_DIR` a partir del directorio donde reside el propio script (`git clone` en cualquier ruta) y verificar que existan todas las rutas configuradas en `MCP_ALLOWED_ROOTS` (por defecto únicamente `APP_DIR`), abortando con código distinto de cero si alguna no existe.

#### Scenario: Ejecución sin privilegios root
- **WHEN** se ejecuta `install.sh` con un usuario no root
- **THEN** el script muestra un mensaje de error en stderr y termina con código `1`

#### Scenario: Ejecución desde un directorio clonado fuera de /opt
- **WHEN** se clona el repositorio en una ruta arbitraria (por ejemplo `/srv/mcp-server`) y se ejecuta `sudo ./install.sh` sin definir rutas en `/opt`
- **THEN** el instalador toma `/srv/mcp-server` como `APP_DIR` y `MCP_ALLOWED_ROOTS` por defecto

### Requirement: Provisión de usuario, ACLs, entorno virtual y token

`install.sh` MUST crear el usuario `mcpserver` si no existe, añadirlo al grupo `docker` cuando dicho grupo exista en el sistema (emitiendo una advertencia en caso contrario), crear `APP_DIR/data` y `APP_DIR/logs`, aplicar ACLs (`setfacl`) sobre `APP_DIR` y las raíces configuradas, instalar dependencias en `APP_DIR/.venv`, y generar `/etc/mcp-server.env` con permisos `600`, `MCP_DB_PATH=$APP_DIR/data/memory.db`, `MCP_ALLOWED_ROOTS` y un `MCP_BEARER_TOKEN` aleatorio si no existe previamente.

#### Scenario: Instalación inicial sin fichero de entorno previo
- **WHEN** `/etc/mcp-server.env` no existe al ejecutar `install.sh`
- **THEN** se crea `/etc/mcp-server.env` con permisos `600`, `MCP_DB_PATH=$APP_DIR/data/memory.db`, `MCP_ALLOWED_ROOTS` y un `MCP_BEARER_TOKEN` generado con `openssl rand -hex 32`

#### Scenario: Host con grupo docker presente
- **WHEN** se ejecuta `install.sh` en un sistema donde existe el grupo `docker`
- **THEN** el usuario `mcpserver` queda añadido al grupo `docker`

#### Scenario: Host sin grupo docker presente
- **WHEN** se ejecuta `install.sh` en un sistema donde aún no existe el grupo `docker`
- **THEN** el instalador completa la instalación sin fallar y muestra una advertencia indicando que las herramientas Docker requerirán configurar el grupo `docker`

### Requirement: Endurecimiento del servicio systemd

`install.sh` MUST generar `/etc/systemd/system/mcp-server.service` desde la plantilla `mcp-server.service` sustituyendo `WorkingDirectory`, `ExecStart`, `ReadWritePaths` y la configuración de grupo suplementario `docker` (`SupplementaryGroups=docker` cuando el grupo exista), manteniendo `mcpserver:mcpserver`, `EnvironmentFile=/etc/mcp-server.env`, `Restart=on-failure` y aislamiento systemd (ajustando `ProtectHome` si alguna ruta cuelga de `/home/`).

#### Scenario: Arranque y reinicio automático del servicio
- **WHEN** el proceso `app.server` termina con fallo
- **THEN** systemd lo reinicia tras `RestartSec=5` segundos manteniendo las restricciones de `ReadWritePaths`

#### Scenario: Generación de unidad systemd con ruta dinámica
- **WHEN** `install.sh` instala el servicio desde `APP_DIR`
- **THEN** `/etc/systemd/system/mcp-server.service` contiene `WorkingDirectory=<APP_DIR>`, `ExecStart=<APP_DIR>/.venv/bin/python -m app.server` y `ReadWritePaths` con `<APP_DIR>` y las raíces configuradas

#### Scenario: Unidad systemd con acceso al socket Docker
- **WHEN** el grupo `docker` existe durante la ejecución de `install.sh`
- **THEN** `/etc/systemd/system/mcp-server.service` incluye `SupplementaryGroups=docker` para permitir la comunicación con `/var/run/docker.sock`

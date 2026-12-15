# Especificación: Despliegue y servicio systemd

## Purpose

Describe el comportamiento observado del instalador (`install.sh`) y la unidad systemd (`mcp-server.service`) para Ubuntu 24.04.

## Requirements

### Requirement: Prerrequisitos del instalador

`install.sh` MUST ejecutarse como `root` (`EUID == 0`) y verificar que existan `/opt/ellazobot`, `/opt/proyectos` y `/opt/mcp-server`, abortando con código distinto de cero si falta alguno.

#### Scenario: Ejecución sin privilegios root
- **WHEN** se ejecuta `install.sh` con un usuario no root
- **THEN** el script muestra un mensaje de error en stderr y termina con código `1`

### Requirement: Provisión de usuario, ACLs, entorno virtual y token

`install.sh` MUST crear el usuario de sistema `mcpserver` si no existe, crear `data/` y `logs/`, aplicar ACLs recursivas (`setfacl`) para `mcpserver` sobre los tres directorios autorizados, instalar dependencias en `/opt/mcp-server/.venv` desde `requirements.txt`, y generar `/etc/mcp-server.env` con permisos `600` y un `MCP_BEARER_TOKEN` aleatorio de 32 bytes en hex si el fichero no existe previamente.

#### Scenario: Instalación inicial sin fichero de entorno previo
- **WHEN** `/etc/mcp-server.env` no existe al ejecutar `install.sh`
- **THEN** se crea `/etc/mcp-server.env` con permisos `600` y un `MCP_BEARER_TOKEN` generado con `openssl rand -hex 32`

### Requirement: Endurecimiento del servicio systemd

`mcp-server.service` MUST ejecutar `/opt/mcp-server/.venv/bin/python -m app.server` como `mcpserver:mcpserver` cargando `/etc/mcp-server.env`, con `Restart=on-failure` y aislamiento systemd (`NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=true`, `ReadWritePaths=/opt/mcp-server /opt/ellazobot /opt/proyectos`).

#### Scenario: Arranque y reinicio automático del servicio
- **WHEN** el proceso `app.server` termina con fallo
- **THEN** systemd lo reinicia tras `RestartSec=5` segundos manteniendo las restricciones de `ReadWritePaths`

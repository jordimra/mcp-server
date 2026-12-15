# Proposal

## Why

La herramienta `docker_compose` actual solo admite `ps`, `up` (`docker compose up -d`), `down` y `logs`. Cuando un cliente MCP actualiza código de un proyecto con `git_repo(operation="pull")`, no puede reconstruir la imagen ni forzar la recreación de los contenedores, obligando al operador a ejecutar manualmente `docker compose build` y `docker compose up -d --force-recreate` por SSH.

## What Changes

- Ampliar `docker_compose` en `app/docker_tools.py` y `app/server.py` para soportar:
  - La nueva operación `build` (`docker compose build [services...]`).
  - El parámetro opcional `build: bool = False` en `up` (añade `--build` a `docker compose up -d`).
  - El parámetro opcional `force_recreate: bool = False` en `up` (añade `--force-recreate` a `docker compose up -d`).
- Definir un timeout ampliado para operaciones de construcción de imágenes (`BUILD_TIMEOUT_SECONDS`, por ejemplo 300 s) manteniendo `shell=False`, truncado de salida y auditoría.
- Añadir pruebas unitarias y de servidor en `tests/test_docker_tools.py` y `tests/test_docker_server.py`, y actualizar la documentación en `README.md`.

### Fuera de alcance

- `docker build` independiente fuera de un proyecto Docker Compose.
- Argumentos libres de build (`--build-arg`, `--secret`, `--ssh`) o caché personalizada (`--no-cache`).
- Comprobaciones HTTP en el host (`curl localhost:...`); para verificar salud dentro de un contenedor sigue usándose `docker_exec`.

### Riesgos de seguridad y despliegue

- **Consumo de recursos y duración de builds**: reconstruir imágenes desde `docker compose` consume CPU, memoria, red y espacio en disco en el host Ubuntu, y un build muy pesado puede superar el timeout configurado. Se mitiga acotando el timeout (300 s), ejecutando en `asyncio.to_thread(...)` para no bloquear el servidor MCP y truncando la salida a 64 KiB.
- **Sustitución de contenedores en marcha**: `force_recreate=True` detiene y recrea contenedores activos incluso sin cambios de imagen, lo que provoca una breve interrupción del servicio recreado.

## Capabilities

### New Capabilities
<!-- Ninguna -->

### Modified Capabilities
- `docker-management`: Se amplían las operaciones de Docker Compose para incluir `build` y las opciones `build` y `force_recreate` en `up`, con timeout ampliado para construcción de imágenes.

## Impact

- Código modificado: `app/docker_tools.py`, `app/server.py`, `README.md`.
- Tests modificados: `tests/test_docker_tools.py`, `tests/test_docker_server.py`.
- Sin cambios en dependencias (`requirements.txt`), `install.sh` ni `mcp-server.service`.

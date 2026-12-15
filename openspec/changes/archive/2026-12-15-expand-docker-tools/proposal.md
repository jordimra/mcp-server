# Proposal

## Why

Las herramientas Docker actuales del servidor MCP (`docker_container`, `docker_run`, `docker_exec`, `docker_image`, `docker_compose`) están demasiado limitadas para flujos reales de desarrollo, diagnóstico y despliegue: `docker_image` no permite construir imágenes (`build`), inspeccionarlas ni etiquetarlas; `docker_compose` carece de `build`, `up --build` y operaciones de ciclo de vida habituales (`pull`, `restart`, `stop`, `start`, `rm`, `exec`); `docker_container`, `docker_run` y `docker_exec` omiten diagnósticos y parámetros comunes; y no existe soporte para gestionar redes ni volúmenes Docker.

## What Changes

- **Ampliar `docker_image`**:
  - Añadir operación `build` con `context_dir` (directorio absoluto existente en el host), `tag`, `dockerfile` opcional, `build_args` (`dict[str, str]`), `no_cache`, `pull`, `target` y `timeout` configurable (hasta 600 s).
  - Añadir operaciones `inspect`, `tag` (con `source` y `target`) y `prune` (exigiendo `force=True` explícito).
  - Permitir `timeout` configurable en `pull` y `build`.
- **Ampliar `docker_compose`**:
  - Añadir operaciones `build`, `pull`, `restart`, `stop`, `start`, `rm` (exigiendo `force=True` explícito para `rm -f`) y `exec` (ejecución no interactiva con `service` y `command: list[str]`).
  - Añadir parámetros opcionales en `up`: `build=False` (`--build`), `force_recreate=False` (`--force-recreate`) y `remove_orphans=False` (`--remove-orphans`).
  - Añadir parámetros opcionales en `build`: `no_cache=False`, `pull=False` y `timeout` configurable (hasta 600 s).
- **Añadir `docker_network`**:
  - Operaciones `ls`, `inspect`, `create` (con `driver`, `subnet`, `internal`), `rm` y `prune` (exigiendo `force=True` explícito).
- **Añadir `docker_volume`**:
  - Operaciones `ls`, `inspect`, `create` (con `driver`, `labels`), `rm` (con `force=False` opcional) y `prune` (exigiendo `force=True` explícito).
- **Ampliar `docker_container`, `docker_run` y `docker_exec`**:
  - `docker_container`: añadir operaciones de diagnóstico `stats` (`--no-stream`), `top` y `diff`; añadir `since` y `timestamps` opcionales para `logs`.
  - `docker_run`: añadir `restart` (política validada: `no`, `always`, `unless-stopped`, `on-failure`), `labels` (`dict[str, str]`), `hostname`, `user` y `timeout` configurable.
  - `docker_exec`: añadir `timeout` configurable (hasta 600 s).
- **Fuera de alcance**:
  - Operaciones de registro remoto con credenciales (`docker login`, `docker push`), Docker Swarm (`swarm`, `service`, `stack`), gestión de `context`/`plugin`, sesiones interactivas con TTY (`-it`), paso de flags libres en texto plano y ejecución con `shell=True`.
- **Riesgos de seguridad y despliegue**:
  - `docker build` sobre cualquier directorio absoluto existente del host permite a BuildKit leer ese contexto y ejecutar pasos `RUN` durante la compilación; combinado con la pertenencia de `mcpserver` al grupo `docker` (equivalente a privilegios root en el host), refuerza el requisito de exponer el servicio únicamente en la LAN de confianza con Bearer Auth obligatorio.
  - Compilaciones concurrentes o repetidas con `timeout` de hasta 600 s pueden consumir CPU, memoria y espacio en disco (capas intermedias/caché), mitigado mediante timeouts acotados, truncado de salida (`MAX_OUTPUT_BYTES`) y `prune` explícito.

## Capabilities

### New Capabilities

<!-- Sin capacidades nuevas independientes: todas las capacidades Docker se consolidan en docker-management. -->

### Modified Capabilities

- `docker-management`: Se amplían los requisitos de gestión de imágenes (`build`, `inspect`, `tag`, `prune`), Compose (`build`, `up --build`, `pull`, `restart`, `stop`, `start`, `rm`, `exec`), contenedores (`stats`, `top`, `diff`, `since`/`timestamps` en `logs`, opciones de `run` y `timeout` configurable) y se incorporan requisitos para redes (`docker_network`) y volúmenes (`docker_volume`), manteniendo `shell=False`, validación estricta, timeouts acotados y auditoría.

## Impact

- Código de aplicación: `app/docker_tools.py` y `app/server.py` (nuevas herramientas `docker_network`, `docker_volume` y ampliación de las 5 existentes).
- Tests: `tests/test_docker_tools.py` y `tests/test_docker_server.py`.
- Documentación: `README.md` y `AGENTS.md` (catálogo de herramientas Docker y flags destructivos).

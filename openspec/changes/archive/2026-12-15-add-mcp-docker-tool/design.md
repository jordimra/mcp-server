# Design

## Context

El servidor MCP (`app/server.py`) se ejecuta en Ubuntu 24.04 como servicio `systemd` bajo el usuario sin privilegios `mcpserver` (`mcp-server.service`), con autenticación Bearer estática y ejecución síncrona/subprocesos envuelta en `asyncio.to_thread(...)`. El patrón existente en `app/git_tools.py` encapsula un CLI del sistema con `subprocess.run(..., shell=False)`, validación estricta de entrada, timeouts, límite de bytes en salida, saneamiento de errores y registro de auditoría en `app/server.py`.

Para la motivación y alcance funcional completo, véase [proposal.md](proposal.md).

## Goals / Non-Goals

**Goals:**
- Exponer herramientas MCP tipadas y seguras para contenedores, `exec`, imágenes y Docker Compose sin añadir dependencias Python externas.
- Garantizar que toda invocación al binario `docker` use `shell=False`, listas explícitas de argumentos, timeouts diferenciados y truncado de salida.
- Habilitar el acceso del usuario `mcpserver` al socket `/var/run/docker.sock` desde `install.sh` y `mcp-server.service` sin romper instalaciones donde Docker aún no esté presente.
- Auditar cada llamada con operación, objetivo, resultado, duración y cliente autenticado.

**Non-Goals:**
- Implementar un cliente HTTP directo contra el socket Docker o añadir `docker-py` a `requirements.txt`.
- Soportar sesiones interactivas TTY/PTY o streaming bidireccional.
- Modificar las reglas de `MCP_ALLOWED_ROOTS` de `app/filesystem.py`.

## Decisions

### 1. Invocación mediante CLI `docker` (`subprocess.run(..., shell=False)`)
- **Decisión**: Ejecutar el binario `docker` (y `docker compose`) con `subprocess.run` y `shell=False`, siguiendo el patrón de `app/git_tools.py`.
- **Alternativas consideradas**: Usar el SDK oficial `docker` (`docker-py`). Descartado porque introduce dependencias nuevas, no cubre de serie `docker compose` v2 (plugin CLI) y obliga a mantener dos modelos de error y timeout distintos.

### 2. División en herramientas MCP cohesivas por dominio
- **Decisión**: Registrar cinco herramientas en `app/server.py` en lugar de una única herramienta genérica:
  1. `docker_container(operation, target, all=False, tail=100, force=False, timeout=None)`: cubre `ps`, `inspect`, `logs`, `start`, `stop`, `restart`, `rm`.
  2. `docker_run(image, name=None, command=None, ports=None, env=None, volumes=None, detach=True, remove=False, network=None, workdir=None)`: creación y arranque estructurado de contenedores.
  3. `docker_exec(container, command, workdir=None, user=None, env=None)`: ejecución no interactiva (`command: list[str]`), sin `-i` ni `-t`.
  4. `docker_image(operation, target=None, force=False)`: cubre `images`, `pull`, `rmi`.
  5. `docker_compose(operation, project_dir, services=None, tail=100, volumes=False)`: cubre `compose_ps` (`ps`), `compose_up` (`up -d`), `compose_down` (`down`), `compose_logs` (`logs`).
- **Racional**: Los modelos LLM rellenan con mucha mayor precisión esquemas JSON pequeños con parámetros tipados (`Literal[...]`, `list[str]`, `dict[str, str]`) que una única herramienta con decenas de parámetros mutuamente excluyentes.

### 3. Validación de entradas y banderas explícitas para acciones destructivas
- **Decisión**:
  - Validar nombres/IDs de contenedor e imagen como cadenas no vacías sin caracteres de control ni espacios indebidos (y que no comiencen por `-` para evitar inyección de flags en el CLI).
  - En `docker_exec`, exigir `command` como `list[str]` no vacía; rechazar cadenas planas.
  - En `docker_container(..., operation="rm")` y `docker_image(..., operation="rmi")`, no pasar `-f` salvo que `force=True`.
  - En `docker_compose(..., operation="down")`, no pasar `-v` salvo que `volumes=True`.
  - En `docker_compose`, validar que `project_dir` sea una ruta absoluta existente y contenga al menos uno de `compose.yaml`, `compose.yml`, `docker-compose.yaml` o `docker-compose.yml`. Se permite cualquier ruta absoluta válida en el host (mismo criterio que `git_repo`), sin acoplarlo a `MCP_ALLOWED_ROOTS`.

### 4. Timeouts y límites de salida
- **Decisión**:
  - Límite de salida: `65536` bytes (`64 KiB`), devolviendo `truncated: bool` cuando se excede, igual que `git_tools.py`.
  - `logs` y `compose_logs`: `tail` entero entre `1` y `1000` (por defecto `100`).
  - Timeouts: `30` segundos para operaciones locales/rápidas (`ps`, `inspect`, `logs`, `start`, `stop`, `restart`, `rm`, `exec`, `images`, `rmi`, `compose_ps`, `compose_logs`) y `120` segundos para operaciones de red o arranque de stacks (`pull`, `run`, `compose_up`, `compose_down`).

### 5. Acceso systemd al socket Docker
- **Decisión**: Añadir el marcador `__DOCKER_GROUP_LINE__` en `mcp-server.service`. En `install.sh`, comprobar `getent group docker`:
  - Si existe: ejecutar `usermod -aG docker "$SERVICE_USER"` y sustituir `__DOCKER_GROUP_LINE__` por `SupplementaryGroups=docker`.
  - Si no existe: sustituir `__DOCKER_GROUP_LINE__` por un comentario (`# docker group not present at install time`) y emitir una advertencia en consola.
- **Racional**: Evita que `systemd` falle al iniciar `mcp-server.service` en máquinas donde Docker aún no está instalado, manteniendo compatibilidad con `ProtectSystem=strict` y `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6` (el socket `/run/docker.sock` sigue accesible).

## Risks / Trade-offs

- **[Acceso equivalente a root vía socket Docker]** → Mitigado exigiendo `MCP_BEARER_TOKEN`, operando en LAN privada, evitando `shell=True`, exigiendo flags explícitos para acciones destructivas y registrando auditoría de cada llamada.
- **[Operaciones largas en `pull` o `compose_up` superando 120 s]** → Mitigado devolviendo un error claro de timeout sin bloquear el loop asyncio (`asyncio.to_thread`); si hiciera falta en el futuro puede hacerse configurable por variable de entorno sin cambiar la API MCP.
- **[Inyección de opciones CLI en argumentos posicionales]** → Mitigado rechazando identificadores de contenedor/imagen o nombres de servicio que empiecen por `-` y usando `--` cuando corresponda.

## Migration Plan

1. Desplegar el nuevo código y ejecutar `sudo ./install.sh` en el servidor Ubuntu donde Docker ya esté instalado.
2. Verificar que `id mcpserver` incluye el grupo `docker` y que `/etc/systemd/system/mcp-server.service` contiene `SupplementaryGroups=docker`.
3. Reiniciar el servicio (`systemctl restart mcp-server`) y validar `/healthz` más una llamada `docker_container(operation="ps")`.
4. **Rollback**: revertir los commits y volver a ejecutar `sudo ./install.sh` (y opcionalmente `gpasswd -d mcpserver docker` si se desea retirar el acceso al socket).

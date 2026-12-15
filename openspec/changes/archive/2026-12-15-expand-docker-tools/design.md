# Design

## Context

El servidor MCP ya expone cinco herramientas Docker (`docker_container`, `docker_run`, `docker_exec`, `docker_image`, `docker_compose`) implementadas en `app/docker_tools.py` y registradas en `app/server.py` mediante `asyncio.to_thread(...)` y `_docker_audited(...)`. Véase `proposal.md` para la motivación y `specs/docker-management/spec.md` para el contrato de comportamiento.

## Goals / Non-Goals

**Goals:**
- Ampliar las cinco herramientas existentes de forma retrocompatible (sin romper llamadas actuales) para cubrir `docker build`, `docker compose` completo (`build`, `up --build`, `pull`, `restart`, `stop`, `start`, `rm`, `exec`) y diagnósticos/opciones habituales de contenedores.
- Incorporar `docker_network` y `docker_volume` siguiendo exactamente el mismo modelo de operaciones cerradas, validación estricta y auditoría.
- Soportar timeouts de hasta `600` segundos para compilaciones (`build`) y operaciones largas.

**Non-Goals:**
- Autenticación con registries ni publicación de imágenes (`login`, `push`).
- Orquestación Swarm, gestión de plugins/contexts o sesiones interactivas con TTY (`-it`).
- Paso de argumentos CLI arbitrarios en texto plano o ejecución con `shell=True`.

## Decisions

### 1. Ampliación de herramientas existentes + 2 herramientas de recursos (`docker_network`, `docker_volume`)
- **Decisión**: Mantener las 5 herramientas actuales ampliando sus `Literal[...]` de `operation` y parámetros opcionales, y añadir `docker_network` y `docker_volume` en `app/server.py` y `app/docker_tools.py`.
- **Alternativa considerada**: Crear herramientas separadas como `docker_build` o `docker_compose_build`. Se descarta para no fragmentar el catálogo MCP y evitar duplicar lógica de auditoría y validación.

### 2. Resolución segura de `context_dir` y `dockerfile` en `docker_image(operation="build")`
- **Decisión**: Validar `context_dir` como directorio absoluto existente en el host (mismo criterio que `project_dir` en `docker_compose` y `git_repo`, sin acoplarlo a `MCP_ALLOWED_ROOTS`). Si se proporciona `dockerfile`, resolverlo respecto a `context_dir` (o aceptar ruta absoluta) y verificar mediante `Path.resolve().is_relative_to(context_dir.resolve())` que es un fichero existente dentro del contexto, rechazando escapes por `..` o enlaces simbólicos.
- **Alternativa considerada**: Restringir `context_dir` a `MCP_ALLOWED_ROOTS`. Se descarta por coherencia con `docker_compose` y porque los proyectos Docker del host suelen ubicarse fuera de la raíz del propio servidor MCP.

### 3. Política de timeouts escalonados hasta 600 s
- **Decisión**: Definir `FAST_TIMEOUT_SECONDS = 30`, `SLOW_TIMEOUT_SECONDS = 120` y `BUILD_TIMEOUT_SECONDS = 600`.
  - Lecturas y acciones rápidas (`ps`, `inspect`, `logs`, `stats`, `top`, `diff`, `start`, `stop`, `restart`, `rm`, `tag`, `network`, `volume`): `30 s` por defecto.
  - Operaciones de red/stack (`pull`, `run`, `up`, `down`): `120 s` por defecto.
  - Compilaciones (`image build`, `compose build`, `compose up` con `build=True`): `600 s` por defecto.
  - El parámetro opcional `timeout` se valida en el rango `[1, 600]`.
- **Alternativa considerada**: Timeout fijo de 120 s. Se descarta porque compilaciones reales de imágenes Python/Node superan con frecuencia los 2 minutos.

### 4. Validadores estructurados y prevención de inyección de flags
- **Decisión**:
  - `restart` en `docker_run`: lista cerrada `("no", "always", "unless-stopped", "on-failure")`.
  - `labels` y `build_args`: `dict[str, str]` con validación de claves sin `=`, espacios ni prefijo `-`, y valores sin caracteres de control.
  - `since`: cadena acotada sin espacios ni prefijo `-` (p. ej. `10m`, `1h`, o timestamp RFC3339).
  - `subnet` en `docker_network`: validada con `ipaddress.ip_network(value, strict=False)`.
  - `docker_compose(..., operation="exec")`: usa `docker compose exec -T <service> ...` (sin TTY) y valida `services` con exactamente 1 servicio o un parámetro `service` dedicado; para mantener la firma limpia y uniforme, añadir parámetro opcional `service: str | None = None` y `command: list[str] | None = None` en `docker_compose` (exigidos solo cuando `operation="exec"`).
  - Operaciones destructivas masivas (`prune` en `image`, `network`, `volume`, y `rm` en `compose`): exigen `force=True` explícito.

## Risks / Trade-offs

- **[Riesgo] `docker build` ejecuta instrucciones `RUN` arbitrarias presentes en el `Dockerfile` del contexto** → Mitigación: el servicio solo debe desplegarse en la LAN de confianza con Bearer Auth y el usuario `mcpserver` ya opera en el grupo `docker`; el parámetro `dockerfile` queda confinado al `context_dir`.
- **[Riesgo] Builds largos o repetidos consumen CPU, memoria y disco** → Mitigación: timeout máximo de 600 s, truncado de salida a `MAX_OUTPUT_BYTES` (64 KiB) y disponibilidad de `prune` controlado.
- **[Riesgo] Firma de `docker_image` y `docker_compose` con más parámetros opcionales** → Mitigación: todos los parámetros nuevos son opcionales con valores por defecto que preservan el comportamiento previo al 100 %.

## Migration Plan

1. Implementar los cambios en `app/docker_tools.py` y `app/server.py`.
2. Añadir cobertura unitaria y de servidor en `tests/test_docker_tools.py` y `tests/test_docker_server.py` (con `subprocess.run` mockeado).
3. Actualizar `README.md` y `AGENTS.md` con las nuevas herramientas y parámetros.
4. Ejecutar `pytest` completo en local y, tras desplegar en Ubuntu, reiniciar el servicio (`systemctl restart mcp-server`) y comprobar `/healthz` más una llamada autenticada.

# Design

## Context

`app/docker_tools.py` ya implementa `compose_operation(...)` con `COMPOSE_OPERATIONS = ("ps", "up", "down", "logs")` y `app/server.py` la expone como `docker_compose(...)`. Los flags específicos de una operación (como `volumes` en `down` o `force` en `rm`/`rmi`) se validan mediante `_validate_flag(...)`, rechazando su uso en operaciones donde no aplican.

Para la motivación, véase [proposal.md](proposal.md).

## Goals / Non-Goals

**Goals:**
- Permitir reconstruir imágenes (`build`) y recrear contenedores (`force_recreate`) de proyectos Compose desde `docker_compose` manteniendo la misma interfaz segura (`shell=False`, validación de servicios, truncado y auditoría).
- Usar un timeout ampliado para builds (`BUILD_TIMEOUT_SECONDS = 300`) sin afectar el timeout de operaciones rápidas.

**Non-Goals:**
- Exponer `docker build` fuera de Compose ni flags avanzados de build (`--build-arg`, `--no-cache`, `--platform`).

## Decisions

### 1. Reutilizar `docker_compose` frente a crear una herramienta nueva
- **Decisión**: Ampliar `docker_compose` añadiendo `"build"` a `COMPOSE_OPERATIONS` y los parámetros `build: bool = False` y `force_recreate: bool = False` (válidos únicamente con `operation="up"`).
- **Alternativas consideradas**: Crear una herramienta separada `docker_compose_build`. Descartado porque `up --build --force-recreate` combina ambos pasos en una sola invocación estándar de Compose y duplicaría la validación de `project_dir` y `services`.

### 2. Validación estricta de flags en `compose_operation`
- **Decisión**: Usar `_validate_flag(build, "build", op == "up", "up")` y `_validate_flag(force_recreate, "force_recreate", op == "up", "up")`, siguiendo el patrón existente de `volumes` en `down`.
- **Timeout**: `BUILD_TIMEOUT_SECONDS = 300` cuando `op == "build"` o cuando `op == "up"` y `build=True`; en caso contrario `SLOW_TIMEOUT_SECONDS = 120` para `up`/`down` y `FAST_TIMEOUT_SECONDS = 30` para `ps`/`logs`.

## Risks / Trade-offs

- **[Builds que superen 300 s]** → Mitigado devolviendo un error claro de timeout sin bloquear otros clientes; si hiciera falta en el futuro puede hacerse configurable por variable de entorno.
- **[Recreación innecesaria al usar `force_recreate=True`]** → El parámetro es `False` por defecto; solo se aplica `--force-recreate` cuando el cliente lo solicita explícitamente.

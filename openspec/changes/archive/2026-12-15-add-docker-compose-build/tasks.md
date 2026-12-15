# Tasks

## 1. Ampliación de Compose en `app/docker_tools.py`

- [x] 1.1 Añadir `BUILD_TIMEOUT_SECONDS = 300` y `"build"` a `COMPOSE_OPERATIONS` en `app/docker_tools.py`, junto con los parámetros `build: Any = False` y `force_recreate: Any = False` en `compose_operation(...)`, validándolos con `_validate_flag(..., op == "up", "up")` y construyendo `docker compose build` o `docker compose up -d [--build] [--force-recreate]`. Verificar en `tests/test_docker_tools.py` que se generan los argumentos y timeouts esperados y se rechazan `build`/`force_recreate` fuera de `up`.

## 2. Exposición MCP y documentación (`app/server.py`, `README.md`)

- [x] 2.1 Actualizar `docker_compose` en `app/server.py` para aceptar `operation: Literal["ps", "build", "up", "down", "logs"]`, `build: bool = False` y `force_recreate: bool = False`, y actualizar su docstring y `README.md`. Verificar en `tests/test_docker_server.py` que las llamadas autenticadas a `docker_compose` con `operation="build"` y `operation="up"` (`build=True`, `force_recreate=True`) funcionan con `docker` mockeado.

## 3. Verificación en entorno aislado

- [x] 3.1 Ejecutar la suite completa de tests (`pytest`) en el entorno virtual local y confirmar que todos los tests pasan antes de desplegar en el servidor Ubuntu.

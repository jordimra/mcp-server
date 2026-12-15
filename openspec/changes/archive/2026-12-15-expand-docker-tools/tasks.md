# Tasks

## 1. Validadores base, timeouts y operaciones de contenedor

- [x] 1.1 Ampliar constantes y validadores en `app/docker_tools.py` (`BUILD_TIMEOUT_SECONDS = 600`, `_validate_timeout` en `[1, 600]` con `default` configurable, `_validate_since`, `_validate_restart_policy`, `_validate_kv_dict` para `labels`/`build_args`, `_validate_subnet` y `_resolve_build_context` con confinamiento de `dockerfile`). Verificar mediante tests unitarios en `tests/test_docker_tools.py` que se rechazan valores fuera de rango, caracteres de control, escapes por `..`/symlink y políticas `restart` no admitidas.
- [x] 1.2 Ampliar `container_operation` (`stats`, `top`, `diff`, más `since` y `timestamps` en `logs`), `run_container` (`restart`, `labels`, `hostname`, `user`, `timeout`) y `exec_container` (`timeout`) en `app/docker_tools.py`. Verificar en `tests/test_docker_tools.py` (con `subprocess.run` mockeado) la construcción exacta de argumentos y el respeto al `timeout` configurado.

## 2. Imágenes (`build`, `inspect`, `tag`, `prune`) y Docker Compose completo

- [x] 2.1 Ampliar `image_operation` en `app/docker_tools.py` para soportar `build` (`context_dir`, `tag`, `dockerfile`, `build_args`, `no_cache`, `pull`, `target`, `timeout`), `inspect`, `tag` (`source` y `target`) y `prune` (exigiendo `force=True` explícito), además de `timeout` en `pull`. Verificar en `tests/test_docker_tools.py` con directorios temporales aislados que `build` confina `dockerfile` al contexto, aplica `timeout=600` por defecto y que `prune` falla sin `force=True`.
- [x] 2.2 Ampliar `compose_operation` en `app/docker_tools.py` para soportar `build` (`no_cache`, `pull`, `timeout`), `pull`, `restart`, `stop`, `start`, `rm` (exigiendo `force=True`), `exec` (`service` y `command: list[str]` con `-T`), y los flags `build`, `force_recreate` y `remove_orphans` en `up`. Verificar en `tests/test_docker_tools.py` con proyectos Compose temporales aislados la lista exacta de argumentos, el rechazo de `rm` sin `force=True` y el rechazo de cadenas planas en `exec`.

## 3. Redes y volúmenes Docker

- [x] 3.1 Implementar `network_operation` (`ls`, `inspect`, `create` con `driver`, `subnet`, `internal`, `rm`, `prune` con `force=True`) y `volume_operation` (`ls`, `inspect`, `create` con `driver`, `labels`, `rm`, `prune` con `force=True`) en `app/docker_tools.py`. Verificar en `tests/test_docker_tools.py` (mockeando `subprocess.run`) las validaciones de CIDR, flags destructivos y construcción de comandos.

## 4. Registro MCP en `app/server.py` y documentación

- [x] 4.1 Actualizar las firmas MCP de `docker_container`, `docker_run`, `docker_exec`, `docker_image` y `docker_compose` y registrar `docker_network` y `docker_volume` en `app/server.py` envueltas en `_docker_audited(...)`. Verificar en `tests/test_docker_server.py` (en entorno aislado con token Bearer de prueba y `docker` mockeado) que las 7 herramientas responden correctamente, registran auditoría sin exponer tokens y rechazan peticiones sin autenticación (`401`).
- [x] 4.2 Actualizar el catálogo de herramientas Docker y los flags destructivos en `README.md` y `AGENTS.md` para reflejar los nuevos parámetros, operaciones y timeouts. Verificar que todas las firmas documentadas coinciden con `app/server.py`.

## 5. Verificación integrada en entorno aislado

- [x] 5.1 Ejecutar la suite completa de tests (`pytest`) en el entorno virtual local aislado y confirmar que todos los tests (`test_docker_*`, `test_git_*`, `test_portable_paths` y el resto de la suite) pasan sin fallos ni advertencias de validación antes de desplegar en el servidor Ubuntu de producción.

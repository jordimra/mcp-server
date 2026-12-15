# Tasks

## 1. Módulo base de Docker y gestión de contenedores (`app/docker_tools.py`)

- [x] 1.1 Crear `app/docker_tools.py` con la clase `DockerToolError`, helper `_docker(args, timeout, cwd=None)` usando `subprocess.run(..., shell=False)`, truncado de salida a `65536` bytes con indicador `truncated`, saneamiento de errores y validadores de identificadores (rechazo de cadenas vacías o prefijadas con `-`). Verificar con tests unitarios en `tests/test_docker_tools.py` que validan errores de entrada, timeout y truncado con `subprocess.run` mockeado.
- [x] 1.2 Implementar `container_operation(operation, target=None, all=False, tail=100, force=False, timeout=None)` para `ps`, `inspect`, `logs`, `start`, `stop`, `restart` y `rm` (exigiendo `force=True` para pasar `-f` y acotando `tail` a `[1, 1000]`). Verificar en `tests/test_docker_tools.py` que cada operación construye la lista exacta de argumentos y rechaza valores fuera de rango.

## 2. Ejecución no interactiva (`exec`), arranque (`run`), imágenes y Compose

- [x] 2.1 Implementar `run_container(...)` y `exec_container(container, command, workdir=None, user=None, env=None)` en `app/docker_tools.py`, exigiendo en `exec` una lista no vacía `command: list[str]` sin TTY ni `shell=True`. Verificar en `tests/test_docker_tools.py` el rechazo de cadenas planas o listas vacías y la construcción correcta de flags (`-d`, `-p`, `-e`, `-v`, `--rm`, `--network`, `-w`, `-u`).
- [x] 2.2 Implementar `image_operation(operation, target=None, force=False)` (`images`, `pull`, `rmi`) y `compose_operation(operation, project_dir, services=None, tail=100, volumes=False)` (`ps`, `up`, `down`, `logs`) validando que `project_dir` sea un directorio absoluto existente con fichero Compose. Verificar en `tests/test_docker_tools.py` con directorios temporales aislados que se rechazan rutas inválidas y que `volumes=True` controla `-v` en `down`.

## 3. Exposición de herramientas MCP y auditoría (`app/server.py`)

- [x] 3.1 Registrar en `app/server.py` las herramientas `docker_container`, `docker_run`, `docker_exec`, `docker_image` y `docker_compose` envueltas en `asyncio.to_thread(...)` con registro de auditoría estructurado (operación, objetivo, resultado, `duration_ms` y `client`). Verificar en `tests/test_docker_server.py` mediante peticiones HTTP/MCP autenticadas en entorno aislado (token Bearer de prueba y `docker` mockeado) que las 5 herramientas responden y rechazan peticiones sin token (`401`).
- [x] 3.2 Documentar las nuevas herramientas Docker, parámetros, flags destructivos y requisitos de grupo `docker` en `README.md` y `AGENTS.md`. Verificar que las firmas y ejemplos coinciden con `app/server.py`.

## 4. Despliegue systemd y acceso al socket Docker (`install.sh`, `mcp-server.service`)

- [x] 4.1 Actualizar `mcp-server.service` con el marcador `__DOCKER_GROUP_LINE__` y `install.sh` para comprobar `getent group docker`, añadir `mcpserver` al grupo `docker` cuando exista (`usermod -aG docker`) y sustituir el marcador por `SupplementaryGroups=docker` (o comentario con advertencia si no existe). Verificar en entorno aislado con comprobación de sintaxis (`bash -n install.sh`) y validación de sustitución de plantilla sobre un fichero temporal sin tocar `/etc/systemd/system/`.

## 5. Verificación integral en entorno aislado

- [x] 5.1 Ejecutar la suite completa de tests (`pytest`) en el entorno virtual local y confirmar que todos los tests existentes (`test_git_*`, `test_portable_paths`) y los nuevos (`test_docker_*`) pasan sin fallos antes de desplegar en el servidor Ubuntu de producción.

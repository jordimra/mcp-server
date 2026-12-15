# Design: add-mcp-git-tool

## Context

Este diseño adapta la incorporación de la herramienta Git a la arquitectura y convenciones observadas en el repositorio (`app/server.py`, `app/filesystem.py`, `app/memory.py`, `mcp-server.service`, `install.sh`, `.env.example` y `tests/test_portable_paths.py`). Ver [proposal.md](proposal.md) para la motivación y el alcance.

### Convenciones observadas en el código existente

1. **Registro de herramientas (`app/server.py`)**:
   - El servidor instancia `mcp = MCPServer("ubuntu-shared-tools", ...)` (línea 21) y registra herramientas mediante `@mcp.tool()` agrupadas por dominio con prefijo (`memory_*` en líneas 26-59 y `fs_*` en líneas 64-109).
   - `app/server.py` actúa como capa fina de registro y transporte, delegando la lógica de negocio a módulos dedicados (`from . import filesystem, memory` en línea 13).
2. **Autenticación y transporte (`app/server.py`)**:
   - `main()` (líneas 155-175) exige `MCP_BEARER_TOKEN` de al menos 32 caracteres, crea `mcp_app = mcp.streamable_http_app(streamable_http_path="/mcp", json_response=True, stateless_http=True, host=host)` y lo envuelve con `BearerAuthMiddleware(mcp_app, token)` (línea 170).
   - `BearerAuthMiddleware` (líneas 112-153) deja abierto `GET /healthz` y exige en `/mcp` la cabecera `Authorization: Bearer <token>` validada en tiempo constante con `hmac.compare_digest`, respondiendo `401` en caso contrario.
3. **Configuración y logging (`app/server.py`, `app/filesystem.py`, `.env.example`)**:
   - La configuración se lee dinámicamente desde `os.environ` (p. ej. `filesystem.allowed_roots()` en `app/filesystem.py` líneas 13-22), lo que facilita su prueba aislada con `patch.dict(os.environ, ..., clear=True)`.
   - El logging usa `logging.getLogger("mcp-server")` configurado con `MCP_LOG_LEVEL` (`app/server.py` líneas 15-19).
   - Los errores de validación y permisos en `app/filesystem.py` utilizan excepciones estándar (`ValueError`, `PermissionError`) con mensajes claros en español.
4. **Despliegue y aislamiento (`mcp-server.service`, `install.sh`)**:
   - El servicio systemd corre como usuario `mcpserver:mcpserver` con `ExecStart=__APP_DIR__/.venv/bin/python -m app.server`, `EnvironmentFile=/etc/mcp-server.env`, `ProtectSystem=strict`, `NoNewPrivileges=true` y `ReadWritePaths=__READ_WRITE_PATHS__`.
5. **Tests (`tests/test_portable_paths.py`)**:
   - Se utiliza `unittest.TestCase` con `tempfile.TemporaryDirectory` y `unittest.mock.patch.dict(os.environ, ...)`.

## Goals / Non-Goals

**Goals:**
- Introducir un módulo `app/git_tools.py` desacoplado de `app/server.py` que implemente validación, ejecución segura sin shell y saneado de errores/salidas.
- Exponer una única herramienta MCP (p. ej. `git_repo(operation, limit=...)`) o conjunto cerrado bajo `MCPServer` en `app/server.py`, protegida automáticamente por `BearerAuthMiddleware`.
- Garantizar auditoría por invocación (operación, resultado, duración en ms y cliente) sin exponer nunca el token Bearer.
- Mantener la testabilidad sin depender de `/root/frotzia` ni de red externa mediante repositorios temporales en `unittest`.

**Non-Goals:**
- No modificar `BearerAuthMiddleware`, `app/filesystem.py` ni `app/memory.py`.
- No añadir dependencias externas en `requirements.txt` (se usará `subprocess` de la biblioteca estándar de Python).
- No implementar ejecución automática periódica (cron/watcher) en esta fase salvo decisión explícita del usuario.

## Decisions

### 1. Diseño de la herramienta MCP y módulo dedicado (`app/git_tools.py`)
- **Decisión**: Crear `app/git_tools.py` siguiendo el patrón de `app/filesystem.py` y registrar en `app/server.py` una herramienta `git_repo(operation: Literal["status", "log", "pull"], limit: int | None = None, ctx: Context | None = None) -> dict[str, Any]` (o retorno estructurado equivalente).
- **Justificación**: Una única herramienta con `Literal["status", "log", "pull"]` cierra el esquema JSON-Schema expuesto al cliente MCP desde el propio contrato de la herramienta y centraliza validación, prechecks, auditoría y saneado en un único flujo.
- **Alternativas consideradas**: Registrar tres herramientas separadas (`git_status`, `git_log`, `git_pull`). Se descarta inicialmente porque el requisito pide exponer una herramienta con un conjunto cerrado de operaciones, aunque internamente `app/git_tools.py` tendrá funciones separadas por operación reutilizando un ejecutor común.

### 2. Configuración por variables de entorno
- **Decisión**: Definir en `.env.example` y leer dinámicamente en `app/git_tools.py`:
  - `MCP_GIT_REPO_PATH`: ruta absoluta al repositorio (en producción `/root/frotzia`). Sin valor por defecto silencioso si no se configura (fallo explícito de configuración), o configurable en tests.
  - `MCP_GIT_EXPECTED_REMOTE`: URL esperada del remoto configurado (p. ej. `origin`), obligatoria para validar antes de operar.
  - `MCP_GIT_REMOTE_NAME`: nombre del remoto a comprobar (por defecto `origin`).
  - `MCP_GIT_TIMEOUT_SECONDS`: timeout por comando (por defecto `15`, acotado p. ej. entre `1` y `60`).
  - `MCP_GIT_MAX_OUTPUT_BYTES`: límite de salida capturada/devuelta (por defecto `65536` bytes).
  - `MCP_GIT_LOG_DEFAULT_LIMIT` / `MCP_GIT_LOG_MAX_LIMIT`: límite por defecto (`10`) y máximo (`50`) para `log`.
- **Justificación**: Sigue exactamente el patrón de `MCP_ALLOWED_ROOTS` y `MCP_DB_PATH`, permitiendo probar con `patch.dict(os.environ, ...)` sin tocar `/root/frotzia`.
- **Alternativas consideradas**: Hardcodear `/root/frotzia` en el código. Descartado por romper la portabilidad documentada en `AGENTS.md` y dificultar las pruebas de integración con repositorios temporales.

### 3. Validación previa de repositorio y remoto antes de cada operación
- **Decisión**: Antes de ejecutar `status`, `log` o `pull`, ejecutar:
  1. Comprobación de que `MCP_GIT_REPO_PATH` está definido, es ruta absoluta, existe y es un directorio.
  2. `git -C <repo> rev-parse --is-inside-work-tree` (verificando salida `true`) y `git -C <repo> rev-parse --show-toplevel` (verificando que coincide con la ruta resuelta del repositorio configurado, evitando operar sobre un repo padre accidental).
  3. `git -C <repo> remote get-url <remote_name>` y comparación exacta (normalizando salto de línea final) contra `MCP_GIT_EXPECTED_REMOTE`.
- **Justificación**: Impide operar sobre un directorio incorrecto o un remoto manipulado. Comparar `--show-toplevel` evita que un subdirectorio sin `.git` propio herede el repositorio de un directorio superior.

### 4. Ejecución sin shell, argumentos fijos, timeout y límite de salida
- **Decisión**: Usar `subprocess.run(argv, cwd=repo_path, shell=False, capture_output=True, text=False, timeout=timeout, env=sanitized_env)` con:
  - `GIT_TERMINAL_PROMPT=0` en el entorno del subproceso para evitar bloqueos interactivos pidiendo credenciales.
  - Listas cerradas de argumentos por operación:
    - `status`: `["git", "-C", str(repo), "status", "--porcelain=v1", "--branch"]` (o `git status` estándar).
    - `log`: `["git", "-C", str(repo), "log", f"-n{effective_limit}", "--oneline", "--decorate=no"]` (validando `effective_limit` como entero entre `1` y `MCP_GIT_LOG_MAX_LIMIT`).
    - `pull`: `["git", "-C", str(repo), "pull", "--ff-only", remote_name]` (o `pull --ff-only`).
  - Lectura/truncado de `stdout` y `stderr` a `MCP_GIT_MAX_OUTPUT_BYTES` antes de decodificar UTF-8 (`errors="replace"`).
- **Justificación**: `shell=False` con lista de argumentos elimina la inyección de shell. Fijar `GIT_TERMINAL_PROMPT=0` evita que `git pull` quede colgado esperando entrada por TTY.

### 5. Identificación del cliente y auditoría sin secretos
- **Decisión**:
  - En `BearerAuthMiddleware` (`app/server.py`), la petición autenticada ya pasó `hmac.compare_digest`. Para registrar el cliente en auditoría sin exponer el token, se puede propagar mediante `contextvars.ContextVar` la IP origen (`scope.get("client")`) y/o una cabecera opcional no sensible (`x-client-id` o `user-agent` truncado) desde el middleware ASGI, además de `ctx.client_id` si el SDK MCP lo expone.
  - Emitir un log estructurado (p. ej. `log.info("git_tool operation=%s status=%s duration_ms=%d client=%s", ...)`). Nunca registrar cabeceras `Authorization` ni URLs con credenciales.
- **Justificación**: Como `stateless_http=True` está activo (`app/server.py` línea 167), un `ContextVar` fijado por petición en `BearerAuthMiddleware` es seguro para corrutinas concurrentes en `uvicorn`.

### 6. Saneado de errores
- **Decisión**: Capturar `subprocess.TimeoutExpired`, `OSError` y códigos de salida no nulos de `git` y mapearlos a mensajes de error claros en español (p. ej. fallo de fast-forward por divergencia, timeout agotado, repositorio/remoto inválido), redactando cualquier ocurrencia de la ruta raíz del repositorio o credenciales embebidas en URLs (`https://user:pass@...` -> `https://***@...`).
- **Justificación**: Cumple el requisito de devolver errores legibles sin filtrar rutas internas innecesarias ni `stderr` sensible.

## Risks / Trade-offs

- **[Permisos sobre `/root/frotzia` bajo systemd (`mcpserver`)]** → El usuario `mcpserver` con `ProtectSystem=strict` no puede acceder a `/root/frotzia` sin ajustar `ReadWritePaths` y permisos/ACLs de `/root` y `/root/frotzia`, o sin mover el repo a una ruta dedicada (p. ej. `/srv/frotzia` o `/opt/frotzia`). Se documentará en `proposal.md` y en las preguntas abiertas antes de implementar.
- **[Autenticación de `git pull` hacia el remoto]** → Si el remoto es privado por SSH/HTTPS, `mcpserver` necesitará una clave SSH o credencial propia configurada en su entorno; `GIT_TERMINAL_PROMPT=0` hará fallar limpiamente si falta.
- **[Truncado de salida en `git status` o `git log`]** → Limitar bytes puede cortar líneas largas; se devolverá un campo booleano `truncated: true/false` para que el cliente sepa si la salida fue acotada.
- **[Bloqueo breve del event loop si `subprocess.run` es síncrono]** → Al usar `asyncio.to_thread` desde un wrapper `async` o ejecutar con timeout corto (p. ej. 15s), se evita bloquear otras peticiones HTTP (`/healthz`, `memory_*`, `fs_*`) mientras dura un `git pull`. Se recomienda envolver la llamada bloqueante en `anyio.to_thread.run_sync` / `asyncio.to_thread` si el servidor atiende peticiones concurrentes.

# Tasks: add-mcp-git-tool

## 1. Configuración y módulo de validación Git (`app/git_tools.py`)

- [x] 1.1 Crear `app/git_tools.py` con lectura dinámica de variables de entorno (`MCP_GIT_REPO_PATH`, `MCP_GIT_EXPECTED_REMOTE`, `MCP_GIT_REMOTE_NAME`, `MCP_GIT_TIMEOUT_SECONDS`, `MCP_GIT_MAX_OUTPUT_BYTES`, `MCP_GIT_LOG_DEFAULT_LIMIT`, `MCP_GIT_LOG_MAX_LIMIT`) y actualizar `.env.example` con valores de ejemplo sin secretos; verificar mediante tests unitarios con `patch.dict(os.environ, ...)`.
- [x] 1.2 Implementar la validación estricta de operación (`status`, `log`, `pull`), límite de `log` (valor por defecto y máximo acotado) y rechazo de texto libre/argumentos arbitrarios; verificar con tests unitarios en `tests/test_git_tools.py` que cubran operaciones inválidas, límites fuera de rango y tipos incorrectos.
- [x] 1.3 Implementar el ejecutor `subprocess.run(..., shell=False)` con `GIT_TERMINAL_PROMPT=0`, timeout, truncado de salida por bytes y saneado de errores (sin filtrar rutas internas ni credenciales en URLs), además de la validación previa de repositorio Git (`--is-inside-work-tree`, `--show-toplevel`) y remoto esperado (`remote get-url`); verificar con tests unitarios de timeout, truncado y saneado.

## 2. Integración en el servidor MCP y auditoría (`app/server.py`)

- [x] 2.1 Registrar la herramienta MCP en `app/server.py` usando `@mcp.tool()` y `asyncio.to_thread` (o equivalente no bloqueante) delegando en `app/git_tools.py`, reutilizando `BearerAuthMiddleware` en `/mcp`; verificar mediante test HTTP/ASGI que `/mcp` sin token o con token inválido devuelve `401` y no ejecuta la herramienta.
- [x] 2.2 Añadir propagación de contexto de cliente desde `BearerAuthMiddleware` (IP origen y/o cabecera no sensible) y registro de auditoría en `log` (`operación`, `resultado`, `duración`, `cliente`) omitiendo siempre la cabecera `Authorization`; verificar mediante test con `assertLogs` que se registran los campos esperados y nunca aparece el token Bearer.

## 3. Pruebas de integración en entorno aislado y documentación

- [x] 3.1 Añadir pruebas de integración en `tests/test_git_tools.py` usando un repositorio Git remoto bare y un clon local en `tempfile.TemporaryDirectory` que verifiquen `status`, `log` (con límite), `pull --ff-only` exitoso y `pull --ff-only` rechazado ante divergencia sin modificar el repositorio; ejecutar `python -m unittest discover -s tests -v` en entorno aislado y confirmar 100% de éxito.
- [ ] 3.2 Documentar las nuevas variables de entorno y la herramienta en `AGENTS.md` / `README.md` y revisar requisitos de permisos/ACLs y `ReadWritePaths` en `mcp-server.service` e `install.sh` según la decisión de despliegue; verificar `openspec validate add-mcp-git-tool --strict` antes de aplicar en producción.

## Workflow follow-up

- Validar en el servidor Ubuntu en entorno de prueba/aislado (usuario `mcpserver`, permisos sobre el repositorio y `systemctl status mcp-server`) antes de habilitar en producción.
- Archivar el cambio con `openspec archive add-mcp-git-tool` una vez completada la implementación y verificada la suite completa.

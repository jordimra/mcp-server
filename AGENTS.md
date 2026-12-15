# AGENTS.md — Ubuntu Shared MCP Server

## Instalación y ejecución portable

- El repositorio puede clonarse con `git clone` en cualquier directorio (`<APP_DIR>`).
- **Instalación como servicio**: ejecutar `sudo ./install.sh` desde `<APP_DIR>` (o `sudo MCP_ALLOWED_ROOTS="<APP_DIR>:/otra/ruta" ./install.sh`).
- El script detecta `APP_DIR` automáticamente, crea el usuario `mcpserver`, un venv en `<APP_DIR>/.venv`, el fichero `/etc/mcp-server.env`, sustituye los marcadores de `mcp-server.service` en `/etc/systemd/system/mcp-server.service` y habilita el servicio systemd.
- Todos los directorios indicados en `MCP_ALLOWED_ROOTS` deben existir antes de correr el instalador.
- Si `<APP_DIR>` o alguna raíz está bajo `/home/`, `ProtectHome` debe quedar en `false` en la unidad systemd.

## Variables de entorno

Referencia disponible en `.env.example`:

- `MCP_BEARER_TOKEN`: Token de autenticación Bearer estático (mínimo 32 caracteres). En servicio systemd está en `/etc/mcp-server.env` (permisos root-only). **No compartir públicamente**.
- `MCP_ALLOWED_ROOTS`: Rutas separadas por `os.pathsep` (`:` en Linux, `;` en Windows) permitidas para herramientas filesystem. Por defecto: únicamente el directorio raíz del proyecto (`BASE_DIR`).
- `MCP_HOST` / `MCP_PORT`: Dirección y puerto del servidor (por defecto: `0.0.0.0:8000`).
- `MCP_DB_PATH`: Ruta a la base de datos SQLite (por defecto: `<BASE_DIR>/data/memory.db`).
- `MCP_LOG_LEVEL`: Nivel de logging (por defecto: `INFO`).
- `MCP_GIT_REPO_PATH`: Ruta absoluta al único repositorio Git que expone `git_repo`. Obligatoria para usar la herramienta.
- `MCP_GIT_EXPECTED_REMOTE`: URL exacta esperada del remoto (sin credenciales). Obligatoria; si no coincide, la herramienta no opera.
- `MCP_GIT_REMOTE_NAME`: Nombre del remoto a validar y usar en `pull` (por defecto: `origin`).
- `MCP_GIT_TIMEOUT_SECONDS` (1–60, por defecto `15`), `MCP_GIT_MAX_OUTPUT_BYTES` (por defecto `65536`), `MCP_GIT_LOG_DEFAULT_LIMIT` (por defecto `10`), `MCP_GIT_LOG_MAX_LIMIT` (por defecto `50`).

## Herramienta `git_repo`

- Operaciones cerradas: `status`, `log` (parámetro `limit` 1..máximo) y `pull` (siempre `--ff-only`). Sin texto libre ni rutas desde el cliente.
- Antes de cada operación valida que la ruta es la raíz de un repositorio Git y que el remoto coincide con `MCP_GIT_EXPECTED_REMOTE`.
- Requiere permisos de lectura (y escritura para `pull`) del usuario `mcpserver` sobre `MCP_GIT_REPO_PATH` y credenciales de solo lectura propias (p. ej. deploy key) si el remoto es privado. Ajustar `ReadWritePaths` del servicio si el repositorio está fuera de las rutas actuales.
- Cada invocación queda auditada en el log (`operation`, `result`, `duration_ms`, `client`); la cabecera `Authorization` nunca se registra.

## Autenticación

- Todo endpoint `/mcp` requiere header `Authorization: Bearer <token>`.
- El endpoint `/healthz` es público y no necesita auth (útil para comprobaciones).
- Usar `grep '^MCP_BEARER_TOKEN=' /etc/mcp-server.env | cut -d= -f2-` para recuperar el token.

## Gestión del servicio

- `systemctl status mcp-server --no-pager` — estado del servicio.
- `journalctl -u mcp-server -n 100 --no-pager` — logs recientes.
- `systemctl restart mcp-server` — reiniciar después de cambios.
- El servicio corre como usuario `mcpserver` y su archivo es `/etc/systemd/system/mcp-server.service`.

## Herramientas principales

- **Memory**: `memory_create_entity`, `memory_add_observations`, `memory_create_relation`, `memory_search`, `memory_open_entity`, `memory_delete_entity`.
- **Filesystem**: `fs_read_file`, `fs_read_multiple_files`, `fs_write_file`, `fs_edit_file`, `fs_list_directory`, `fs_directory_tree`, `fs_search_files`, `fs_get_file_info`.
- Todas las rutas filesystem se validan contra los directorios autorizados en `MCP_ALLOWED_ROOTS`; rutas fuera de esas raíces lanzan `PermissionError`.

## Verificaciones rápidas

```bash
systemctl status mcp-server --no-pager
curl http://127.0.0.1:8000/healthz
# Con token:
TOKEN="$(grep '^MCP_BEARER_TOKEN=' /etc/mcp-server.env | cut -d= -f2-)"
curl -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/mcp
```

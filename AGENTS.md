# AGENTS.md — Ubuntu Shared MCP Server

## Instalación

- Ejecutar `install.sh` como root (`sudo ./install.sh` desde `/opt/mcp-server`).
- El script crea el usuario `mcpserver`, un venv en `/opt/mcp-server/.venv`, un token en `/etc/mcp-server.env` y habilita el servicio systemd.
- Los directorios `/opt/ellazobot`, `/opt/mcp-server`, `/opt/proyectos` deben existir antes de correr el instalador.

## Variables de entorno

- `MCP_BEARER_TOKEN`: Token de autenticación Bearer estático. Está en `/etc/mcp-server.env` (permisos root-only). **No compartir públicamente**.
- `MCP_ALLOWED_ROOTS`: Rutas separadas por `:` permitidas para herramientas filesystem (por defecto: `/opt/ellazobot:/opt/mcp-server:/opt/proyectos`).
- `MCP_HOST` / `MCP_PORT`: Dirección y puerto del servidor (por defecto: `0.0.0.0:8000`).
- `MCP_DB_PATH`: Ruta a la base de datos SQLite (por defecto: `/opt/mcp-server/data/memory.db`).
- `MCP_LOG_LEVEL`: Nivel de logging (por defecto: `INFO`).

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
- Todas las rutas filesystem se validan contra los 3 directorios autorizados; rutas fuera de esos raíces lanzan `PermissionError`.

## Verificaciones rápidas

```bash
systemctl status mcp-server --no-pager
curl http://127.0.0.1:8000/healthz
# Con token:
TOKEN="$(grep '^MCP_BEARER_TOKEN=' /etc/mcp-server.env | cut -d= -f2-)"
curl -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/mcp
```
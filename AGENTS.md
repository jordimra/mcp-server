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
- **Docker**: `docker_container`, `docker_run`, `docker_exec`, `docker_image`, `docker_compose`, `docker_network`, `docker_volume`. Usan el CLI `docker` con `shell=False`; requieren que `mcpserver` pertenezca al grupo `docker` (lo gestiona `install.sh` mediante `SupplementaryGroups=docker` en la unidad). Flags destructivos explícitos: `force=true` (`rm` de contenedores en marcha, `rmi`, `rm` de Compose, `prune` de imágenes/redes/volúmenes) y `volumes=true` (`compose down`). Timeouts: 30 s por defecto, 120 s para `pull`/`run`/`up`/`down`, hasta 600 s para `build` y `up --build` (parámetro `timeout` en 1..600). Pertenecer a `docker` equivale a root en el host: no expongas el servidor fuera de la LAN de confianza.

## Verificaciones rápidas

```bash
systemctl status mcp-server --no-pager
curl http://127.0.0.1:8000/healthz
# Con token:
TOKEN="$(grep '^MCP_BEARER_TOKEN=' /etc/mcp-server.env | cut -d= -f2-)"
curl -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/mcp
```

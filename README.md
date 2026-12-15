# Ubuntu Shared MCP Server

Servidor MCP para Ubuntu 24.04, Python 3.12+, con transporte Streamable HTTP. Puede clonarse con `git clone` y ejecutarse desde cualquier directorio.

## Incluye

- Memoria compartida persistente SQLite (entidades, observaciones y relaciones).
- Herramientas filesystem de lectura/escritura con allowlist configurable (`MCP_ALLOWED_ROOTS`).
- Autenticación Bearer estática (`MCP_BEARER_TOKEN`).
- Servicio systemd portable (`mcp-server.service`).
- Endpoint MCP: `http://IP_DEL_SERVIDOR:8000/mcp`.

## Opción 1: Ejecución rápida tras `git clone` (sin servicio systemd)

```bash
git clone <URL_DEL_REPO> mcp-server
cd mcp-server
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Opcional: usa .env.example como referencia para tus variables de entorno
export MCP_BEARER_TOKEN="$(openssl rand -hex 32)"
# Por defecto MCP_DB_PATH=<directorio_del_repo>/data/memory.db
# Por defecto MCP_ALLOWED_ROOTS=<directorio_del_repo>
python -m app.server
```

## Opción 2: Instalación automática como servicio systemd

Clona el repositorio en la ruta que prefieras (por ejemplo `/srv/mcp-server` o tu directorio de trabajo) y ejecuta `install.sh` como `root`:

```bash
git clone <URL_DEL_REPO> /srv/mcp-server
cd /srv/mcp-server
chmod +x install.sh
sudo ./install.sh
```

Si quieres autorizar directorios adicionales para las herramientas `fs_*`, pásalos en `MCP_ALLOWED_ROOTS` separados por `:` (deben existir previamente):

```bash
sudo MCP_ALLOWED_ROOTS="/srv/mcp-server:/srv/proyectos" ./install.sh
```

El instalador detecta automáticamente su propio directorio (`APP_DIR`), crea el usuario de servicio `mcpserver`, instala `.venv`, aplica ACLs (`setfacl`) sobre las raíces autorizadas, crea `/etc/mcp-server.env` con un token aleatorio si no existe y genera `/etc/systemd/system/mcp-server.service` a partir de la plantilla `mcp-server.service`.

> **Importante:** la ACL recursiva concede al usuario `mcpserver` lectura/escritura en los árboles autorizados. Revísalo si alguno contiene ficheros sensibles.

## Opción 3: Creación manual del servicio systemd

Si prefieres crear el servicio sin ejecutar `install.sh` (sustituyendo `<RUTA_CLONADO>` por la ruta absoluta donde clonaste el repositorio):

1. Crea el usuario del sistema y el entorno virtual:
   ```bash
   sudo useradd --system --home-dir "<RUTA_CLONADO>" --shell /usr/sbin/nologin mcpserver
   cd "<RUTA_CLONADO>"
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   sudo mkdir -p data logs
   sudo chown -R mcpserver:mcpserver data logs
   ```
2. Crea `/etc/mcp-server.env` (puedes tomar `.env.example` como base) con permisos `600`:
   ```bash
   sudo tee /etc/mcp-server.env >/dev/null <<EOF
   MCP_HOST=0.0.0.0
   MCP_PORT=8000
   MCP_BEARER_TOKEN=$(openssl rand -hex 32)
   MCP_DB_PATH=<RUTA_CLONADO>/data/memory.db
   MCP_ALLOWED_ROOTS=<RUTA_CLONADO>
   MCP_LOG_LEVEL=INFO
   EOF
   sudo chmod 600 /etc/mcp-server.env
   ```
3. Copia `mcp-server.service` a `/etc/systemd/system/mcp-server.service` y sustituye los marcadores:
   - `__APP_DIR__` → `<RUTA_CLONADO>`
   - `__READ_WRITE_PATHS__` → `<RUTA_CLONADO>` (y cualquier otra raíz de `MCP_ALLOWED_ROOTS` separada por espacios)
   - `__PROTECT_HOME__` → `true` si las rutas están fuera de `/home`, o `false` si `<RUTA_CLONADO>` o alguna raíz está bajo `/home/` (con `ProtectHome=true`, systemd bloqueará el acceso a `/home`).
4. Recarga y arranca el servicio:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now mcp-server
   ```

## Comprobaciones

```bash
systemctl status mcp-server --no-pager
journalctl -u mcp-server -n 100 --no-pager
curl http://127.0.0.1:8000/healthz
ss -lntp | grep 8000
```

El endpoint `/mcp` exige `Authorization: Bearer <token>`. El token se encuentra en `/etc/mcp-server.env` (permisos root-only).

## Prueba HTTP de autenticación

```bash
TOKEN="$(grep '^MCP_BEARER_TOKEN=' /etc/mcp-server.env | cut -d= -f2-)"
curl -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/mcp
```

La ruta MCP es un endpoint JSON-RPC/Streamable HTTP, no una página web para abrir directamente en el navegador.

## Seguridad de red

El servidor escucha en `0.0.0.0:8000`, pero el endpoint MCP exige Bearer token. Limita además el puerto 8000 a tu LAN mediante el firewall. No configures redirección de puertos desde Internet.

## Herramientas expuestas

### Memory
- `memory_create_entity`
- `memory_add_observations`
- `memory_create_relation`
- `memory_search`
- `memory_open_entity`
- `memory_delete_entity`

La memoria es compartida: todos los clientes ven el mismo grafo SQLite.

### Filesystem
- `fs_read_file`
- `fs_read_multiple_files`
- `fs_write_file`
- `fs_edit_file`
- `fs_list_directory`
- `fs_directory_tree`
- `fs_search_files`
- `fs_get_file_info`

Las rutas deben ser absolutas y quedar dentro de uno de los directorios autorizados en `MCP_ALLOWED_ROOTS`. Los enlaces simbólicos que salgan de esas raíces se rechazan.

### Docker

Requiere el binario `docker` (y el plugin `docker compose`) en el host y el daemon activo. El usuario `mcpserver` se añade al grupo `docker` durante la instalación si el grupo existe; si no, el instalador avisa y `SupplementaryGroups=docker` queda comentado en la unidad.

- `docker_container(operation, target=None, all=False, tail=100, force=False, timeout=None, since=None, timestamps=False)`: `ps` (`all=true` incluye detenidos), `inspect`, `logs` (`tail` 1..1000, `since` como `10m`/`1h`/RFC3339, `timestamps=true`), `start`, `stop`, `restart`, `rm` (`force=true` para un contenedor en marcha), `stats` (`--no-stream`), `top`, `diff`. `rm` sobre un contenedor en marcha exige `force=true`.
- `docker_run(image, name=None, command=None, ports=None, env=None, volumes=None, detach=True, remove=False, network=None, workdir=None, restart=None, labels=None, hostname=None, user=None, timeout=None)`: `ports` como `host:contenedor[/tcp|udp]`, `volumes` como `origen:/ruta[:ro|rw]`, `command` como lista de argumentos, `restart` en `no`, `always`, `unless-stopped`, `on-failure`, `labels` como objeto clave-valor.
- `docker_exec(container, command, workdir=None, user=None, env=None, timeout=None)`: `command` debe ser una lista no vacía. Sin TTY ni shell. Devuelve `exit_code`, `stdout` y `stderr`.
- `docker_image(operation, target=None, force=False, timeout=None, source=None, context_dir=None, tag=None, dockerfile=None, build_args=None, no_cache=False, pull=False, stage=None)`: `images`, `pull`, `rmi` (`force=true` para forzar), `inspect`, `build` (`context_dir` absoluto existente, `tag` obligatorio, `dockerfile` confinado al contexto, `stage` para `--target`), `tag` (`source` -> `target`), `prune` (`force=true` obligatorio).
- `docker_compose(operation, project_dir, services=None, tail=100, volumes=False, timeout=None, build=False, force_recreate=False, remove_orphans=False, no_cache=False, pull=False, force=False, service=None, command=None)`: `ps`, `up` (`-d`; `build`, `force_recreate`, `remove_orphans`), `down` (`volumes=true` elimina volúmenes), `logs`, `build` (`no_cache`, `pull`), `pull`, `restart`, `stop`, `start`, `rm` (`force=true` obligatorio), `exec` (`service` + `command` como lista, con `-T`). `project_dir` debe ser una ruta absoluta con `compose.yaml` o `docker-compose.yml`.
- `docker_network(operation, target=None, driver=None, subnet=None, internal=False, force=False)`: `ls`, `inspect`, `create` (`driver`, `subnet` CIDR, `internal`), `rm`, `prune` (`force=true` obligatorio).
- `docker_volume(operation, target=None, driver=None, labels=None, force=False)`: `ls`, `inspect`, `create` (`driver`, `labels`), `rm` (`force=true` opcional), `prune` (`force=true` obligatorio).

Todas las llamadas usan `shell=False`, timeout (30 s por defecto para lecturas y acciones rápidas; 120 s para `pull`, `run`, `up` y `down`; 600 s para `build` y `up --build`; cualquier operación admite `timeout` entre 1 y 600 s), salida limitada a 64 KiB y auditoría (operación, objetivo, resultado, duración y cliente).

**Advertencia de seguridad:** pertenecer al grupo `docker` equivale a privilegios de root en el host (por ejemplo, montando rutas del host con `volumes` o compilando contextos con instrucciones `RUN`). Mantén el token protegido y expón el servidor solo en una red de confianza.

## Conexión desde clientes

- URL MCP: `http://IP_DEL_SERVIDOR:8000/mcp`
- Header: `Authorization: Bearer TOKEN`

Los clientes que no permitan configurar headers de autorización no podrán conectarse a este despliegue tal como está. Para esos clientes habrá que configurar un proxy/autenticación compatible o un método de transporte local.

## Notas

- El servicio MCP no inicia ni controla Ollama todavía; la integración LLM se añadirá como módulo posterior.
- SQLite usa WAL y claves foráneas.
- La búsqueda de contenido omite ficheros binarios/no UTF-8 y ficheros mayores de 1 MiB.

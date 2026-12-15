# Ubuntu Shared MCP Server

Servidor MCP para Ubuntu 24.04, Python 3.12+, con transporte Streamable HTTP.

## Incluye

- Memoria compartida persistente SQLite (entidades, observaciones y relaciones).
- Herramientas filesystem de lectura/escritura.
- Allowlist de rutas: `/opt/ellazobot`, `/opt/mcp-server`, `/opt/proyectos`.
- Autenticación Bearer estática.
- Servicio systemd.
- Endpoint MCP: `http://IP_DEL_SERVIDOR:8000/mcp`.

## Instalación

Extrae el contenido del ZIP directamente en `/opt/mcp-server`, de forma que queden:
`/opt/mcp-server/app`, `/opt/mcp-server/install.sh`, etc.

Comprueba que existen los tres directorios permitidos:

```bash
ls -ld /opt/ellazobot /opt/mcp-server /opt/proyectos
```

Ejecuta:

```bash
cd /opt/mcp-server
chmod +x install.sh
./install.sh
```

El instalador crea el usuario de servicio `mcpserver`, instala el entorno virtual, aplica ACL de lectura/escritura sobre las tres rutas autorizadas, crea `/etc/mcp-server.env`, genera un token aleatorio y habilita el servicio systemd.

**Importante:** la ACL recursiva concede al usuario `mcpserver` lectura/escritura en los árboles autorizados. Revísalo si alguno contiene ficheros sensibles.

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

Las rutas deben ser absolutas y quedar dentro de uno de los tres directorios autorizados. Los enlaces simbólicos que salgan de esas raíces se rechazan.

## Conexión desde clientes

- URL MCP: `http://IP_DEL_SERVIDOR:8000/mcp`
- Header: `Authorization: Bearer TOKEN`

Los clientes que no permitan configurar headers de autorización no podrán conectarse a este despliegue tal como está. Para esos clientes habrá que configurar un proxy/autenticación compatible o un método de transporte local.

## Notas

- El servicio MCP no inicia ni controla Ollama todavía; la integración LLM se añadirá como módulo posterior.
- SQLite usa WAL y claves foráneas.
- La búsqueda de contenido omite ficheros binarios/no UTF-8 y ficheros mayores de 1 MiB.

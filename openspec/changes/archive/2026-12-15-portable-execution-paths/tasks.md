# Tasks

## 1. Rutas por defecto portables en la aplicación Python

- [x] 1.1 Actualizar `app/memory.py` para que `db_path()` use `<BASE_DIR>/data/memory.db` cuando `MCP_DB_PATH` no esté definido, y verificar con un test unitario aislado (`tmp_path` / `monkeypatch.delenv`) que `init_db()` crea y usa la ruta esperada sin referenciar `/opt`.
- [x] 1.2 Actualizar `app/filesystem.py` para que `allowed_roots()` use `os.pathsep` al parsear `MCP_ALLOWED_ROOTS` y tome por defecto `[BASE_DIR]` cuando la variable falte o esté vacía, manteniendo el rechazo de symlinks externos; verificar con tests unitarios aislados (`pytest` en directorio temporal) que rutas dentro de `BASE_DIR` se permiten y rutas externas o symlinks fuera de la raíz lanzan `PermissionError`.

## 2. Instalador y plantilla de servicio systemd portables

- [x] 2.1 Parametrizar `mcp-server.service` como plantilla (sin `/opt/mcp-server` ni `/opt/ellazobot:/opt/proyectos` fijos) y actualizar `install.sh` para detectar `APP_DIR` desde la ubicación del script, leer/validar `MCP_ALLOWED_ROOTS` (por defecto `APP_DIR`), ajustar `ProtectHome` si alguna ruta cuelga de `/home/` y generar `/etc/systemd/system/mcp-server.service` y `/etc/mcp-server.env`; verificar sintaxis bash con `bash -n install.sh` y revisar el archivo generado en una prueba en seco o directorio temporal aislado.

## 3. Documentación de ejecución portable y creación del servicio

- [x] 3.1 Actualizar `README.md` y `AGENTS.md` eliminando la dependencia obligatoria de `/opt`, documentando: (a) flujo `git clone` + ejecución manual desde cualquier directorio, (b) instalación automática del servicio con `install.sh` y `MCP_ALLOWED_ROOTS`, y (c) creación manual paso a paso de `/etc/systemd/system/mcp-server.service` y `/etc/mcp-server.env` (incluyendo nota sobre `ProtectHome` en `/home`); verificar que los comandos y rutas documentados coinciden exactamente con `install.sh` y `app/server.py`.

## 4. Validación integral

- [x] 4.1 Ejecutar la suite de tests en entorno aislado (`pytest`), comprobar `openspec validate --all` y verificar que no quedan referencias rígidas a `/opt` en el código fuente Python ni en `install.sh`.

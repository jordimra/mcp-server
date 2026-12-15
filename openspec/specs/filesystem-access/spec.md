# Especificación: Acceso controlado al sistema de archivos

## Purpose

Describe el comportamiento observado de las ocho herramientas `fs_*` (`app/filesystem.py` y `app/server.py`) y la validación estricta de rutas autorizadas.

## Requirements

### Requirement: Allowlist de directorios y protección contra symlinks

Toda operación filesystem MUST exigir ruta absoluta (`ValueError` si es relativa) y resolver la ruta real (`resolve(strict=True)`) verificando que pertenezca a `MCP_ALLOWED_ROOTS` (separado por `os.pathsep`). Si `MCP_ALLOWED_ROOTS` falta o está vacío, MUST usar por defecto únicamente el directorio raíz del proyecto. Cualquier ruta o symlink externo MUST lanzar `PermissionError`.

#### Scenario: Ruta relativa rechazada
- **WHEN** se invoca cualquier herramienta `fs_*` con una ruta relativa
- **THEN** se lanza `ValueError`

#### Scenario: Escape fuera de raíces autorizadas
- **WHEN** una ruta o un enlace simbólico resuelto apunta fuera de `MCP_ALLOWED_ROOTS`
- **THEN** se lanza `PermissionError`

#### Scenario: Allowlist por defecto tras git clone sin MCP_ALLOWED_ROOTS
- **WHEN** `MCP_ALLOWED_ROOTS` no está configurado
- **THEN** solo se permiten rutas resueltas dentro del directorio raíz del proyecto en ejecución

#### Scenario: Allowlist personalizada con múltiples raíces
- **WHEN** `MCP_ALLOWED_ROOTS` contiene múltiples rutas separadas por `os.pathsep`
- **THEN** se permiten rutas resueltas dentro de cualquiera de los directorios existentes listados

### Requirement: Lectura segura de ficheros UTF-8

`fs_read_file` MUST rechazar rutas que no sean ficheros regulares (`ValueError`) y ficheros cuyo tamaño supere `MAX_READ_BYTES` (5 MiB, `ValueError`), leyendo el contenido como UTF-8. `fs_read_multiple_files` MUST devolver el contenido o el error por cada ruta sin abortar el lote completo.

#### Scenario: Fichero mayor de 5 MiB
- **WHEN** se invoca `fs_read_file` sobre un fichero de más de 5 MiB
- **THEN** se lanza `ValueError`

### Requirement: Escritura y edición controlada

`fs_write_file` MUST impedir sobrescribir un fichero existente salvo que `overwrite=True` (`FileExistsError`), y rechazar destinos existentes que no sean ficheros regulares (`ValueError`). `fs_edit_file` MUST exigir exactamente una coincidencia exacta de `old_text` en el fichero; si encuentra 0 o más de 1 coincidencias MUST lanzar `ValueError` sin modificar el fichero.

#### Scenario: Escritura sobre fichero existente sin overwrite
- **WHEN** se invoca `fs_write_file` sobre un fichero existente con `overwrite=False`
- **THEN** se lanza `FileExistsError` y el fichero permanece intacto

#### Scenario: Edición ambigua o sin coincidencias
- **WHEN** `fs_edit_file` encuentra 0 o 2+ ocurrencias de `old_text`
- **THEN** se lanza `ValueError` y el fichero no se modifica

### Requirement: Exploración y búsqueda de ficheros

`fs_directory_tree` MUST limitar `max_depth` al rango `[0, 8]` (`ValueError`), omitir `SKIP_DIRS` (`.git`, `.venv`, `__pycache__`, `node_modules`, `.mypy_cache`, `.pytest_cache`) y truncar la salida a 5000 líneas. `fs_search_files` MUST exigir `query` no vacío, acotar `max_results` a `[1, 200]` y, cuando `search_content=True`, omitir ficheros mayores de 1 MiB o no UTF-8 sin fallar.

#### Scenario: Profundidad fuera de rango en árbol
- **WHEN** se llama a `fs_directory_tree` con `max_depth=-1` o `max_depth=9`
- **THEN** se lanza `ValueError`

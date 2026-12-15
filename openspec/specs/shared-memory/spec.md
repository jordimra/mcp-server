# Especificación: Memoria compartida SQLite

## Purpose

Describe el comportamiento observado del grafo de conocimiento persistente en SQLite (`app/memory.py`) y sus seis herramientas MCP expuestas en `app/server.py`.

## Requirements

### Requirement: Inicialización y modo de SQLite

El módulo `memory` MUST usar `MCP_DB_PATH` (por defecto `<directorio_del_proyecto>/data/memory.db`, calculado desde la ubicación del paquete en lugar de `/opt/mcp-server`), crear los directorios padre si no existen, activar `PRAGMA journal_mode=WAL` y `PRAGMA foreign_keys=ON`, y crear las tablas `entities`, `observations` y `relations` en `init_db()`.

#### Scenario: Inicialización de base de datos nueva
- **WHEN** se invoca `init_db()` apuntando a una ruta inexistente
- **THEN** se crean los directorios padre, el fichero SQLite en modo WAL y las tablas `entities`, `observations` y `relations` con sus índices

#### Scenario: Inicialización con ruta por defecto portable
- **WHEN** `MCP_DB_PATH` no está definido y se invoca `init_db()` desde cualquier directorio clonado
- **THEN** la base de datos se crea en `<directorio_del_proyecto>/data/memory.db` en modo WAL

#### Scenario: Inicialización con MCP_DB_PATH explícito
- **WHEN** `MCP_DB_PATH` está definido con una ruta personalizada
- **THEN** se crean los directorios padre si faltan y la base de datos se abre en la ruta indicada

### Requirement: Creación y enriquecimiento de entidades

`memory_create_entity` MUST rechazar nombres vacíos (`ValueError`), almacenar la entidad con `name` único insensible a mayúsculas (`COLLATE NOCASE`) y añadir las observaciones no vacías. `memory_add_observations` MUST exigir que la entidad exista (`ValueError` en caso contrario) y actualizar `updated_at`.

#### Scenario: Crear entidad con nombre vacío
- **WHEN** se llama a `memory_create_entity` con `name=""` o solo espacios
- **THEN** se lanza `ValueError`

#### Scenario: Añadir observaciones a entidad inexistente
- **WHEN** se llama a `memory_add_observations` sobre una entidad que no existe
- **THEN** se lanza `ValueError`

### Requirement: Relaciones dirigidas entre entidades

`memory_create_relation` MUST verificar que tanto `source` como `target` existan en `entities` antes de insertar la relación (lanzando `ValueError` si falta alguna) e ignorar duplicados de `(source_id, target_id, relation_type)` mediante `INSERT OR IGNORE`.

#### Scenario: Crear relación con entidad inexistente
- **WHEN** se llama a `memory_create_relation` cuando `source` o `target` no existen
- **THEN** se lanza `ValueError`

### Requirement: Consulta, búsqueda y borrado de entidades

`memory_search` MUST limitar `limit` al rango `[1, 100]` y buscar por subcadena insensible a mayúsculas en `name`, `entity_type` y `observations.content`. `memory_open_entity` MUST devolver la entidad con sus `observations` y `relations` (`outgoing` e `incoming`), o lanzar `ValueError` si no existe. `memory_delete_entity` MUST eliminar la entidad (y en cascada sus observaciones y relaciones) o lanzar `ValueError` si no existe.

#### Scenario: Acotación del límite de búsqueda
- **WHEN** se invoca `memory_search` con `limit=500` o `limit=0`
- **THEN** el límite efectivo se ajusta a `100` o `1` respectivamente

#### Scenario: Borrado en cascada de entidad
- **WHEN** se invoca `memory_delete_entity` sobre una entidad existente con observaciones y relaciones
- **THEN** la entidad, sus observaciones y sus relaciones asociadas quedan eliminadas

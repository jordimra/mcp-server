# Spec Delta: shared-memory

## MODIFIED Requirements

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

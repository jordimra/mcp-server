# Diagnóstico inicial — Ubuntu Shared MCP Server

**Fecha:** 2026-12-15  
**Alcance:** Inspección estática del repositorio `mcp-server` en Windows (sin acceso al host Ubuntu 24.04 de producción).

## 1. Arquitectura y componentes observados (Hechos)

- **`app/server.py`**: Servidor MCP (`MCPServer("ubuntu-shared-tools")`) sobre transporte Streamable HTTP (`uvicorn`), con 6 herramientas `memory_*`, 8 herramientas `fs_*`, endpoint público `GET /healthz` y middleware `BearerAuthMiddleware` en `/mcp`.
- **`app/memory.py`**: Grafo SQLite en `MCP_DB_PATH` (por defecto `/opt/mcp-server/data/memory.db`) con `journal_mode=WAL` y `foreign_keys=ON`. Tablas: `entities`, `observations`, `relations`.
- **`app/filesystem.py`**: Operaciones de lectura/escritura/búsqueda restringidas por `MCP_ALLOWED_ROOTS` (por defecto `/opt/ellazobot:/opt/mcp-server:/opt/proyectos`), con resolución estricta de symlinks y límite de 5 MiB en lectura.
- **`install.sh` y `mcp-server.service`**: Instalador Ubuntu 24.04 (usuario `mcpserver`, `.venv`, ACLs con `setfacl`, `/etc/mcp-server.env` con token de 32 bytes hex) y unidad systemd endurecida.
- **Documentación y control de versiones**: `README.md`, `AGENTS.md`, `.gitignore`, `openspec/config.yaml`.

## 2. Estado de pruebas y OpenSpec

- **Pruebas automatizadas:** No existe directorio `tests/` ni suite `pytest` en el repositorio.
- **OpenSpec:** Inicializado con CLI `2.4.1` (`schema: spec-driven`), `openspec/config.yaml` y 4 especificaciones iniciales en `openspec/specs/`.

## 3. Riesgos identificados

| ID | Riesgo | Evidencia | Probabilidad / Impacto | Mitigación propuesta |
|---|---|---|---|---|
| R-01 | Sin suite de regresión automatizada | Ausencia de `tests/` en el repo | Media / Alta | Añadir tests de caracterización con `pytest` y `tmp_path` antes de cambios funcionales |
| R-02 | Exposición de token o BD local | `install.sh` genera `MCP_BEARER_TOKEN`; existía `data/memory.db` local | Baja / Crítica | `.gitignore` excluye `data/`, `*.db`, `*.env`; mantener `/etc/mcp-server.env` en `600` |
| R-03 | Permisos ACL amplios en raíces | `install.sh` aplica `setfacl -R` a `/opt/ellazobot`, `/opt/proyectos`, `/opt/mcp-server` | Media / Media | Auditar contenido sensible en los tres árboles antes de desplegar |
| R-04 | Diferencias Windows vs Ubuntu | Desarrollo en Windows, despliegue en Ubuntu 24.04 (`POSIX` paths y `:` en `MCP_ALLOWED_ROOTS`) | Media / Media | Ejecutar pruebas de integración en Linux o contenedor Ubuntu antes de reiniciar systemd |

## 4. Tests de caracterización propuestos (Pendientes de implementación)

1. **`auth-and-http`**: `/healthz` devuelve `200` sin auth; `/mcp` sin token o con token erróneo devuelve `401`; `main()` falla con `RuntimeError` si `MCP_BEARER_TOKEN` tiene `< 32` caracteres.
2. **`shared-memory`**: Ciclo completo `create_entity` -> `add_observations` -> `create_relation` -> `search_memory` -> `open_entity` -> `delete_entity` (cascada) usando `MCP_DB_PATH` temporal.
3. **`filesystem-access`**: Rechazo de rutas relativas (`ValueError`) y symlinks/rutas fuera de `MCP_ALLOWED_ROOTS` (`PermissionError`); `write_file` con `overwrite=False`; `edit_file` con 0 o >1 coincidencias.

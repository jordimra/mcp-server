# Spec Delta: filesystem-access

## MODIFIED Requirements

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

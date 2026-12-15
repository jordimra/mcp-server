# Design

## Context

Actualmente las rutas `/opt/mcp-server`, `/opt/ellazobot` y `/opt/proyectos` están codificadas como valores por defecto en `app/memory.py`, `app/filesystem.py`, `install.sh` y `mcp-server.service`, además de documentarse en `README.md` y `AGENTS.md` (véase `proposal.md - Why`).

## Goals / Non-Goals

**Goals:**
- Permitir clonar el repositorio con `git clone` en cualquier directorio y ejecutarlo directamente (`python -m app.server`) o instalarlo como servicio `systemd` sin editar código fuente.
- Mantener el principio de mínimo privilegio en `MCP_ALLOWED_ROOTS` cuando no se especifiquen raíces adicionales.
- Documentar con claridad tanto la ejecución manual/local como la creación y gestión del servicio `systemd` desde cualquier ruta.

**Non-Goals:**
- Añadir un CLI de instalación en Python o soporte nativo de servicios en Windows.
- Modificar el protocolo MCP, las herramientas existentes o el esquema SQLite.

## Decisions

### 1. Raíz base calculada desde el paquete (`BASE_DIR`) frente a `Path.cwd()`
- **Decisión**: Calcular `BASE_DIR = Path(__file__).resolve().parent.parent` en `app/` (o un helper compartido) como ruta por defecto para `data/memory.db` y `MCP_ALLOWED_ROOTS`.
- **Alternativa descartada**: Usar `Path.cwd()` directamente. Si alguien lanza el proceso desde `/` o `/home/user`, `Path.cwd()` expondría todo ese árbol en `MCP_ALLOWED_ROOTS` y crearía `data/memory.db` en un lugar inesperado.
- **Ventaja**: `BASE_DIR` coincide con la carpeta clonada por `git clone` sin importar desde dónde se invoque `python -m app.server`, y en `systemd` coincide con `WorkingDirectory`.

### 2. Separador de rutas en `MCP_ALLOWED_ROOTS`
- **Decisión**: Usar `os.pathsep` (`:` en Linux/macOS, `;` en Windows) al dividir `MCP_ALLOWED_ROOTS`, evitando romper rutas de Windows con letra de unidad (`C:\...`) durante pruebas locales.
- **Alternativa descartada**: Mantener `:` fijo. En Windows impediría probar múltiples raíces en tests locales.

### 3. Plantilla `mcp-server.service` e instalación dinámica en `install.sh`
- **Decisión**:
  - En `install.sh`, resolver `APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"`.
  - Permitir pasar raíces adicionales mediante `MCP_ALLOWED_ROOTS` en el entorno al ejecutar `install.sh` (por defecto `MCP_ALLOWED_ROOTS="$APP_DIR"`).
  - Usar `mcp-server.service` como plantilla con marcadores (p. ej. `__APP_DIR__`, `__READ_WRITE_PATHS__`, `__PROTECT_HOME__`) o generación controlada desde `install.sh` al copiar a `/etc/systemd/system/mcp-server.service`.
  - Si `APP_DIR` o alguna raíz comienza por `/home/`, establecer `ProtectHome=read-only` o `ProtectHome=false` (documentando la implicación) para evitar que systemd bloquee el arranque con `200/CHDIR` o `Permission denied`.
- **Alternativa descartada**: Exigir que el usuario edite manualmente `mcp-server.service` antes de correr `install.sh`. Propenso a errores y contrario al objetivo de `git clone` + ejecución directa.

### 4. Documentación de creación del servicio
- **Decisión**: Actualizar `README.md` y `AGENTS.md` con dos flujos claros:
  1. **Ejecución directa tras `git clone`**: crear `.venv`, instalar `requirements.txt`, exportar `MCP_BEARER_TOKEN` (y opcionalmente `MCP_ALLOWED_ROOTS`, `MCP_DB_PATH`) y lanzar `python -m app.server`.
  2. **Creación del servicio `systemd`**: uso de `sudo ./install.sh` desde la carpeta clonada (con ejemplo de `MCP_ALLOWED_ROOTS` personalizado) y sección explícita de creación manual de la unidad `/etc/systemd/system/mcp-server.service` para entornos donde no se quiera usar `install.sh`.

## Risks / Trade-offs

- **[Cambio de comportamiento por defecto en `/opt`]** → Mitigación: Documentar en `README.md` y `AGENTS.md` que las rutas `/opt/ellazobot` y `/opt/proyectos` ya no vienen activadas por defecto y deben indicarse explícitamente en `MCP_ALLOWED_ROOTS`.
- **[Clonado dentro de `/home/<usuario>` con `ProtectHome=true`]** → Mitigación: Detectar prefijo `/home` en `install.sh` y documentar la directiva `ProtectHome` en la guía de creación manual del servicio.
- **[Sin suite de tests automatizados previa]** → Mitigación: Añadir tests unitarios/de caracterización con `pytest` y `tmp_path` para validar `BASE_DIR`, `MCP_DB_PATH` y `MCP_ALLOWED_ROOTS` sin depender de `/opt`.

## Migration Plan

1. En instalaciones existentes en `/opt/mcp-server`: verificar que `/etc/mcp-server.env` define explícitamente `MCP_ALLOWED_ROOTS=/opt/ellazobot:/opt/mcp-server:/opt/proyectos` y `MCP_DB_PATH=/opt/mcp-server/data/memory.db` antes de actualizar el código.
2. En nuevas instalaciones: `git clone <repo> <destino> && cd <destino> && sudo ./install.sh`.

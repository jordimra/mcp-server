# Proposal: add-mcp-git-tool

## Why

Los clientes MCP conectados al servidor (`app.server`) necesitan consultar el estado reciente e historial de un repositorio Git concreto del servidor (`/root/frotzia`) y actualizarlo de forma segura mediante fast-forward sin exponer acceso genérico a shell ni ampliar el acceso de escritura arbitraria sobre el sistema de ficheros.

## What Changes

- Añadir un nuevo módulo `app/git_tools.py` (o equivalente siguiendo la convención de `app/filesystem.py` y `app/memory.py`) que encapsule la ejecución controlada de `git` sobre un único repositorio configurado en el servidor.
- Registrar en `app/server.py` una herramienta MCP con un conjunto cerrado de operaciones permitidas:
  - `status`: consultar el estado del repositorio.
  - `log`: consultar las últimas entradas del historial con un límite fijo por defecto y un límite máximo acotado en servidor.
  - `pull`: actualizar la rama actual exclusivamente con `--ff-only`.
- Configurar la ruta del repositorio, el remoto esperado y los límites operativos (timeout y tamaño máximo de salida) mediante variables de entorno en el servidor (`.env.example` / `/etc/mcp-server.env`), sin permitir que el cliente envíe rutas, comandos libres ni argumentos arbitrarios.
- Validar previamente que la ruta configurada es un repositorio Git válido y que su remoto configurado coincide con el esperado antes de ejecutar cualquier operación.
- Registrar en los logs del servidor cada invocación (operación, resultado, duración y cliente) sin registrar nunca el token Bearer ni salida sensible.
- Devolver errores legibles y saneados sin filtrar rutas internas innecesarias ni salida cruda de `stderr` sensible.
- Reutilizar íntegramente `BearerAuthMiddleware` en `/mcp` para que la herramienta no sea accesible sin token válido.
- Añadir pruebas unitarias (validación de operaciones, argumentos y límites) y de integración con repositorio Git temporal (`status`, `log`, `pull --ff-only` exitoso y rechazo por divergencia sin modificar el repositorio).

### Fuera de alcance

- Operaciones de escritura o mutación distintas de `pull --ff-only`: `commit`, `push`, `reset`, `checkout`, `merge` con commit, `rebase`, `clean`, `stash` o gestión de ramas/remotos.
- Ejecución de comandos genéricos de `git` o de shell, texto libre de comando o paso de argumentos arbitrarios desde el cliente.
- Selección dinámica de repositorio o acceso a cualquier otra ruta distinta de la fijada en configuración.
- Modificación de las herramientas existentes de `memory_*` o `fs_*`, o debilitamiento de `MCP_ALLOWED_ROOTS` y `BearerAuthMiddleware`.

### Riesgos de seguridad y despliegue

- **Aislamiento systemd y permisos sobre `/root/frotzia`**: El servicio `mcp-server` corre como usuario sin privilegios `mcpserver` con `ProtectSystem=strict`, `NoNewPrivileges=true` y `ReadWritePaths` restringido (`mcp-server.service`). Por defecto, `/root` tiene permisos `0700` de `root` y no figura en `ReadWritePaths`, por lo que `mcpserver` no podrá leer ni hacer `pull` en `/root/frotzia` sin ajustar `ReadWritePaths`, ACLs/permisos de acceso (o reubicar/clonar el repositorio bajo una ruta accesible para `mcpserver`).
- **Credenciales Git del remoto**: Si el remoto de `/root/frotzia` requiere autenticación SSH o HTTPS, la cuenta `mcpserver` deberá disponer de credenciales de solo lectura (por ejemplo, deploy key dedicada) sin exponer credenciales de `root` ni filtrar URLs con tokens en mensajes de error o logs.
- **Superficie de ataque de parámetros**: Un parámetro de operación no validado estrictamente o pasado por shell permitiría inyección de comandos o argumentos (`--upload-pack`, `-c`, etc.); se mitiga con lista cerrada de operaciones, `subprocess.run(..., shell=False)` y lista explícita de argumentos.
- **Disponibilidad y consumo de recursos**: Un `git pull` colgado por red o una salida masiva podría bloquear el servidor o saturar la respuesta MCP; se mitiga con timeout estricto y truncado/límite de bytes en salida.

## Capabilities

### New Capabilities
- `git-repository-access`: Exposición controlada de consultas (`status`, `log`) y actualización fast-forward (`pull --ff-only`) sobre un único repositorio Git configurado en el servidor, con validación de repositorio/remoto, ejecución sin shell, límites de tiempo/salida, auditoría y errores saneados.

### Modified Capabilities
<!-- Ninguna capacidad existente cambia sus requisitos a nivel de especificación; la autenticación Bearer existente en `auth-and-http` ya protege todas las herramientas registradas en `/mcp`. -->

## Impact

- **Código afectado**: `app/server.py` (registro de herramienta MCP y posible extracción de contexto/cliente para auditoría), nuevo módulo `app/git_tools.py`, `.env.example`, y nuevos tests en `tests/`.
- **Despliegue/Operación**: `mcp-server.service` / `install.sh` y `/etc/mcp-server.env` requerirán variables de configuración para el repositorio y revisión de permisos/ACLs si el repositorio permanece en `/root/frotzia`.
- **Dependencias**: Requiere binario `git` instalado en el host Ubuntu (se utiliza `subprocess` de la biblioteca estándar de Python, sin nuevas dependencias pip).

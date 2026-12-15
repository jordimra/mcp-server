# Proposal

## Why

El servidor MCP actual ofrece herramientas de memoria compartida, acceso controlado al sistema de archivos y consulta/actualización de repositorios Git, pero no dispone de ninguna capacidad para operar contenedores, imágenes ni stacks de Docker Compose en el servidor Ubuntu. Añadir una herramienta MCP controlada para Docker permite a los clientes autorizados diagnosticar, iniciar, detener, limpiar y ejecutar comandos puntuales en contenedores sin recurrir a acceso SSH directo.

## What Changes

- Añadir un nuevo módulo `app/docker_tools.py` y exponer herramientas MCP en `app/server.py` para gestionar Docker mediante el CLI `docker` con `subprocess.run(..., shell=False)`, timeouts y truncado de salida:
  - **Ciclo de vida y diagnóstico de contenedores**: `ps`, `inspect`, `logs`, `start`, `stop`, `restart`, `rm` (con parámetro explícito `force=True` requerido para forzar la eliminación de contenedores en ejecución) y `run` (creación y arranque estructurado de contenedores mediante parámetros tipados).
  - **Ejecución no interactiva (`exec`)**: ejecución puntual de comandos dentro de un contenedor existente pasando el ejecutable y sus argumentos como lista (`command: list[str]`), sin TTY ni shell interactiva, sujeta a timeout y límite de salida.
  - **Gestión de imágenes**: `images`, `pull` y `rmi` (con parámetro explícito `force=True` para eliminación forzada).
  - **Docker Compose**: `compose_ps`, `compose_up`, `compose_down` (con parámetro explícito `volumes=True` para eliminar volúmenes) y `compose_logs` sobre directorios de proyecto válidos en el servidor.
- Registrar auditoría estructurada en `app/server.py` (operación, objetivo, resultado, duración en milisegundos y cliente autenticado) para cada invocación Docker.
- Actualizar `install.sh` y `mcp-server.service` para habilitar el acceso del usuario de servicio `mcpserver` al daemon de Docker (grupo `docker`) manteniendo el endurecimiento de la unidad systemd.
- Añadir tests unitarios y de integración con `docker` simulado en `tests/`.

### Fuera de alcance

- Sesiones interactivas de terminal (`docker exec -it`, `docker attach`, PTY/WebSockets): el protocolo MCP es petición/respuesta sin estado.
- Gestión avanzada de redes, volúmenes independientes, `docker build`, `docker swarm` o `docker system prune`.
- Ejecución de comandos arbitrarios en el host fuera del CLI `docker` o uso de `shell=True`.

### Riesgos de seguridad y despliegue

- **Privilegios equivalentes a root**: otorgar acceso al socket `/var/run/docker.sock` mediante el grupo `docker` concede al proceso `mcp-server` capacidades equivalentes a `root` en el host (por ejemplo, montando rutas del host en `docker run`). La mitigación depende de mantener `MCP_BEARER_TOKEN` protegido, exponer el servidor únicamente en red confiable/LAN, exigir flags explícitos para acciones destructivas y auditar todas las operaciones.
- **Superficie de `exec` y `run`**: aunque no se utiliza `shell=True`, `exec` permite ejecutar binarios dentro de contenedores en marcha y `run` puede crear contenedores nuevos; se acotan con timeouts, límites de bytes en salida y validación de parámetros.
- **Dependencia del grupo `docker` en systemd**: si `mcp-server.service` declara `SupplementaryGroups=docker` en un host donde Docker aún no está instalado (grupo inexistente), `systemd` rechazará arrancar el servicio; `install.sh` debe verificar/gestionar esta condición explícitamente.

## Capabilities

### New Capabilities
- `docker-management`: Gestión controlada de contenedores, ejecución no interactiva (`exec`), imágenes y proyectos Docker Compose mediante herramientas MCP cerradas, con validación de parámetros, flags explícitos para operaciones destructivas, límites de salida/timeout y auditoría.

### Modified Capabilities
- `deployment-and-service`: El instalador (`install.sh`) y la plantilla `mcp-server.service` incorporan la configuración de pertenencia/acceso al grupo `docker` para el usuario `mcpserver` y la verificación previa correspondiente.

## Impact

- Código nuevo: `app/docker_tools.py`, `tests/test_docker_tools.py`, `tests/test_docker_server.py`.
- Código modificado: `app/server.py`, `install.sh`, `mcp-server.service`, `README.md`.
- Dependencias externas en tiempo de ejecución: binario `docker` (y plugin `docker compose`) instalado en el host Ubuntu y daemon Docker activo accesible por el grupo `docker`.

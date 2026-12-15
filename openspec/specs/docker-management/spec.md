# docker-management Specification

## Purpose

Expone herramientas MCP controladas para gestionar contenedores, ejecutar comandos no interactivos, administrar imágenes y operar proyectos Docker Compose en el servidor bajo autenticación Bearer, validación estricta de parámetros y auditoría.

## Requirements

### Requirement: Listado, inspección y logs de contenedores

El servidor MUST proporcionar operaciones de solo lectura y diagnóstico para listar contenedores (`ps`, opcionalmente incluyendo detenidos), inspeccionar un contenedor (`inspect`), consultar sus registros (`logs` con `tail` acotado y filtros opcionales `since` y `timestamps`), obtener métricas puntuales (`stats --no-stream`), listar procesos (`top`) e inspeccionar cambios en el sistema de archivos (`diff`).

#### Scenario: Listado de contenedores activos y detenidos
- **WHEN** un cliente autenticado invoca la consulta de contenedores con `all=True`
- **THEN** el servidor devuelve la información de contenedores activos y detenidos sin truncar los identificadores básicos ni requerir acceso interactivo

#### Scenario: Consulta de logs con límite fuera de rango
- **WHEN** un cliente solicita `logs` con un número de líneas menor que `1` o superior al máximo permitido por el servidor
- **THEN** el servidor rechaza la petición con un error de validación sin ejecutar `docker logs`

#### Scenario: Consulta de logs con since y timestamps
- **WHEN** un cliente solicita `logs` especificando `since` válido y `timestamps=True`
- **THEN** el servidor ejecuta `docker logs` incluyendo `--since` y `-t` y devuelve las líneas filtradas

#### Scenario: Diagnóstico con stats, top y diff
- **WHEN** un cliente autenticado solicita `stats`, `top` o `diff` sobre un contenedor válido
- **THEN** el servidor ejecuta `docker stats --no-stream`, `docker top` o `docker diff` sin streaming continuo y devuelve la salida acotada

### Requirement: Ciclo de vida controlado de contenedores

El servidor MUST permitir iniciar (`start`), detener (`stop`), reiniciar (`restart`) y eliminar (`rm`) contenedores existentes identificados por nombre o ID válido, exigiendo `force=True` explícito para forzar la eliminación de un contenedor en ejecución.

#### Scenario: Eliminación de contenedor en ejecución sin force
- **WHEN** un cliente solicita `rm` sobre un contenedor en ejecución con `force=False`
- **THEN** el servidor no fuerza la eliminación y devuelve un error legible indicando que el contenedor está en marcha o requiere `force=True`

#### Scenario: Parada y reinicio de contenedor existente
- **WHEN** un cliente autenticado solicita `stop` o `restart` sobre un contenedor válido
- **THEN** el servidor ejecuta la operación correspondiente con timeout acotado y devuelve el resultado

### Requirement: Creación y arranque estructurado de contenedores

El servidor MUST permitir crear y arrancar contenedores (`run`) mediante parámetros estructurados (imagen, nombre opcional, puertos, variables de entorno, volúmenes, modo detached, eliminación automática, red, directorio de trabajo, política de reinicio `restart`, etiquetas `labels`, `hostname`, `user` y `timeout` configurable), sin aceptar cadenas libres de argumentos ni invocar shell.

#### Scenario: Arranque de contenedor con parámetros tipados
- **WHEN** un cliente autenticado invoca `run` especificando una imagen válida y parámetros estructurados
- **THEN** el servidor ejecuta `docker run` sin `shell=True` y devuelve el identificador o salida resultante

#### Scenario: Arranque con política de reinicio y etiquetas
- **WHEN** un cliente invoca `run` con `restart="unless-stopped"` y `labels={"env": "prod"}`
- **THEN** el servidor valida ambos valores y añade `--restart unless-stopped` y `--label env=prod` al comando `docker run`

#### Scenario: Rechazo de imagen o parámetros inválidos en run
- **WHEN** un cliente invoca `run` con una imagen vacía, una política `restart` no admitida o parámetros de tipo inválido
- **THEN** el servidor rechaza la petición antes de invocar `docker`

### Requirement: Ejecución no interactiva de comandos en contenedores

El servidor MUST permitir ejecutar un comando puntual (`exec`) dentro de un contenedor en marcha recibiendo el comando y sus argumentos como una lista no vacía de cadenas, sin TTY ni sesión interactiva, sujeto a `timeout` configurable (hasta 600 s) y truncado de salida.

#### Scenario: Ejecución exitosa de comando en contenedor
- **WHEN** un cliente autenticado invoca `exec` sobre un contenedor en ejecución con `command=["ls", "-la"]`
- **THEN** el servidor ejecuta `docker exec` sin `-it` ni `shell=True`, captura stdout/stderr y devuelve el código de salida y la salida

#### Scenario: Comando vacío o tipo inválido en exec
- **WHEN** un cliente invoca `exec` con una lista vacía o una cadena plana en lugar de una lista de argumentos
- **THEN** el servidor rechaza la petición por validación sin invocar `docker exec`

#### Scenario: Ejecución con timeout ampliado
- **WHEN** un cliente invoca `exec` con `timeout=300`
- **THEN** el servidor aplica el límite de 300 segundos al subproceso `docker exec`

### Requirement: Gestión de imágenes Docker

El servidor MUST permitir listar imágenes (`images`), inspeccionar (`inspect`), descargar (`pull`), construir (`build` desde un directorio de contexto absoluto existente en el host con `tag`, `dockerfile`, `build_args`, `no_cache`, `pull`, `target` y `timeout` hasta 600 s), etiquetar (`tag`), eliminar (`rmi` exigiendo `force=True` para forzar) y limpiar imágenes sin uso (`prune` exigiendo `force=True` explícito).

#### Scenario: Descarga de imagen mediante pull
- **WHEN** un cliente autenticado invoca `pull` con una referencia de imagen válida
- **THEN** el servidor ejecuta `docker pull` con timeout ampliado y devuelve el resultado de la descarga

#### Scenario: Construcción de imagen mediante build
- **WHEN** un cliente autenticado invoca `build` con `context_dir` absoluto existente, `tag="miapp:1.0"`, `dockerfile` opcional y `build_args` válidos
- **THEN** el servidor valida el contexto y el Dockerfile dentro de `context_dir`, ejecuta `docker build` con `shell=False` y timeout de hasta 600 segundos y devuelve la salida acotada

#### Scenario: Rechazo de contexto o Dockerfile inválido en build
- **WHEN** un cliente invoca `build` con un `context_dir` relativo o inexistente, o con un `dockerfile` que escapa de `context_dir`
- **THEN** el servidor rechaza la petición por validación sin invocar `docker build`

#### Scenario: Eliminación de imagen sin force cuando está en uso
- **WHEN** un cliente solicita `rmi` con `force=False` sobre una imagen referenciada por un contenedor
- **THEN** el servidor devuelve un error legible sin forzar la eliminación

#### Scenario: Limpieza de imágenes sin force explícito
- **WHEN** un cliente solicita `prune` en `docker_image` con `force=False`
- **THEN** el servidor rechaza la operación exigiendo `force=True` explícito para evitar borrados accidentales

### Requirement: Operaciones Docker Compose sobre proyectos existentes

El servidor MUST soportar `ps`, `up` (con `build`, `force_recreate`, `remove_orphans`), `down` (exigiendo `volumes=True` para `-v`), `logs`, `build` (con `no_cache`, `pull`, `timeout` hasta 600 s), `pull`, `restart`, `stop`, `start`, `rm` (exigiendo `force=True` explícito) y `exec` (con `service` y `command: list[str]`) sobre un directorio absoluto existente con fichero Compose válido.

#### Scenario: Directorio Compose inexistente o sin fichero Compose
- **WHEN** un cliente invoca una operación Compose con una ruta relativa, inexistente o sin fichero `compose.yaml`/`docker-compose.yml`
- **THEN** el servidor rechaza la petición antes de ejecutar `docker compose`

#### Scenario: Levantamiento y bajada controlada de stack Compose
- **WHEN** un cliente invoca `up` (opcionalmente con `build=True`) o `down` sobre un proyecto Compose válido
- **THEN** el servidor ejecuta `docker compose up -d` (añadiendo `--build` si `build=True`) o `docker compose down` (añadiendo `-v` solo si `volumes=True`) y devuelve el estado resultante

#### Scenario: Construcción de servicios Compose mediante build
- **WHEN** un cliente invoca `build` sobre un proyecto Compose válido con `services=["api"]` y `no_cache=True`
- **THEN** el servidor ejecuta `docker compose build --no-cache api` con timeout configurable de hasta 600 segundos

#### Scenario: Ejecución no interactiva de comando en servicio Compose
- **WHEN** un cliente invoca `exec` en `docker_compose` indicando un `service` válido y `command=["pytest"]`
- **THEN** el servidor ejecuta `docker compose exec -T <service> pytest` sin TTY ni `shell=True` y devuelve la salida

### Requirement: Aislamiento de ejecución, saneamiento y auditoría

Toda invocación al CLI `docker` MUST ejecutarse con `shell=False`, timeout configurado (hasta 600 segundos para compilaciones y operaciones largas), límite máximo de bytes en salida (indicando `truncated` si se excede), saneamiento de mensajes de error y registro de auditoría en el servidor con operación, objetivo, resultado, duración y cliente.

#### Scenario: Timeout al ejecutar operación Docker
- **WHEN** un subproceso `docker` supera el tiempo máximo configurado para la operación
- **THEN** el servidor aborta la espera, devuelve un error legible de tiempo agotado y registra el fallo en el log de auditoría

### Requirement: Gestión de redes Docker

El servidor MUST proporcionar operaciones controladas para listar redes (`ls`), inspeccionar una red (`inspect`), crear redes (`create` con `driver`, `subnet` CIDR e `internal` opcionales), eliminar una red (`rm`) y limpiar redes sin uso (`prune`, exigiendo `force=True` explícito).

#### Scenario: Creación e inspección de red Docker
- **WHEN** un cliente autenticado invoca `docker_network` con `operation="create"`, `target="app-net"`, `driver="bridge"` y `subnet="172.28.0.0/16"`
- **THEN** el servidor valida los parámetros y ejecuta `docker network create --driver bridge --subnet 172.28.0.0/16 app-net`

#### Scenario: Limpieza de redes sin force explícito
- **WHEN** un cliente invoca `docker_network` con `operation="prune"` y `force=False`
- **THEN** el servidor rechaza la petición exigiendo `force=True` explícito

### Requirement: Gestión de volúmenes Docker

El servidor MUST proporcionar operaciones controladas para listar volúmenes (`ls`), inspeccionar un volumen (`inspect`), crear volúmenes (`create` con `driver` y `labels` opcionales), eliminar un volumen (`rm`, con `force=True` opcional) y limpiar volúmenes sin uso (`prune`, exigiendo `force=True` explícito).

#### Scenario: Creación y eliminación de volumen Docker
- **WHEN** un cliente autenticado invoca `docker_volume` con `operation="create"`, `target="pg-data"` y `labels={"app": "db"}`
- **THEN** el servidor ejecuta `docker volume create --label app=db pg-data` y devuelve el resultado

#### Scenario: Limpieza de volúmenes sin force explícito
- **WHEN** un cliente invoca `docker_volume` con `operation="prune"` y `force=False`
- **THEN** el servidor rechaza la petición exigiendo `force=True` explícito

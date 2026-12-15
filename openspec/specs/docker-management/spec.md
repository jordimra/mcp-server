# docker-management Specification

## Purpose

Expone herramientas MCP controladas para gestionar contenedores, ejecutar comandos no interactivos, administrar imágenes y operar proyectos Docker Compose en el servidor bajo autenticación Bearer, validación estricta de parámetros y auditoría.

## Requirements

### Requirement: Listado, inspección y logs de contenedores

El servidor MUST proporcionar operaciones de solo lectura para listar contenedores (`ps`, opcionalmente incluyendo detenidos), inspeccionar un contenedor (`inspect`) y consultar sus registros (`logs` con límite de líneas configurable y acotado).

#### Scenario: Listado de contenedores activos y detenidos
- **WHEN** un cliente autenticado invoca la consulta de contenedores con `all=True`
- **THEN** el servidor devuelve la información de contenedores activos y detenidos sin truncar los identificadores básicos ni requerir acceso interactivo

#### Scenario: Consulta de logs con límite fuera de rango
- **WHEN** un cliente solicita `logs` con un número de líneas menor que `1` o superior al máximo permitido por el servidor
- **THEN** el servidor rechaza la petición con un error de validación sin ejecutar `docker logs`

### Requirement: Ciclo de vida controlado de contenedores

El servidor MUST permitir iniciar (`start`), detener (`stop`), reiniciar (`restart`) y eliminar (`rm`) contenedores existentes identificados por nombre o ID válido, exigiendo `force=True` explícito para forzar la eliminación de un contenedor en ejecución.

#### Scenario: Eliminación de contenedor en ejecución sin force
- **WHEN** un cliente solicita `rm` sobre un contenedor en ejecución con `force=False`
- **THEN** el servidor no fuerza la eliminación y devuelve un error legible indicando que el contenedor está en marcha o requiere `force=True`

#### Scenario: Parada y reinicio de contenedor existente
- **WHEN** un cliente autenticado solicita `stop` o `restart` sobre un contenedor válido
- **THEN** el servidor ejecuta la operación correspondiente con timeout acotado y devuelve el resultado

### Requirement: Creación y arranque estructurado de contenedores

El servidor MUST permitir crear y arrancar contenedores (`run`) mediante parámetros estructurados (imagen, nombre opcional, puertos, variables de entorno, volúmenes, modo detached y comando), sin aceptar cadenas libres de argumentos ni invocar shell.

#### Scenario: Arranque de contenedor con parámetros tipados
- **WHEN** un cliente autenticado invoca `run` especificando una imagen válida y parámetros estructurados
- **THEN** el servidor ejecuta `docker run` sin `shell=True` y devuelve el identificador o salida resultante

#### Scenario: Rechazo de imagen o parámetros inválidos en run
- **WHEN** un cliente invoca `run` con una imagen vacía o parámetros de tipo inválido
- **THEN** el servidor rechaza la petición antes de invocar `docker`

### Requirement: Ejecución no interactiva de comandos en contenedores

El servidor MUST permitir ejecutar un comando puntual (`exec`) dentro de un contenedor en marcha recibiendo el comando y sus argumentos como una lista no vacía de cadenas, sin TTY ni sesión interactiva, sujeto a timeout y truncado de salida.

#### Scenario: Ejecución exitosa de comando en contenedor
- **WHEN** un cliente autenticado invoca `exec` sobre un contenedor en ejecución con `command=["ls", "-la"]`
- **THEN** el servidor ejecuta `docker exec` sin `-it` ni `shell=True`, captura stdout/stderr y devuelve el código de salida y la salida

#### Scenario: Comando vacío o tipo inválido en exec
- **WHEN** un cliente invoca `exec` con una lista vacía o una cadena plana en lugar de una lista de argumentos
- **THEN** el servidor rechaza la petición por validación sin invocar `docker exec`

### Requirement: Gestión de imágenes Docker

El servidor MUST permitir listar imágenes locales (`images`), descargar una imagen (`pull`) y eliminar una imagen (`rmi`), exigiendo `force=True` explícito para el borrado forzado.

#### Scenario: Descarga de imagen mediante pull
- **WHEN** un cliente autenticado invoca `pull` con una referencia de imagen válida
- **THEN** el servidor ejecuta `docker pull` con timeout ampliado y devuelve el resultado de la descarga

#### Scenario: Eliminación de imagen sin force cuando está en uso
- **WHEN** un cliente solicita `rmi` con `force=False` sobre una imagen referenciada por un contenedor
- **THEN** el servidor devuelve un error legible sin forzar la eliminación

### Requirement: Operaciones Docker Compose sobre proyectos existentes

El servidor MUST soportar operaciones `compose_ps`, `compose_build`, `compose_up`, `compose_down` y `compose_logs` sobre un directorio de proyecto absoluto existente que contenga un fichero Compose válido, admitiendo `build=True` y `force_recreate=True` en `compose_up` y exigiendo `volumes=True` explícito para eliminar volúmenes en `compose_down`.

#### Scenario: Directorio Compose inexistente o sin fichero Compose
- **WHEN** un cliente invoca una operación Compose con una ruta relativa, inexistente o sin fichero `compose.yaml`/`docker-compose.yml`
- **THEN** el servidor rechaza la petición antes de ejecutar `docker compose`

#### Scenario: Levantamiento y bajada controlada de stack Compose
- **WHEN** un cliente invoca `compose_up` o `compose_down` sobre un proyecto Compose válido
- **THEN** el servidor ejecuta `docker compose up -d` o `docker compose down` (añadiendo `-v` solo si `volumes=True`) y devuelve el estado resultante

#### Scenario: Construcción de imágenes con compose_build
- **WHEN** un cliente invoca `build` sobre un proyecto Compose válido (opcionalmente indicando `services`)
- **THEN** el servidor ejecuta `docker compose build` con timeout ampliado de construcción y devuelve la salida truncada si supera el límite

#### Scenario: Reconstrucción y recreación forzada en compose_up
- **WHEN** un cliente invoca `up` con `build=True` y/o `force_recreate=True`
- **THEN** el servidor añade `--build` y/o `--force-recreate` a `docker compose up -d` y rechaza esos flags si se pasan con otras operaciones Compose

### Requirement: Aislamiento de ejecución, saneamiento y auditoría

Toda invocación al CLI `docker` MUST ejecutarse con `shell=False`, timeout configurado, límite máximo de bytes en salida (indicando `truncated` si se excede), saneamiento de mensajes de error y registro de auditoría en el servidor con operación, objetivo, resultado, duración y cliente.

#### Scenario: Timeout al ejecutar operación Docker
- **WHEN** un subproceso `docker` supera el tiempo máximo configurado para la operación
- **THEN** el servidor aborta la espera, devuelve un error legible de tiempo agotado y registra el fallo en el log de auditoría

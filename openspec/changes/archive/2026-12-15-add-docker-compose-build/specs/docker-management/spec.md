# Spec Delta

## MODIFIED Requirements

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

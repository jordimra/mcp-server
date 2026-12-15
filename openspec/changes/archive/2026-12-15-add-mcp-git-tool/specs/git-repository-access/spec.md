# Spec Delta: git-repository-access

## Purpose

Expone una herramienta MCP controlada para consultar el estado y el historial reciente de un repositorio Git único configurado en el servidor y actualizarlo exclusivamente mediante fast-forward (`--ff-only`), bajo autenticación Bearer y aislamiento de ejecución.

## ADDED Requirements

### Requirement: Conjunto cerrado de operaciones Git

La herramienta MCP MUST aceptar únicamente las operaciones `status`, `log` y `pull` (ejecutada siempre con `--ff-only`), rechazando cualquier otro nombre de operación, texto libre de comando o argumento arbitrario enviado por el cliente.

#### Scenario: Operación permitida status
- **WHEN** un cliente autenticado invoca la herramienta con la operación `status`
- **THEN** el servidor ejecuta únicamente `git status` sobre el repositorio configurado y devuelve el estado resultante

#### Scenario: Operación no permitida o texto libre
- **WHEN** un cliente invoca la herramienta con una operación distinta de `status`, `log` o `pull` (por ejemplo `commit`, `push`, `reset`, `checkout` o `status --short`)
- **THEN** el servidor rechaza la petición antes de ejecutar `git` y devuelve un error de validación legible

### Requirement: Límite de entradas en operación log

La operación `log` MUST aplicar un límite fijo por defecto de entradas y acotar cualquier parámetro de cantidad dentro de un máximo configurado en el servidor, rechazando valores inválidos o fuera de rango.

#### Scenario: Consulta de log sin límite explícito
- **WHEN** un cliente invoca la operación `log` sin especificar cantidad de entradas
- **THEN** el servidor aplica el límite por defecto configurado y devuelve como máximo ese número de commits recientes

#### Scenario: Consulta de log por encima del máximo permitido
- **WHEN** un cliente solicita un número de entradas superior al máximo configurado en el servidor o menor que `1`
- **THEN** el servidor rechaza la petición o la rechaza por validación sin ejecutar `git log` sin cota

### Requirement: Actualización exclusivamente fast-forward en pull

La operación `pull` MUST ejecutarse exclusivamente con `--ff-only`, fallando de forma atómica sin modificar el árbol de trabajo ni crear commits de merge cuando la rama local diverja del remoto.

#### Scenario: Pull fast-forward exitoso
- **WHEN** la rama local del repositorio configurado puede avanzar limpiamente hacia el remoto y se invoca `pull`
- **THEN** el servidor actualiza la rama mediante `--ff-only` y devuelve el resultado de la actualización

#### Scenario: Pull rechazado por divergencia
- **WHEN** existen commits locales divergentes respecto al remoto y se invoca `pull`
- **THEN** `git pull --ff-only` falla, el repositorio conserva exactamente su estado previo y el servidor devuelve un error legible indicando que no es posible realizar fast-forward

### Requirement: Ruta de repositorio fijada en servidor

La ruta del repositorio Git MUST estar fijada exclusivamente mediante configuración del servidor, sin aceptar parámetros de ruta ni permitir al cliente seleccionar o descubrir otro repositorio.

#### Scenario: Configuración ausente o inválida en el servidor
- **WHEN** la ruta del repositorio no está configurada o no apunta a un directorio existente en el servidor
- **THEN** la herramienta rechaza la operación devolviendo un error de configuración saneado sin ejecutar `git`

### Requirement: Validación previa de repositorio Git y remoto esperado

Antes de ejecutar `status`, `log` o `pull`, el servidor MUST verificar que la ruta configurada es un repositorio Git válido y que su remoto configurado coincide exactamente con el remoto esperado en configuración.

#### Scenario: Directorio que no es un repositorio Git
- **WHEN** la ruta configurada existe pero no contiene un repositorio Git válido
- **THEN** el servidor aborta la operación antes de ejecutar el subcomando solicitado y devuelve un error legible

#### Scenario: Remoto configurado distinto al esperado
- **WHEN** la URL del remoto configurado en el repositorio no coincide con el remoto esperado configurado en el servidor
- **THEN** el servidor aborta la operación y devuelve un error de validación de remoto sin ejecutar `pull` ni exponer credenciales

### Requirement: Ejecución sin shell con timeout y límite de salida

El servidor MUST invocar el binario `git` directamente sin shell (lista explícita de argumentos), aplicando un timeout máximo configurable y un límite máximo de bytes en la salida devuelta al cliente.

#### Scenario: Superación de timeout configurado
- **WHEN** una invocación a `git` supera el tiempo máximo configurado en el servidor
- **THEN** el proceso hijo se termina de forma controlada y la herramienta devuelve un error legible de tiempo de espera agotado

#### Scenario: Salida que supera el tamaño máximo
- **WHEN** la salida estándar de `git` excede el límite de bytes configurado
- **THEN** el servidor trunca la salida al máximo permitido e indica explícitamente que fue truncada

### Requirement: Reutilización de autenticación Bearer

La herramienta Git MUST estar protegida por el middleware de autenticación Bearer existente en `/mcp`, resultando inaccesible sin un token válido.

#### Scenario: Invocación sin token o con token inválido
- **WHEN** un cliente intenta listar o invocar la herramienta en `/mcp` sin cabecera `Authorization: Bearer <token>` válida
- **THEN** el servidor responde `401` con `{"error":"unauthorized"}` y no ejecuta ninguna operación Git

### Requirement: Auditoría de invocaciones sin exposición de secretos

El servidor MUST registrar en el log estructurado cada invocación de la herramienta indicando operación, resultado, duración e identificador del cliente, sin registrar nunca el token Bearer ni credenciales.

#### Scenario: Registro de auditoría tras invocación exitosa o fallida
- **WHEN** finaliza cualquier invocación de la herramienta Git
- **THEN** el servidor emite una entrada de log con la operación solicitada, el resultado (`ok` o `error`), la duración en milisegundos y el cliente origen, omitiendo por completo el valor de `Authorization`

### Requirement: Errores legibles y saneados

Ante cualquier fallo de validación, remoto, divergencia, timeout o ejecución, la herramienta MUST devolver mensajes de error comprensibles sin filtrar rutas internas innecesarias del servidor ni trazas o `stderr` sensible con credenciales o estructura interna.

#### Scenario: Fallo de comando Git con rutas internas o URLs con credenciales
- **WHEN** `git` falla emitiendo en `stderr` rutas del servidor o una URL de remoto con credenciales embebidas
- **THEN** el servidor sanea la respuesta al cliente devolviendo un mensaje legible de error sin exponer el secreto ni rutas internas innecesarias

# Especificación: Autenticación y transporte HTTP

## Purpose

Describe el comportamiento observado del servidor Streamable HTTP (`app/server.py`) y su middleware de autenticación por Bearer token estático (`BearerAuthMiddleware`).

## Requirements

### Requirement: Validación de token al arranque

El servidor MUST verificar al iniciar en `main()` que `MCP_BEARER_TOKEN` (sin espacios extremos) tenga al menos 32 caracteres; en caso contrario, MUST abortar el arranque lanzando `RuntimeError`.

#### Scenario: Token ausente o corto al iniciar
- **WHEN** `MCP_BEARER_TOKEN` está vacío o tiene menos de 32 caracteres
- **THEN** `main()` lanza `RuntimeError` y no inicia `uvicorn`

### Requirement: Endpoint público de salud

El middleware `BearerAuthMiddleware` MUST responder `200 OK` en `GET /healthz` sin requerir cabecera `Authorization`, devolviendo JSON `{"status":"ok","service":"ubuntu-shared-tools"}`.

#### Scenario: Consulta a /healthz sin autenticación
- **WHEN** un cliente realiza una petición HTTP a `/healthz` sin cabecera `Authorization`
- **THEN** recibe estado `200` con `content-type: application/json` y cuerpo `{"status":"ok","service":"ubuntu-shared-tools"}`

### Requirement: Protección Bearer en /mcp

Toda petición HTTP dirigida a `/mcp` MUST presentar una cabecera `Authorization` que coincida exactamente con `Bearer <MCP_BEARER_TOKEN>` comparada en tiempo constante mediante `hmac.compare_digest`. Si no coincide, el servidor MUST devolver `401` con `www-authenticate: Bearer` y cuerpo JSON `{"error":"unauthorized"}`.

#### Scenario: Petición a /mcp sin token o con token inválido
- **WHEN** un cliente envía una petición a `/mcp` sin cabecera `Authorization` o con un token distinto al configurado
- **THEN** el servidor responde `401`, incluye `www-authenticate: Bearer` y cuerpo `{"error":"unauthorized"}`

#### Scenario: Petición a /mcp con token válido
- **WHEN** un cliente envía una petición a `/mcp` con `Authorization: Bearer <MCP_BEARER_TOKEN>` válido
- **THEN** `BearerAuthMiddleware` delega la petición a la aplicación Streamable HTTP de `MCPServer`

### Requirement: Configuración de red y modo HTTP

El servidor MUST escuchar por defecto en `MCP_HOST=0.0.0.0` y `MCP_PORT=8000` usando `streamable_http_app` con `streamable_http_path="/mcp"`, `json_response=True` y `stateless_http=True`.

#### Scenario: Variables de entorno de red por defecto
- **WHEN** no se definen `MCP_HOST` ni `MCP_PORT`
- **THEN** el servidor enlaza en `0.0.0.0:8000`

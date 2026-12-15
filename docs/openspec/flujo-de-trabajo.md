# Flujo de trabajo OpenSpec

## 1. Ciclo de cambio

1. **Explorar / Proponer**: Usar `/opsx:propose` (o `openspec-propose`) para crear `openspec/changes/<nombre>/` con `proposal.md`, deltas en `specs/`, `design.md` y `tasks.md`.
2. **Revisar y aprobar**: Confirmar alcance, exclusiones y riesgos (especialmente si afecta a autenticación, `MCP_ALLOWED_ROOTS` o `install.sh`).
3. **Línea base**: Ejecutar las pruebas existentes/de caracterización antes de editar código (cuando existan).
4. **Implementar**: Usar `/opsx:apply` (o `openspec-apply-change`) siguiendo `tasks.md`.
5. **Verificar**: Ejecutar pruebas y `openspec validate --all`.
6. **Archivar**: Usar `/opsx:archive` (o `openspec-archive-change`) para fusionar los deltas en `openspec/specs/` y mover el cambio a `openspec/changes/archive/`.

## 2. Reglas clave

- **Comportamiento observado vs requisito**: Las specs iniciales en `openspec/specs/` documentan el comportamiento actual observado en el código. Cualquier cambio intencional requiere un delta aprobado antes de modificar código o tests.
- **Seguridad**: No versionar tokens (`MCP_BEARER_TOKEN`), bases de datos (`data/memory.db`) ni ficheros `.env`.
- **Despliegue**: Validar cambios en un entorno aislado antes de aplicarlos en `/opt/mcp-server` y reiniciar `systemctl restart mcp-server`.

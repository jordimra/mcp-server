from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

OPERATIONS = ("status", "log", "pull")
TIMEOUT_SECONDS = 15
MAX_OUTPUT_BYTES = 65536
LOG_DEFAULT_LIMIT = 10
LOG_MAX_LIMIT = 50
URL_CREDENTIALS_RE = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")
MAX_ERROR_DETAIL_CHARS = 300


class GitToolError(ValueError):
    """Error de validación o ejecución, ya saneado para el cliente."""


def _sanitize(data: bytes, repo: Path) -> str:
    """Decode git output for the client: hide the repository path and URL credentials, cap its size."""
    text = data.decode("utf-8", errors="replace")
    for variant in {str(repo), repo.as_posix()}:
        text = text.replace(variant, "<repo>")
    text = URL_CREDENTIALS_RE.sub(r"\1***@", text)
    return " ".join(text.split())[:MAX_ERROR_DETAIL_CHARS]


def _git(repo: Path, args: list[str]) -> tuple[int, bytes, bytes]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            shell=False,
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise GitToolError("Tiempo de espera agotado al ejecutar la operación Git.") from None
    except OSError:
        raise GitToolError("No se pudo ejecutar el binario git en el servidor.") from None
    return proc.returncode, proc.stdout, proc.stderr


def _same_path(a: str, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _resolve_repo(raw_path: Any) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise GitToolError("path debe ser una ruta absoluta no vacía.")
    repo = Path(raw_path.strip())
    if not repo.is_absolute():
        raise GitToolError("path debe ser una ruta absoluta.")
    if not repo.is_dir():
        raise GitToolError("path no es un directorio existente.")
    return repo


def _precheck(repo: Path) -> None:
    rc, out, _ = _git(repo, ["rev-parse", "--is-inside-work-tree"])
    if rc != 0 or out.strip() != b"true":
        raise GitToolError("path no es un repositorio Git válido.")

    rc, out, _ = _git(repo, ["rev-parse", "--show-toplevel"])
    if rc != 0 or not _same_path(out.decode("utf-8", "replace").strip(), repo):
        raise GitToolError("path debe ser la raíz del repositorio Git, no un subdirectorio.")


def _validate_limit(limit: Any) -> int:
    if limit is None:
        return LOG_DEFAULT_LIMIT
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise GitToolError("limit debe ser un entero.")
    if not 1 <= limit <= LOG_MAX_LIMIT:
        raise GitToolError(f"limit debe estar entre 1 y {LOG_MAX_LIMIT}.")
    return limit


def run_operation(operation: Any, path: Any, limit: Any = None) -> dict[str, Any]:
    """Execute one of the closed operations (status, log, pull --ff-only) on the repository at `path`."""
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise GitToolError("Operación no permitida. Valores admitidos: status, log, pull.")
    if operation != "log" and limit is not None:
        raise GitToolError("El parámetro limit solo se admite con la operación log.")

    repo = _resolve_repo(path)
    count = _validate_limit(limit) if operation == "log" else None
    _precheck(repo)

    if operation == "status":
        args = ["status", "--porcelain=v1", "--branch"]
    elif operation == "log":
        args = ["log", f"-n{count}", "--oneline", "--no-decorate"]
    else:
        args = ["pull", "--ff-only"]

    rc, out, err = _git(repo, args)
    if rc != 0:
        detail = _sanitize(err or out, repo)
        if operation == "pull":
            raise GitToolError(
                "git pull --ff-only no pudo avanzar la rama (posible divergencia, falta de upstream, "
                f"credenciales o red). El repositorio no fue modificado. Detalle: {detail}"
            )
        raise GitToolError(f"git {operation} falló. Detalle: {detail}")

    text = out[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
    return {
        "operation": operation,
        "output": text,
        "truncated": len(out) > MAX_OUTPUT_BYTES,
    }

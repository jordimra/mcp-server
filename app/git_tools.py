from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

OPERATIONS = ("status", "log", "pull")
MAX_LOG_LIMIT_CEILING = 500
REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
URL_CREDENTIALS_RE = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")
MAX_ERROR_DETAIL_CHARS = 300


class GitToolError(ValueError):
    """Error de validación, configuración o ejecución, ya saneado para el cliente."""


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise GitToolError(f"Configuración inválida: {name} debe ser un entero.") from None
    if not minimum <= value <= maximum:
        raise GitToolError(f"Configuración inválida: {name} debe estar entre {minimum} y {maximum}.")
    return value


def load_config() -> dict[str, Any]:
    """Read the Git tool configuration from os.environ on every call (testable with patch.dict)."""
    raw_repo = os.environ.get("MCP_GIT_REPO_PATH", "").strip()
    if not raw_repo:
        raise GitToolError("Configuración ausente: MCP_GIT_REPO_PATH no está definido.")
    repo = Path(raw_repo)
    if not repo.is_absolute():
        raise GitToolError("Configuración inválida: MCP_GIT_REPO_PATH debe ser una ruta absoluta.")
    if not repo.is_dir():
        raise GitToolError("Configuración inválida: MCP_GIT_REPO_PATH no es un directorio existente.")

    expected_remote = os.environ.get("MCP_GIT_EXPECTED_REMOTE", "").strip()
    if not expected_remote:
        raise GitToolError("Configuración ausente: MCP_GIT_EXPECTED_REMOTE no está definido.")

    remote = os.environ.get("MCP_GIT_REMOTE_NAME", "").strip() or "origin"
    if not REMOTE_NAME_RE.match(remote):
        raise GitToolError("Configuración inválida: MCP_GIT_REMOTE_NAME contiene caracteres no permitidos.")

    log_max = _int_env("MCP_GIT_LOG_MAX_LIMIT", 50, 1, MAX_LOG_LIMIT_CEILING)
    return {
        "repo": repo,
        "expected_remote": expected_remote,
        "remote": remote,
        "timeout": _int_env("MCP_GIT_TIMEOUT_SECONDS", 15, 1, 60),
        "max_output": _int_env("MCP_GIT_MAX_OUTPUT_BYTES", 65536, 1024, 10 * 1024 * 1024),
        "log_max": log_max,
        "log_default": _int_env("MCP_GIT_LOG_DEFAULT_LIMIT", 10, 1, log_max),
    }


def _sanitize(data: bytes, cfg: dict[str, Any]) -> str:
    """Decode git output for the client: hide repository paths and URL credentials, cap its size."""
    text = data.decode("utf-8", errors="replace")
    for variant in {str(cfg["repo"]), cfg["repo"].as_posix()}:
        text = text.replace(variant, "<repo>")
    text = URL_CREDENTIALS_RE.sub(r"\1***@", text)
    return " ".join(text.split())[:MAX_ERROR_DETAIL_CHARS]


def _git(repo: Path, args: list[str], cfg: dict[str, Any]) -> tuple[int, bytes, bytes]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            shell=False,
            capture_output=True,
            timeout=cfg["timeout"],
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


def _precheck(cfg: dict[str, Any]) -> None:
    repo = cfg["repo"]
    rc, out, _ = _git(repo, ["rev-parse", "--is-inside-work-tree"], cfg)
    if rc != 0 or out.strip() != b"true":
        raise GitToolError("La ruta configurada no es un repositorio Git válido.")

    rc, out, _ = _git(repo, ["rev-parse", "--show-toplevel"], cfg)
    if rc != 0 or not _same_path(out.decode("utf-8", "replace").strip(), repo):
        raise GitToolError("La ruta configurada no es la raíz del repositorio Git esperado.")

    rc, out, _ = _git(repo, ["remote", "get-url", cfg["remote"]], cfg)
    if rc != 0:
        raise GitToolError(f"El remoto configurado '{cfg['remote']}' no existe en el repositorio.")
    if out.decode("utf-8", "replace").strip() != cfg["expected_remote"]:
        raise GitToolError("El remoto configurado no coincide con el remoto esperado.")


def _validate_limit(limit: Any, cfg: dict[str, Any]) -> int:
    if limit is None:
        return cfg["log_default"]
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise GitToolError("limit debe ser un entero.")
    if not 1 <= limit <= cfg["log_max"]:
        raise GitToolError(f"limit debe estar entre 1 y {cfg['log_max']}.")
    return limit


def run_operation(operation: Any, limit: Any = None) -> dict[str, Any]:
    """Execute one of the closed operations (status, log, pull --ff-only) on the configured repository."""
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise GitToolError("Operación no permitida. Valores admitidos: status, log, pull.")
    if operation != "log" and limit is not None:
        raise GitToolError("El parámetro limit solo se admite con la operación log.")

    cfg = load_config()
    count = _validate_limit(limit, cfg) if operation == "log" else None
    _precheck(cfg)

    if operation == "status":
        args = ["status", "--porcelain=v1", "--branch"]
    elif operation == "log":
        args = ["log", f"-n{count}", "--oneline", "--no-decorate"]
    else:
        args = ["pull", "--ff-only", cfg["remote"]]

    rc, out, err = _git(cfg["repo"], args, cfg)
    if rc != 0:
        detail = _sanitize(err or out, cfg)
        if operation == "pull":
            raise GitToolError(
                "git pull --ff-only no pudo avanzar la rama (posible divergencia, credenciales o red). "
                f"Detalle: {detail}"
            )
        raise GitToolError(f"git {operation} falló. Detalle: {detail}")

    max_bytes = cfg["max_output"]
    text = out[:max_bytes].decode("utf-8", errors="replace")
    return {
        "operation": operation,
        "output": text,
        "truncated": len(out) > max_bytes,
    }

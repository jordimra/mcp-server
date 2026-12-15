from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

CONTAINER_OPERATIONS = ("ps", "inspect", "logs", "start", "stop", "restart", "rm")
IMAGE_OPERATIONS = ("images", "pull", "rmi")
COMPOSE_OPERATIONS = ("ps", "build", "up", "down", "logs")
COMPOSE_FILE_NAMES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")

MAX_OUTPUT_BYTES = 65536
MAX_ERROR_DETAIL_CHARS = 300
TAIL_DEFAULT = 100
TAIL_MIN = 1
TAIL_MAX = 1000
FAST_TIMEOUT_SECONDS = 30
SLOW_TIMEOUT_SECONDS = 120
BUILD_TIMEOUT_SECONDS = 300

# Identifiers (containers, images, networks, users) may not start with "-", so they can never act as CLI flags.
_IDENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,254}")
_SERVICE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_ENV_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_USER_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,63}")
_PORT_RE = re.compile(r"(?:\d{1,3}(?:\.\d{1,3}){3}:)?\d{1,5}(?::\d{1,5})?(?:/(?:tcp|udp))?")
_VOLUME_RE = re.compile(r"[^\s:,]+:/[^\s,]*(?::(?:ro|rw))?")
_WORKDIR_RE = re.compile(r"/[^\s\x00-\x1f]*")


class DockerToolError(ValueError):
    """Error de validación o ejecución, ya saneado para el cliente."""


def _sanitize(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    return " ".join(text.split())[:MAX_ERROR_DETAIL_CHARS]


def _clip(data: bytes) -> tuple[str, bool]:
    return data[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace"), len(data) > MAX_OUTPUT_BYTES


def _docker(args: list[str], timeout: int, cwd: str | None = None) -> tuple[int, bytes, bytes]:
    try:
        proc = subprocess.run(
            ["docker", *args],
            shell=False,
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise DockerToolError(f"Tiempo de espera agotado ({timeout} s) al ejecutar docker {args[0]}.") from None
    except OSError:
        raise DockerToolError("No se pudo ejecutar el binario docker en el servidor.") from None
    return proc.returncode, proc.stdout, proc.stderr


def _check(rc: int, out: bytes, err: bytes, label: str) -> None:
    if rc != 0:
        detail = _sanitize(err or out)
        raise DockerToolError(f"docker {label} falló. Detalle: {detail}")


def _result(operation: str, out: bytes) -> dict[str, Any]:
    text, truncated = _clip(out)
    return {"operation": operation, "output": text, "truncated": truncated}


# Validators

def _validate_operation(operation: Any, allowed: tuple[str, ...], kind: str) -> str:
    if not isinstance(operation, str) or operation not in allowed:
        raise DockerToolError(f"Operación no permitida para {kind}. Valores admitidos: {', '.join(allowed)}.")
    return operation


def _validate_identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _IDENT_RE.fullmatch(value):
        raise DockerToolError(f"{field} debe ser un identificador válido (sin espacios, sin prefijo '-').")
    return value


def _validate_flag(value: Any, field: str, allowed: bool, allowed_op: str) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise DockerToolError(f"{field} debe ser booleano.")
    if value and not allowed:
        raise DockerToolError(f"{field}=True solo se admite con la operación {allowed_op}.")
    return value


def _validate_target(target: Any, operation: str) -> str:
    if target is None:
        raise DockerToolError(f"La operación {operation} requiere target.")
    return _validate_identifier(target, "target")


def _reject_target(target: Any, operation: str) -> None:
    if target is not None:
        raise DockerToolError(f"La operación {operation} no admite target.")


def _validate_tail(tail: Any) -> int:
    if tail is None:
        return TAIL_DEFAULT
    if isinstance(tail, bool) or not isinstance(tail, int):
        raise DockerToolError("tail debe ser un entero.")
    if not TAIL_MIN <= tail <= TAIL_MAX:
        raise DockerToolError(f"tail debe estar entre {TAIL_MIN} y {TAIL_MAX}.")
    return tail


def _validate_timeout(timeout: Any) -> int:
    if timeout is None:
        return FAST_TIMEOUT_SECONDS
    if isinstance(timeout, bool) or not isinstance(timeout, int):
        raise DockerToolError("timeout debe ser un entero.")
    if not 1 <= timeout <= SLOW_TIMEOUT_SECONDS:
        raise DockerToolError(f"timeout debe estar entre 1 y {SLOW_TIMEOUT_SECONDS} segundos.")
    return timeout


def _validate_command(command: Any) -> list[str]:
    if not isinstance(command, list) or not command:
        raise DockerToolError("command debe ser una lista no vacía de cadenas (no se admite una cadena plana).")
    for item in command:
        if not isinstance(item, str) or "\x00" in item:
            raise DockerToolError("Cada elemento de command debe ser una cadena válida.")
    return list(command)


def _validate_workdir(workdir: Any) -> str:
    if not isinstance(workdir, str) or not _WORKDIR_RE.fullmatch(workdir):
        raise DockerToolError("workdir debe ser una ruta absoluta dentro del contenedor, sin espacios.")
    return workdir


def _validate_user(user: Any) -> str:
    if not isinstance(user, str) or not _USER_RE.fullmatch(user):
        raise DockerToolError("user debe ser un nombre o UID válido.")
    return user


def _validate_list(value: Any, field: str, item_check) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise DockerToolError(f"{field} debe ser una lista de cadenas.")
    return [item_check(item) for item in value]


def _validate_port(port: Any) -> str:
    if not isinstance(port, str) or not _PORT_RE.fullmatch(port):
        raise DockerToolError("Cada puerto debe tener formato [ip:]host:contenedor[/tcp|udp].")
    return port


def _validate_volume(volume: Any) -> str:
    if not isinstance(volume, str) or not _VOLUME_RE.fullmatch(volume) or volume.startswith("-"):
        raise DockerToolError("Cada volumen debe tener formato origen:/ruta_contenedor[:ro|rw].")
    return volume


def _validate_service(service: Any) -> str:
    if not isinstance(service, str) or not _SERVICE_RE.fullmatch(service):
        raise DockerToolError("Cada servicio debe ser un nombre de servicio Compose válido.")
    return service


def _env_flags(env: Any) -> list[str]:
    if env is None:
        return []
    if not isinstance(env, dict):
        raise DockerToolError("env debe ser un objeto clave-valor de cadenas.")
    flags: list[str] = []
    for key, value in env.items():
        if not isinstance(key, str) or not _ENV_KEY_RE.fullmatch(key):
            raise DockerToolError(f"Nombre de variable de entorno no válido: {key!r}.")
        if not isinstance(value, str) or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise DockerToolError(f"Valor no válido para la variable de entorno {key}.")
        flags += ["-e", f"{key}={value}"]
    return flags


def _resolve_project(project_dir: Any) -> Path:
    if not isinstance(project_dir, str) or not project_dir.strip():
        raise DockerToolError("project_dir debe ser una ruta absoluta no vacía.")
    path = Path(project_dir.strip())
    if not path.is_absolute():
        raise DockerToolError("project_dir debe ser una ruta absoluta.")
    if not path.is_dir():
        raise DockerToolError("project_dir no es un directorio existente.")
    if not any((path / name).is_file() for name in COMPOSE_FILE_NAMES):
        raise DockerToolError("project_dir no contiene un fichero Compose (compose.yaml o docker-compose.yml).")
    return path


# Operations

def container_operation(
    operation: Any,
    target: Any = None,
    all: Any = False,
    tail: Any = TAIL_DEFAULT,
    force: Any = False,
    timeout: Any = None,
) -> dict[str, Any]:
    """Run one of the closed container operations: ps, inspect, logs, start, stop, restart, rm."""
    op = _validate_operation(operation, CONTAINER_OPERATIONS, "contenedores")
    include_all = _validate_flag(all, "all", op == "ps", "ps")
    forced = _validate_flag(force, "force", op == "rm", "rm")
    lines = _validate_tail(tail)
    limit = _validate_timeout(timeout)

    if op == "ps":
        _reject_target(target, op)
        args = ["ps", *(["-a"] if include_all else []), "--no-trunc", "--format", "{{json .}}"]
    else:
        container = _validate_target(target, op)
        if op == "inspect":
            args = ["inspect", container]
        elif op == "logs":
            args = ["logs", "--tail", str(lines), container]
        elif op == "rm":
            args = ["rm", *(["-f"] if forced else []), container]
        else:
            args = [op, container]

    rc, out, err = _docker(args, limit)
    if rc != 0 and op == "rm" and not forced and b"running" in err.lower():
        raise DockerToolError(
            "El contenedor está en marcha. Deténlo primero o usa force=True para forzar su eliminación."
        )
    _check(rc, out, err, op)
    return _result(op, out)


def run_container(
    image: Any,
    name: Any = None,
    command: Any = None,
    ports: Any = None,
    env: Any = None,
    volumes: Any = None,
    detach: Any = True,
    remove: Any = False,
    network: Any = None,
    workdir: Any = None,
) -> dict[str, Any]:
    """Create and start a container from structured parameters (no shell, no free-form flags)."""
    image_ref = _validate_identifier(image, "image")
    if not isinstance(detach, bool) or not isinstance(remove, bool):
        raise DockerToolError("detach y remove deben ser booleanos.")

    args = ["run"]
    if detach:
        args.append("-d")
    if remove:
        args.append("--rm")
    if name is not None:
        args += ["--name", _validate_identifier(name, "name")]
    for port in _validate_list(ports, "ports", _validate_port):
        args += ["-p", port]
    args += _env_flags(env)
    for volume in _validate_list(volumes, "volumes", _validate_volume):
        args += ["-v", volume]
    if network is not None:
        args += ["--network", _validate_identifier(network, "network")]
    if workdir is not None:
        args += ["-w", _validate_workdir(workdir)]
    args.append(image_ref)
    if command is not None:
        args += _validate_command(command)

    rc, out, err = _docker(args, SLOW_TIMEOUT_SECONDS)
    _check(rc, out, err, "run")
    return _result("run", out)


def exec_container(
    container: Any,
    command: Any,
    workdir: Any = None,
    user: Any = None,
    env: Any = None,
) -> dict[str, Any]:
    """Run one non-interactive command inside a running container; returns exit code and captured output."""
    container_ref = _validate_identifier(container, "container")
    argv = _validate_command(command)

    args = ["exec"]
    if workdir is not None:
        args += ["-w", _validate_workdir(workdir)]
    if user is not None:
        args += ["-u", _validate_user(user)]
    args += _env_flags(env)
    args += [container_ref, *argv]

    rc, out, err = _docker(args, FAST_TIMEOUT_SECONDS)
    stdout, out_truncated = _clip(out)
    stderr, err_truncated = _clip(err)
    return {
        "operation": "exec",
        "exit_code": rc,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": out_truncated or err_truncated,
    }


def image_operation(operation: Any, target: Any = None, force: Any = False) -> dict[str, Any]:
    """Run one of the closed image operations: images, pull, rmi."""
    op = _validate_operation(operation, IMAGE_OPERATIONS, "imágenes")
    forced = _validate_flag(force, "force", op == "rmi", "rmi")

    if op == "images":
        _reject_target(target, op)
        args = ["images", "--no-trunc", "--format", "{{json .}}"]
        limit = FAST_TIMEOUT_SECONDS
    elif op == "pull":
        args = ["pull", _validate_target(target, op)]
        limit = SLOW_TIMEOUT_SECONDS
    else:
        args = ["rmi", *(["-f"] if forced else []), _validate_target(target, op)]
        limit = FAST_TIMEOUT_SECONDS

    rc, out, err = _docker(args, limit)
    _check(rc, out, err, op)
    return _result(op, out)


def compose_operation(
    operation: Any,
    project_dir: Any,
    services: Any = None,
    tail: Any = TAIL_DEFAULT,
    volumes: Any = False,
    build: Any = False,
    force_recreate: Any = False,
) -> dict[str, Any]:
    """Run one of the closed Compose operations (ps, build, up, down, logs) inside an existing project directory."""
    op = _validate_operation(operation, COMPOSE_OPERATIONS, "Compose")
    cwd = _resolve_project(project_dir)
    service_names = _validate_list(services, "services", _validate_service)
    removes_volumes = _validate_flag(volumes, "volumes", op == "down", "down")
    rebuild = _validate_flag(build, "build", op == "up", "up")
    recreate = _validate_flag(force_recreate, "force_recreate", op == "up", "up")
    lines = _validate_tail(tail)

    if op == "down" and service_names:
        raise DockerToolError("La operación down no admite services; afecta al stack completo.")

    if op == "ps":
        args, limit = ["compose", "ps", *service_names], FAST_TIMEOUT_SECONDS
    elif op == "build":
        args, limit = ["compose", "build", *service_names], BUILD_TIMEOUT_SECONDS
    elif op == "up":
        args = ["compose", "up", "-d", *(["--build"] if rebuild else []),
                *(["--force-recreate"] if recreate else []), *service_names]
        limit = BUILD_TIMEOUT_SECONDS if rebuild else SLOW_TIMEOUT_SECONDS
    elif op == "down":
        args, limit = ["compose", "down", *(["-v"] if removes_volumes else [])], SLOW_TIMEOUT_SECONDS
    else:
        args = ["compose", "logs", "--no-color", "--tail", str(lines), *service_names]
        limit = FAST_TIMEOUT_SECONDS

    rc, out, err = _docker(args, limit, cwd=str(cwd))
    _check(rc, out, err, f"compose {op}")
    return _result(f"compose_{op}", out)

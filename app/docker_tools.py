from __future__ import annotations

import ipaddress
import re
import subprocess
from pathlib import Path
from typing import Any

CONTAINER_OPERATIONS = ("ps", "inspect", "logs", "start", "stop", "restart", "rm", "stats", "top", "diff")
IMAGE_OPERATIONS = ("images", "pull", "rmi", "inspect", "build", "tag", "prune")
COMPOSE_OPERATIONS = (
    "ps", "up", "down", "logs", "build", "pull", "restart", "stop", "start", "rm", "exec",
)
NETWORK_OPERATIONS = ("ls", "inspect", "create", "rm", "prune")
VOLUME_OPERATIONS = ("ls", "inspect", "create", "rm", "prune")
COMPOSE_FILE_NAMES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
RESTART_POLICIES = ("no", "always", "unless-stopped", "on-failure")
# Extra parameters accepted by each image operation (others must be left unset).
IMAGE_EXTRA_PARAMS: dict[str, set[str]] = {
    "tag": {"source"},
    "build": {"context_dir", "tag", "dockerfile", "build_args", "no_cache", "pull", "stage"},
}

MAX_OUTPUT_BYTES = 65536
MAX_ERROR_DETAIL_CHARS = 300
TAIL_DEFAULT = 100
TAIL_MIN = 1
TAIL_MAX = 1000
FAST_TIMEOUT_SECONDS = 30
SLOW_TIMEOUT_SECONDS = 120
BUILD_TIMEOUT_SECONDS = 600

# Identifiers (containers, images, networks, users) may not start with "-", so they can never act as CLI flags.
_IDENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,254}")
_SERVICE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_ENV_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_KV_KEY_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.\-/]{0,127}")
_USER_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,63}")
_HOSTNAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
_SINCE_RE = re.compile(r"[0-9][0-9A-Za-z.:+\-]{0,63}")
_PORT_RE = re.compile(r"(?:\d{1,3}(?:\.\d{1,3}){3}:)?\d{1,5}(?::\d{1,5})?(?:/(?:tcp|udp))?")
_VOLUME_RE = re.compile(r"[^\s:,]+:/[^\s,]*(?::(?:ro|rw))?")
_WORKDIR_RE = re.compile(r"/[^\s\x00-\x1f]*")
_KV_VALUE_MAX = 1024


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


def _require_force(value: Any, operation: str) -> None:
    """Destructive bulk operations (prune, compose rm) must be confirmed explicitly with force=True."""
    if _validate_flag(value, "force", True, operation) is not True:
        raise DockerToolError(f"La operación {operation} exige force=True explícito.")


def _validate_target(target: Any, operation: str) -> str:
    if target is None:
        raise DockerToolError(f"La operación {operation} requiere target.")
    return _validate_identifier(target, "target")


def _reject_target(target: Any, operation: str) -> None:
    if target is not None:
        raise DockerToolError(f"La operación {operation} no admite target.")


def _reject_extra(operation: str, allowed: set[str], given: dict[str, Any]) -> None:
    """Reject optional parameters that were set (not None/False) but do not apply to this operation."""
    for name, value in given.items():
        if name not in allowed and value is not None and value is not False:
            raise DockerToolError(f"La operación {operation} no admite el parámetro {name}.")


def _validate_tail(tail: Any) -> int:
    if tail is None:
        return TAIL_DEFAULT
    if isinstance(tail, bool) or not isinstance(tail, int):
        raise DockerToolError("tail debe ser un entero.")
    if not TAIL_MIN <= tail <= TAIL_MAX:
        raise DockerToolError(f"tail debe estar entre {TAIL_MIN} y {TAIL_MAX}.")
    return tail


def _validate_timeout(timeout: Any, default: int = FAST_TIMEOUT_SECONDS) -> int:
    if timeout is None:
        return default
    if isinstance(timeout, bool) or not isinstance(timeout, int):
        raise DockerToolError("timeout debe ser un entero.")
    if not 1 <= timeout <= BUILD_TIMEOUT_SECONDS:
        raise DockerToolError(f"timeout debe estar entre 1 y {BUILD_TIMEOUT_SECONDS} segundos.")
    return timeout


def _validate_since(since: Any) -> str:
    if not isinstance(since, str) or not _SINCE_RE.fullmatch(since):
        raise DockerToolError("since debe ser una duración (p. ej. 10m, 1h) o un timestamp RFC3339, sin espacios.")
    return since


def _validate_restart_policy(restart: Any) -> str:
    if not isinstance(restart, str) or restart not in RESTART_POLICIES:
        raise DockerToolError(f"restart debe ser uno de: {', '.join(RESTART_POLICIES)}.")
    return restart


def _validate_kv_dict(value: Any, field: str) -> dict[str, str]:
    """Validate a dict[str, str] used for labels/build_args; keys cannot contain '=', spaces or a leading '-'."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise DockerToolError(f"{field} debe ser un objeto clave-valor de cadenas.")
    result: dict[str, str] = {}
    for key, val in value.items():
        if not isinstance(key, str) or not _KV_KEY_RE.fullmatch(key):
            raise DockerToolError(f"Clave no válida en {field}: {key!r}.")
        if (
            not isinstance(val, str)
            or len(val) > _KV_VALUE_MAX
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in val)
        ):
            raise DockerToolError(f"Valor no válido en {field} para la clave {key}.")
        result[key] = val
    return result


def _validate_subnet(subnet: Any) -> str:
    if not isinstance(subnet, str) or "/" not in subnet:
        raise DockerToolError("subnet debe ser un bloque CIDR, p. ej. 172.28.0.0/16.")
    try:
        ipaddress.ip_network(subnet, strict=False)
    except ValueError:
        raise DockerToolError("subnet debe ser un bloque CIDR válido, p. ej. 172.28.0.0/16.") from None
    return subnet


def _resolve_build_context(context_dir: Any, dockerfile: Any) -> tuple[str, str | None]:
    """Return (context, dockerfile) as absolute paths; dockerfile must be a file confined to the context."""
    if not isinstance(context_dir, str) or not context_dir.strip():
        raise DockerToolError("context_dir debe ser una ruta absoluta no vacía.")
    context = Path(context_dir.strip())
    if not context.is_absolute():
        raise DockerToolError("context_dir debe ser una ruta absoluta.")
    if not context.is_dir():
        raise DockerToolError("context_dir no es un directorio existente.")
    context = context.resolve()

    if dockerfile is None:
        return str(context), None
    if not isinstance(dockerfile, str) or not dockerfile.strip() or "\x00" in dockerfile:
        raise DockerToolError("dockerfile debe ser una ruta no vacía.")
    candidate = Path(dockerfile.strip())
    if not candidate.is_absolute():
        candidate = context / candidate
    resolved = candidate.resolve()  # follows symlinks: links escaping the context are rejected below
    if not resolved.is_relative_to(context) or not resolved.is_file():
        raise DockerToolError("dockerfile debe ser un fichero existente dentro de context_dir.")
    return str(context), str(resolved)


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


def _validate_hostname(hostname: Any) -> str:
    if not isinstance(hostname, str) or not _HOSTNAME_RE.fullmatch(hostname):
        raise DockerToolError("hostname debe ser un nombre de host válido.")
    return hostname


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


def _kv_flags(flag: str, pairs: dict[str, str]) -> list[str]:
    flags: list[str] = []
    for key, value in pairs.items():
        flags += [flag, f"{key}={value}"]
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
    since: Any = None,
    timestamps: Any = False,
) -> dict[str, Any]:
    """Run one of the closed container operations: ps, inspect, logs, start, stop, restart, rm, stats, top, diff."""
    op = _validate_operation(operation, CONTAINER_OPERATIONS, "contenedores")
    include_all = _validate_flag(all, "all", op == "ps", "ps")
    forced = _validate_flag(force, "force", op == "rm", "rm")
    show_timestamps = _validate_flag(timestamps, "timestamps", op == "logs", "logs")
    since_value = None if since is None else _validate_since(since)
    if since_value is not None and op != "logs":
        raise DockerToolError("since solo se admite con la operación logs.")
    lines = _validate_tail(tail)
    limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)

    if op == "ps":
        _reject_target(target, op)
        args = ["ps", *(["-a"] if include_all else []), "--no-trunc", "--format", "{{json .}}"]
    else:
        container = _validate_target(target, op)
        if op == "inspect":
            args = ["inspect", container]
        elif op == "logs":
            args = [
                "logs", "--tail", str(lines),
                *(["--since", since_value] if since_value is not None else []),
                *(["-t"] if show_timestamps else []),
                container,
            ]
        elif op == "rm":
            args = ["rm", *(["-f"] if forced else []), container]
        elif op == "stats":
            args = ["stats", "--no-stream", "--format", "{{json .}}", container]
        else:  # start, stop, restart, top, diff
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
    restart: Any = None,
    labels: Any = None,
    hostname: Any = None,
    user: Any = None,
    timeout: Any = None,
) -> dict[str, Any]:
    """Create and start a container from structured parameters (no shell, no free-form flags)."""
    image_ref = _validate_identifier(image, "image")
    if not isinstance(detach, bool) or not isinstance(remove, bool):
        raise DockerToolError("detach y remove deben ser booleanos.")
    restart_policy = None if restart is None else _validate_restart_policy(restart)
    label_pairs = _validate_kv_dict(labels, "labels")
    limit = _validate_timeout(timeout, SLOW_TIMEOUT_SECONDS)

    args = ["run"]
    if detach:
        args.append("-d")
    if remove:
        args.append("--rm")
    if name is not None:
        args += ["--name", _validate_identifier(name, "name")]
    if restart_policy is not None:
        args += ["--restart", restart_policy]
    for port in _validate_list(ports, "ports", _validate_port):
        args += ["-p", port]
    args += _env_flags(env)
    for volume in _validate_list(volumes, "volumes", _validate_volume):
        args += ["-v", volume]
    if network is not None:
        args += ["--network", _validate_identifier(network, "network")]
    if workdir is not None:
        args += ["-w", _validate_workdir(workdir)]
    args += _kv_flags("--label", label_pairs)
    if hostname is not None:
        args += ["--hostname", _validate_hostname(hostname)]
    if user is not None:
        args += ["--user", _validate_user(user)]
    args.append(image_ref)
    if command is not None:
        args += _validate_command(command)

    rc, out, err = _docker(args, limit)
    _check(rc, out, err, "run")
    return _result("run", out)


def exec_container(
    container: Any,
    command: Any,
    workdir: Any = None,
    user: Any = None,
    env: Any = None,
    timeout: Any = None,
) -> dict[str, Any]:
    """Run one non-interactive command inside a running container; returns exit code and captured output."""
    container_ref = _validate_identifier(container, "container")
    argv = _validate_command(command)
    limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)

    args = ["exec"]
    if workdir is not None:
        args += ["-w", _validate_workdir(workdir)]
    if user is not None:
        args += ["-u", _validate_user(user)]
    args += _env_flags(env)
    args += [container_ref, *argv]

    rc, out, err = _docker(args, limit)
    stdout, out_truncated = _clip(out)
    stderr, err_truncated = _clip(err)
    return {
        "operation": "exec",
        "exit_code": rc,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": out_truncated or err_truncated,
    }


def image_operation(
    operation: Any,
    target: Any = None,
    force: Any = False,
    timeout: Any = None,
    source: Any = None,
    context_dir: Any = None,
    tag: Any = None,
    dockerfile: Any = None,
    build_args: Any = None,
    no_cache: Any = False,
    pull: Any = False,
    stage: Any = None,
) -> dict[str, Any]:
    """Run one of the closed image operations: images, pull, rmi, inspect, build, tag, prune.

    In ``build`` the Dockerfile stage is passed as ``stage`` (``target`` is the generic image
    reference used by pull/rmi/inspect/tag, so it cannot also mean the build stage).
    """
    op = _validate_operation(operation, IMAGE_OPERATIONS, "imágenes")
    # Parameters that only apply to tag/build; any other operation must leave them unset.
    _reject_extra(
        op,
        IMAGE_EXTRA_PARAMS.get(op, set()),
        {"source": source, "context_dir": context_dir, "tag": tag, "dockerfile": dockerfile,
         "build_args": build_args, "no_cache": no_cache, "pull": pull, "stage": stage},
    )
    forced = _validate_flag(force, "force", op in ("rmi", "prune"), "rmi/prune")

    if op == "images":
        _reject_target(target, op)
        args = ["images", "--no-trunc", "--format", "{{json .}}"]
        limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)
    elif op == "pull":
        args = ["pull", _validate_target(target, op)]
        limit = _validate_timeout(timeout, SLOW_TIMEOUT_SECONDS)
    elif op == "rmi":
        args = ["rmi", *(["-f"] if forced else []), _validate_target(target, op)]
        limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)
    elif op == "inspect":
        args = ["image", "inspect", _validate_target(target, op)]
        limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)
    elif op == "tag":
        args = ["tag", _validate_identifier(source, "source"), _validate_identifier(target, "target")]
        limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)
    elif op == "prune":
        _require_force(force, op)
        _reject_target(target, op)
        args = ["image", "prune", "-f"]
        limit = _validate_timeout(timeout, SLOW_TIMEOUT_SECONDS)
    else:  # build
        _reject_target(target, "build")
        context, dockerfile_path = _resolve_build_context(context_dir, dockerfile)
        image_tag = _validate_identifier(tag, "tag")
        build_pairs = _validate_kv_dict(build_args, "build_args")
        stage_name = None if stage is None else _validate_identifier(stage, "stage")
        limit = _validate_timeout(timeout, BUILD_TIMEOUT_SECONDS)
        args = [
            "build", "-t", image_tag,
            *(["-f", dockerfile_path] if dockerfile_path is not None else []),
            *_kv_flags("--build-arg", build_pairs),
            *(["--no-cache"] if _validate_flag(no_cache, "no_cache", True, "build") else []),
            *(["--pull"] if _validate_flag(pull, "pull", True, "build") else []),
            *(["--target", stage_name] if stage_name is not None else []),
            context,
        ]

    rc, out, err = _docker(args, limit)
    _check(rc, out, err, op)
    return _result(op, out)


def compose_operation(
    operation: Any,
    project_dir: Any,
    services: Any = None,
    tail: Any = TAIL_DEFAULT,
    volumes: Any = False,
    timeout: Any = None,
    build: Any = False,
    force_recreate: Any = False,
    remove_orphans: Any = False,
    no_cache: Any = False,
    pull: Any = False,
    force: Any = False,
    service: Any = None,
    command: Any = None,
) -> dict[str, Any]:
    """Run one of the closed Compose operations inside an existing project directory."""
    op = _validate_operation(operation, COMPOSE_OPERATIONS, "Compose")
    cwd = _resolve_project(project_dir)
    removes_volumes = _validate_flag(volumes, "volumes", op == "down", "down")
    lines = _validate_tail(tail)
    uses_build = _validate_flag(build, "build", op == "up", "up")
    recreate = _validate_flag(force_recreate, "force_recreate", op == "up", "up")
    orphans = _validate_flag(remove_orphans, "remove_orphans", op == "up", "up")
    builds_no_cache = _validate_flag(no_cache, "no_cache", op == "build", "build")
    builds_pull = _validate_flag(pull, "pull", op == "build", "build")

    if op == "exec":
        if services is not None:
            raise DockerToolError("La operación exec usa service (un único servicio), no services.")
        service_ref = _validate_service(service)
        argv = _validate_command(command)
        limit = _validate_timeout(timeout, FAST_TIMEOUT_SECONDS)
        rc, out, err = _docker(["compose", "exec", "-T", service_ref, *argv], limit, cwd=str(cwd))
        stdout, out_truncated = _clip(out)
        stderr, err_truncated = _clip(err)
        return {
            "operation": "compose_exec",
            "exit_code": rc,
            "stdout": stdout,
            "stderr": stderr,
            "truncated": out_truncated or err_truncated,
        }

    if service is not None or command is not None:
        raise DockerToolError("service y command solo se admiten con la operación exec.")
    service_names = _validate_list(services, "services", _validate_service)
    _validate_flag(force, "force", op == "rm", "rm")
    if op == "rm":
        _require_force(force, op)

    if op == "down" and service_names:
        raise DockerToolError("La operación down no admite services; afecta al stack completo.")

    if op == "ps":
        args, default = ["compose", "ps", *service_names], FAST_TIMEOUT_SECONDS
    elif op == "up":
        args = [
            "compose", "up", "-d",
            *(["--build"] if uses_build else []),
            *(["--force-recreate"] if recreate else []),
            *(["--remove-orphans"] if orphans else []),
            *service_names,
        ]
        default = BUILD_TIMEOUT_SECONDS if uses_build else SLOW_TIMEOUT_SECONDS
    elif op == "down":
        args, default = ["compose", "down", *(["-v"] if removes_volumes else [])], SLOW_TIMEOUT_SECONDS
    elif op == "build":
        args = [
            "compose", "build",
            *(["--no-cache"] if builds_no_cache else []),
            *(["--pull"] if builds_pull else []),
            *service_names,
        ]
        default = BUILD_TIMEOUT_SECONDS
    elif op == "pull":
        args, default = ["compose", "pull", *service_names], SLOW_TIMEOUT_SECONDS
    elif op in ("restart", "stop", "start"):
        args, default = ["compose", op, *service_names], FAST_TIMEOUT_SECONDS
    elif op == "rm":
        args, default = ["compose", "rm", "-f", "-s", *service_names], FAST_TIMEOUT_SECONDS
    else:  # logs
        args = ["compose", "logs", "--no-color", "--tail", str(lines), *service_names]
        default = FAST_TIMEOUT_SECONDS

    limit = _validate_timeout(timeout, default)
    rc, out, err = _docker(args, limit, cwd=str(cwd))
    _check(rc, out, err, f"compose {op}")
    return _result(f"compose_{op}", out)


def network_operation(
    operation: Any,
    target: Any = None,
    driver: Any = None,
    subnet: Any = None,
    internal: Any = False,
    force: Any = False,
) -> dict[str, Any]:
    """Run one of the closed network operations: ls, inspect, create, rm, prune."""
    op = _validate_operation(operation, NETWORK_OPERATIONS, "redes")
    is_internal = _validate_flag(internal, "internal", op == "create", "create")
    _reject_extra(op, {"driver", "subnet", "internal", "force", "target"} if op == "create" else {"force", "target"},
                  {"driver": driver, "subnet": subnet})
    _validate_flag(force, "force", op == "prune", "prune")

    if op == "ls":
        _reject_target(target, op)
        args = ["network", "ls", "--no-trunc", "--format", "{{json .}}"]
    elif op == "prune":
        _require_force(force, op)
        _reject_target(target, op)
        args = ["network", "prune", "-f"]
    elif op == "create":
        name = _validate_target(target, op)
        create_args = ["network", "create"]
        if driver is not None:
            create_args += ["--driver", _validate_identifier(driver, "driver")]
        if subnet is not None:
            create_args += ["--subnet", _validate_subnet(subnet)]
        if is_internal:
            create_args.append("--internal")
        args = [*create_args, name]
    else:  # inspect, rm
        args = ["network", op, _validate_target(target, op)]

    rc, out, err = _docker(args, FAST_TIMEOUT_SECONDS if op != "prune" else SLOW_TIMEOUT_SECONDS)
    _check(rc, out, err, f"network {op}")
    return _result(f"network_{op}", out)


def volume_operation(
    operation: Any,
    target: Any = None,
    driver: Any = None,
    labels: Any = None,
    force: Any = False,
) -> dict[str, Any]:
    """Run one of the closed volume operations: ls, inspect, create, rm, prune."""
    op = _validate_operation(operation, VOLUME_OPERATIONS, "volúmenes")
    forced = _validate_flag(force, "force", op in ("rm", "prune"), "rm/prune")
    _reject_extra(op, {"driver", "labels", "force", "target"} if op == "create" else {"force", "target"},
                  {"driver": driver, "labels": labels})

    if op == "ls":
        _reject_target(target, op)
        args = ["volume", "ls", "--format", "{{json .}}"]
    elif op == "prune":
        _require_force(force, op)
        _reject_target(target, op)
        args = ["volume", "prune", "-f"]
    elif op == "create":
        name = _validate_target(target, op)
        create_args = ["volume", "create"]
        if driver is not None:
            create_args += ["--driver", _validate_identifier(driver, "driver")]
        create_args += _kv_flags("--label", _validate_kv_dict(labels, "labels"))
        args = [*create_args, name]
    elif op == "rm":
        args = ["volume", "rm", *(["-f"] if forced else []), _validate_target(target, op)]
    else:  # inspect
        args = ["volume", "inspect", _validate_target(target, op)]

    rc, out, err = _docker(args, FAST_TIMEOUT_SECONDS if op != "prune" else SLOW_TIMEOUT_SECONDS)
    _check(rc, out, err, f"volume {op}")
    return _result(f"volume_{op}", out)

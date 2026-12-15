from __future__ import annotations

import asyncio
import contextvars
import hmac
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Literal

import uvicorn
from mcp.server import MCPServer

from . import docker_tools, filesystem, git_tools, memory

logging.basicConfig(
    level=os.environ.get("MCP_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("mcp-server")

mcp = MCPServer("ubuntu-shared-tools", log_level=os.environ.get("MCP_LOG_LEVEL", "INFO").upper())


# Memory tools: one shared SQLite knowledge graph for all connected clients.

@mcp.tool()
def memory_create_entity(name: str, entity_type: str = "concept", observations: list[str] | None = None) -> dict[str, Any]:
    """Create an entity in shared persistent memory, optionally with initial observations."""
    return memory.create_entity(name, entity_type, observations)


@mcp.tool()
def memory_add_observations(name: str, observations: list[str]) -> dict[str, Any]:
    """Append observations to an existing memory entity."""
    return memory.add_observations(name, observations)


@mcp.tool()
def memory_create_relation(source: str, target: str, relation_type: str) -> dict[str, str]:
    """Create a directed relation between two existing memory entities."""
    return memory.create_relation(source, target, relation_type)


@mcp.tool()
def memory_search(query: str, limit: int = 20) -> list[dict[str, Any]]:
    """Search shared memory by entity name, type, or observation text."""
    return memory.search_memory(query, limit)


@mcp.tool()
def memory_open_entity(name: str) -> dict[str, Any]:
    """Retrieve an entity, all its observations, and its incoming/outgoing relations."""
    return memory.open_entity(name)


@mcp.tool()
def memory_delete_entity(name: str) -> dict[str, str]:
    """Delete an entity and its associated observations and relations."""
    return memory.delete_entity(name)


# Filesystem tools: every path is checked against the three configured roots.

@mcp.tool()
def fs_read_file(path: str) -> str:
    """Read a UTF-8 text file inside an authorized directory (maximum 5 MiB)."""
    return filesystem.read_file(path)


@mcp.tool()
def fs_read_multiple_files(paths: list[str]) -> str:
    """Read several UTF-8 text files inside authorized directories."""
    return filesystem.read_multiple_files(paths)


@mcp.tool()
def fs_write_file(path: str, content: str, overwrite: bool = False) -> str:
    """Write a UTF-8 file. Existing files are protected unless overwrite=true."""
    return filesystem.write_file(path, content, overwrite)


@mcp.tool()
def fs_edit_file(path: str, old_text: str, new_text: str) -> str:
    """Replace one exact, unique text occurrence in an authorized file."""
    return filesystem.edit_file(path, old_text, new_text)


@mcp.tool()
def fs_list_directory(path: str) -> list[dict[str, str]]:
    """List files and directories at an authorized absolute path."""
    return filesystem.list_directory(path)


@mcp.tool()
def fs_directory_tree(path: str, max_depth: int = 3) -> str:
    """Render a directory tree, skipping common dependency and VCS directories."""
    return filesystem.directory_tree(path, max_depth)


@mcp.tool()
def fs_search_files(path: str, query: str, search_content: bool = False, max_results: int = 50) -> list[dict[str, str]]:
    """Search filenames, optionally UTF-8 file contents, below an authorized directory."""
    return filesystem.search_files(path, query, search_content, max_results)


@mcp.tool()
def fs_get_file_info(path: str) -> dict[str, Any]:
    """Return metadata for an authorized file or directory."""
    return filesystem.get_file_info(path)


# Git tool: fixed operations on any repository given by absolute path; no shell, no free-form arguments.

_client_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("mcp_client", default="desconocido")


@mcp.tool()
async def git_repo(
    operation: Literal["status", "log", "pull"],
    path: str,
    limit: int | None = None,
) -> dict[str, Any]:
    """Run status, log (limit 1..50, default 10), or pull (fast-forward only) on the Git repository at an absolute path."""
    started = time.monotonic()
    client = _client_ctx.get()
    outcome = "error"
    try:
        result = await asyncio.to_thread(git_tools.run_operation, operation, path, limit)
        outcome = "ok"
        return result
    finally:
        duration_ms = int((time.monotonic() - started) * 1000)
        log.info(
            "git_repo operation=%s path=%s result=%s duration_ms=%d client=%s",
            operation, path, outcome, duration_ms, client,
        )


# Docker tools: closed operations through the docker CLI (shell=False), each call audited.

async def _docker_audited(tool: str, operation: str, target: str | None, fn, *args, **kwargs) -> dict[str, Any]:
    started = time.monotonic()
    client = _client_ctx.get()
    outcome = "error"
    try:
        result = await asyncio.to_thread(fn, *args, **kwargs)
        outcome = "ok"
        return result
    finally:
        duration_ms = int((time.monotonic() - started) * 1000)
        log.info(
            "%s operation=%s target=%s result=%s duration_ms=%d client=%s",
            tool, operation, target or "-", outcome, duration_ms, client,
        )


@mcp.tool()
async def docker_container(
    operation: Literal["ps", "inspect", "logs", "start", "stop", "restart", "rm"],
    target: str | None = None,
    all: bool = False,
    tail: int = 100,
    force: bool = False,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Container operations: ps (all=true includes stopped), inspect, logs (tail 1..1000), start, stop, restart, rm (force=true required to remove a running container)."""
    return await _docker_audited(
        "docker_container", operation, target, docker_tools.container_operation,
        operation, target, all=all, tail=tail, force=force, timeout=timeout,
    )


@mcp.tool()
async def docker_run(
    image: str,
    name: str | None = None,
    command: list[str] | None = None,
    ports: list[str] | None = None,
    env: dict[str, str] | None = None,
    volumes: list[str] | None = None,
    detach: bool = True,
    remove: bool = False,
    network: str | None = None,
    workdir: str | None = None,
) -> dict[str, Any]:
    """Create and start a container from structured parameters. ports: 'host:container[/tcp|udp]'; volumes: 'src:/dst[:ro|rw]'; command: argv list."""
    return await _docker_audited(
        "docker_run", "run", image, docker_tools.run_container,
        image, name=name, command=command, ports=ports, env=env, volumes=volumes,
        detach=detach, remove=remove, network=network, workdir=workdir,
    )


@mcp.tool()
async def docker_exec(
    container: str,
    command: list[str],
    workdir: str | None = None,
    user: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run a non-interactive command (argv list, no shell, no TTY) inside a running container. Returns exit_code, stdout, stderr."""
    return await _docker_audited(
        "docker_exec", "exec", container, docker_tools.exec_container,
        container, command, workdir=workdir, user=user, env=env,
    )


@mcp.tool()
async def docker_image(
    operation: Literal["images", "pull", "rmi"],
    target: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Image operations: images (list), pull (image reference), rmi (force=true required to force removal)."""
    return await _docker_audited(
        "docker_image", operation, target, docker_tools.image_operation,
        operation, target, force=force,
    )


@mcp.tool()
async def docker_compose(
    operation: Literal["ps", "build", "up", "down", "logs"],
    project_dir: str,
    services: list[str] | None = None,
    tail: int = 100,
    volumes: bool = False,
    build: bool = False,
    force_recreate: bool = False,
) -> dict[str, Any]:
    """Compose operations on an absolute project directory containing a compose file: ps, build, up (-d), down, logs. volumes=true removes volumes on down. build=true (up only) adds --build; force_recreate=true (up only) adds --force-recreate. build uses an extended timeout."""
    return await _docker_audited(
        "docker_compose", operation, project_dir, docker_tools.compose_operation,
        operation, project_dir, services=services, tail=tail, volumes=volumes,
        build=build, force_recreate=force_recreate,
    )


class BearerAuthMiddleware:
    """Small static bearer-token gate for the LAN-hosted MCP endpoint."""

    def __init__(self, app, token: str):
        self.app = app
        self.expected = f"Bearer {token}".encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path == "/healthz":
            body = b'{"status":"ok","service":"ubuntu-shared-tools"}'
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
            })
            await send({"type": "http.response.body", "body": body})
            return

        if path == "/mcp":
            headers = {k.lower(): v for k, v in scope.get("headers", [])}
            supplied = headers.get(b"authorization", b"")
            if not hmac.compare_digest(supplied, self.expected):
                body = b'{"error":"unauthorized"}'
                await send({
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"www-authenticate", b"Bearer"),
                    ],
                })
                await send({"type": "http.response.body", "body": body})
                return

            # Authenticated: expose client origin for audit logs (never the Authorization header).
            ctx_token = _client_ctx.set(_describe_client(scope, headers))
            try:
                await self.app(scope, receive, send)
            finally:
                _client_ctx.reset(ctx_token)
            return

        await self.app(scope, receive, send)


def _describe_client(scope, headers: dict[bytes, bytes]) -> str:
    client = scope.get("client")
    ip = client[0] if client else "desconocido"
    agent = headers.get(b"user-agent", b"").decode("latin-1", "replace")
    agent = "".join(ch for ch in agent if ch.isprintable())[:80]
    return f"{ip} ua={agent or '-'}"


def main() -> None:
    memory.init_db()
    token = os.environ.get("MCP_BEARER_TOKEN", "").strip()
    if len(token) < 32:
        raise RuntimeError("MCP_BEARER_TOKEN no está configurado o es demasiado corto.")

    host = os.environ.get("MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("MCP_PORT", "8000"))

    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        host=host,
    )
    app = BearerAuthMiddleware(mcp_app, token)

    log.info("MCP server listening on %s:%s/mcp", host, port)
    log.info("Allowed filesystem roots: %s", filesystem.allowed_roots())
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()

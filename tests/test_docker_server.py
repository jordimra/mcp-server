from __future__ import annotations

import asyncio
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import docker_tools, server

TOKEN = "t" * 40
PASSTHROUGH = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE") if k in os.environ}
PATCH_RUN = "app.docker_tools.subprocess.run"


def _asgi_request(app, headers: list[tuple[bytes, bytes]], path: str = "/mcp") -> tuple[int, bytes]:
    scope = {"type": "http", "path": path, "headers": headers, "client": ("192.0.2.7", 5000)}
    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, body


def _completed(out: bytes = b"ok", rc: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=out, stderr=b"")


class DockerGatewayAuthTests(unittest.TestCase):
    def test_docker_endpoint_without_token_is_rejected_before_tools(self) -> None:
        reached: list[str] = []

        async def inner(scope, receive, send):
            reached.append(scope["path"])
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        app = server.BearerAuthMiddleware(inner, TOKEN)
        status, body = _asgi_request(app, [])
        self.assertEqual(status, 401)
        self.assertEqual(body, b'{"error":"unauthorized"}')
        self.assertEqual(reached, [])


class DockerToolsRegisteredTests(unittest.TestCase):
    def test_five_docker_tools_are_callable_with_mocked_docker(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as project:
            Path(project, "compose.yaml").write_text("services: {}\n", encoding="utf-8")
            calls = [
                (server.docker_container("ps"), b"{}"),
                (server.docker_run("alpine", command=["echo", "hi"]), b"abc"),
                (server.docker_exec("web", ["ls"]), b"file"),
                (server.docker_image("images"), b"{}"),
                (server.docker_compose("ps", project), b""),
            ]
            with patch.dict(os.environ, PASSTHROUGH, clear=True):
                for coro, out in calls:
                    with self.subTest(tool=coro.__qualname__), patch(PATCH_RUN, return_value=_completed(out)):
                        with self.assertLogs("mcp-server", level="INFO"):
                            result = asyncio.run(coro)
                        self.assertIsInstance(result, dict)


class DockerAuditTests(unittest.TestCase):
    def test_success_is_audited_with_required_fields(self) -> None:
        with patch(PATCH_RUN, return_value=_completed()), patch.dict(os.environ, PASSTHROUGH, clear=True):
            with self.assertLogs("mcp-server", level="INFO") as logs:
                asyncio.run(server.docker_container("inspect", target="web"))
        line = next(r for r in logs.output if "docker_container" in r)
        for field in ("operation=inspect", "target=web", "result=ok", "duration_ms=", "client="):
            self.assertIn(field, line)
        self.assertNotIn(TOKEN, "\n".join(logs.output))

    def test_failure_is_audited_as_error_and_reraised(self) -> None:
        with patch(PATCH_RUN, return_value=_completed(rc=1)), patch.dict(os.environ, PASSTHROUGH, clear=True):
            with self.assertLogs("mcp-server", level="INFO") as logs:
                with self.assertRaises(ValueError):
                    asyncio.run(server.docker_exec("web", "ls -la"))  # flat string -> validation error
        line = next(r for r in logs.output if "docker_exec" in r)
        self.assertIn("result=error", line)
        self.assertIn("target=web", line)

    def test_compose_audit_target_is_project_dir(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as project:
            Path(project, "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
            with patch(PATCH_RUN, return_value=_completed()), patch.dict(os.environ, PASSTHROUGH, clear=True):
                with self.assertLogs("mcp-server", level="INFO") as logs:
                    asyncio.run(server.docker_compose("ps", project))
        self.assertTrue(any("docker_compose" in r and "result=ok" in r for r in logs.output))

    def test_compose_build_and_up_with_flags_call_docker(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as project:
            Path(project, "compose.yaml").write_text("services: {}\n", encoding="utf-8")
            with patch(PATCH_RUN, return_value=_completed()) as run, patch.dict(os.environ, PASSTHROUGH, clear=True):
                with self.assertLogs("mcp-server", level="INFO"):
                    asyncio.run(server.docker_compose("build", project))
                    self.assertEqual(run.call_args.args[0], ["docker", "compose", "build"])
                    self.assertEqual(run.call_args.kwargs["timeout"], docker_tools.BUILD_TIMEOUT_SECONDS)
                    asyncio.run(server.docker_compose("up", project, build=True, force_recreate=True))
                    self.assertEqual(
                        run.call_args.args[0],
                        ["docker", "compose", "up", "-d", "--build", "--force-recreate"],
                    )
            with patch(PATCH_RUN, return_value=_completed()), patch.dict(os.environ, PASSTHROUGH, clear=True):
                with self.assertLogs("mcp-server", level="INFO"):
                    with self.assertRaises(ValueError):
                        asyncio.run(server.docker_compose("ps", project, build=True))


if __name__ == "__main__":
    unittest.main()

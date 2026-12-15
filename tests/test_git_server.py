from __future__ import annotations

import asyncio
import gc
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import server

TOKEN = "t" * 40
PASSTHROUGH = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE") if k in os.environ}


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


class BearerGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[str] = []

        async def inner(scope, receive, send):
            self.calls.append(scope["path"])
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        self.app = server.BearerAuthMiddleware(inner, TOKEN)

    def test_missing_token_returns_401_and_does_not_reach_tool(self) -> None:
        status, body = _asgi_request(self.app, [])
        self.assertEqual(status, 401)
        self.assertEqual(body, b'{"error":"unauthorized"}')
        self.assertEqual(self.calls, [])

    def test_invalid_token_returns_401(self) -> None:
        status, _ = _asgi_request(self.app, [(b"authorization", b"Bearer " + b"x" * 40)])
        self.assertEqual(status, 401)
        self.assertEqual(self.calls, [])

    def test_valid_token_reaches_app(self) -> None:
        status, _ = _asgi_request(self.app, [(b"authorization", f"Bearer {TOKEN}".encode())])
        self.assertEqual(status, 200)
        self.assertEqual(self.calls, ["/mcp"])


class GitToolAuditTests(unittest.TestCase):
    def test_audit_log_has_fields_and_never_contains_token(self) -> None:
        captured: list[str] = []

        async def inner(scope, receive, send):
            # Simulates the authenticated /mcp path invoking the git tool.
            with self.assertRaises(Exception):
                await server.git_repo("log", 999)  # out-of-range -> error path, still audited
            captured.append("done")
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        app = server.BearerAuthMiddleware(inner, TOKEN)
        headers = [(b"authorization", f"Bearer {TOKEN}".encode()), (b"user-agent", b"test-client/1.0")]
        with patch.dict(os.environ, {"MCP_GIT_REPO_PATH": str(Path.cwd()), "MCP_GIT_EXPECTED_REMOTE": "r"}, clear=True):
            with self.assertLogs("mcp-server", level="INFO") as logs:
                _asgi_request(app, headers)

        self.assertEqual(captured, ["done"])
        line = next(r for r in logs.output if "git_repo" in r)
        for field in ("operation=log", "result=error", "duration_ms=", "client=192.0.2.7 ua=test-client/1.0"):
            self.assertIn(field, line)
        self.assertNotIn(TOKEN, "\n".join(logs.output))
        self.assertNotIn("authorization", "\n".join(logs.output).lower())


class GitToolSuccessAuditTests(unittest.TestCase):
    def test_successful_status_is_audited_as_ok(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "https://example.invalid/r.git"], check=True)
            env = {**PASSTHROUGH, "MCP_GIT_REPO_PATH": str(repo), "MCP_GIT_EXPECTED_REMOTE": "https://example.invalid/r.git"}
            with patch.dict(os.environ, env, clear=True):
                with self.assertLogs("mcp-server", level="INFO") as logs:
                    asyncio.run(server.git_repo("status"))
            self.assertTrue(any("operation=status result=ok" in r for r in logs.output))
            gc.collect()


if __name__ == "__main__":
    unittest.main()

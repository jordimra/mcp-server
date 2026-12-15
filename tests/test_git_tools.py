from __future__ import annotations

import asyncio
import gc
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import git_tools

# Keep only what the git binary needs when os.environ is cleared in tests.
PASSTHROUGH = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE") if k in os.environ}

GIT_ENV = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
}


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, **GIT_ENV}
    proc = subprocess.run(
        ["git", "-c", "init.defaultBranch=main", *args],
        cwd=cwd, capture_output=True, text=True, check=True, env=env,
    )
    return proc.stdout.strip()


def _commit(cwd: Path, name: str) -> None:
    (cwd / name).write_text(name, encoding="utf-8")
    _git(cwd, "add", name)
    _git(cwd, "commit", "-q", "-m", f"add {name}")


class GitConfigTests(unittest.TestCase):
    def test_missing_repo_path_is_config_error(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(git_tools.GitToolError, "MCP_GIT_REPO_PATH"):
                git_tools.load_config()

    def test_defaults_are_applied(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            env = {"MCP_GIT_REPO_PATH": tmp, "MCP_GIT_EXPECTED_REMOTE": "https://example.invalid/r.git"}
            with patch.dict(os.environ, env, clear=True):
                cfg = git_tools.load_config()
            self.assertEqual(cfg["remote"], "origin")
            self.assertEqual(cfg["timeout"], 15)
            self.assertEqual(cfg["max_output"], 65536)
            self.assertEqual(cfg["log_default"], 10)
            self.assertEqual(cfg["log_max"], 50)
            gc.collect()

    def test_invalid_numeric_config_rejected(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            env = {
                "MCP_GIT_REPO_PATH": tmp,
                "MCP_GIT_EXPECTED_REMOTE": "x",
                "MCP_GIT_TIMEOUT_SECONDS": "999",
            }
            with patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(git_tools.GitToolError, "MCP_GIT_TIMEOUT_SECONDS"):
                    git_tools.load_config()
            gc.collect()


class GitOperationValidationTests(unittest.TestCase):
    def test_rejects_operations_outside_closed_set(self) -> None:
        for op in ("commit", "push", "reset", "status --short", "", None, 1):
            with self.subTest(op=op):
                with self.assertRaises(git_tools.GitToolError):
                    git_tools.run_operation(op)

    def test_limit_rejected_for_non_log_operations(self) -> None:
        with self.assertRaisesRegex(git_tools.GitToolError, "solo se admite con la operación log"):
            git_tools.run_operation("status", 3)

    def test_log_limit_out_of_range_or_wrong_type(self) -> None:
        cfg = {"log_default": 10, "log_max": 50}
        for bad in (0, -1, 51, "5", 2.0, True):
            with self.subTest(limit=bad):
                with self.assertRaises(git_tools.GitToolError):
                    git_tools._validate_limit(bad, cfg)
        self.assertEqual(git_tools._validate_limit(None, cfg), 10)
        self.assertEqual(git_tools._validate_limit(50, cfg), 50)


class GitIntegrationTests(unittest.TestCase):
    """Uses a bare remote and local clones inside a temporary directory; never touches real repositories."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self.bare = root / "remote.git"
        self.seed = root / "seed"
        self.local = root / "local"
        self.author = root / "author"

        _git(root, "init", "-q", "--bare", str(self.bare))
        _git(root, "init", "-q", str(self.seed))
        for i in range(1, 6):
            _commit(self.seed, f"f{i}.txt")
        _git(self.seed, "remote", "add", "origin", self.bare.as_posix())
        _git(self.seed, "push", "-q", "origin", "HEAD")
        _git(root, "clone", "-q", self.bare.as_posix(), str(self.local))
        _git(root, "clone", "-q", self.bare.as_posix(), str(self.author))

        self.env = {
            **PASSTHROUGH,
            "MCP_GIT_REPO_PATH": str(self.local),
            "MCP_GIT_EXPECTED_REMOTE": self.bare.as_posix(),
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()
        gc.collect()

    def _run(self, op: str, limit: int | None = None) -> dict:
        with patch.dict(os.environ, self.env, clear=True):
            return git_tools.run_operation(op, limit)

    def test_status(self) -> None:
        result = self._run("status")
        self.assertEqual(result["operation"], "status")
        self.assertIn("## main", result["output"])
        self.assertFalse(result["truncated"])

    def test_log_respects_limit(self) -> None:
        result = self._run("log", 2)
        self.assertEqual(len(result["output"].strip().splitlines()), 2)

    def test_log_default_limit(self) -> None:
        result = self._run("log")
        self.assertEqual(len(result["output"].strip().splitlines()), 5)

    def test_pull_fast_forward_succeeds(self) -> None:
        _commit(self.author, "new.txt")
        _git(self.author, "push", "-q", "origin", "HEAD")
        self._run("pull")
        self.assertTrue((self.local / "new.txt").exists())

    def test_pull_rejected_on_divergence_without_modifying_repo(self) -> None:
        _commit(self.local, "local-only.txt")
        _commit(self.author, "remote-only.txt")
        _git(self.author, "push", "-q", "origin", "HEAD")
        head_before = _git(self.local, "rev-parse", "HEAD")

        with self.assertRaisesRegex(git_tools.GitToolError, "fast-forward|divergencia"):
            self._run("pull")

        self.assertEqual(_git(self.local, "rev-parse", "HEAD"), head_before)
        self.assertFalse((self.local / "remote-only.txt").exists())

    def test_unexpected_remote_is_rejected(self) -> None:
        env = {**self.env, "MCP_GIT_EXPECTED_REMOTE": "https://example.invalid/other.git"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(git_tools.GitToolError, "no coincide"):
                git_tools.run_operation("status")

    def test_non_repository_directory_is_rejected(self) -> None:
        plain = Path(self._tmp.name) / "plain"
        plain.mkdir()
        env = {**self.env, "MCP_GIT_REPO_PATH": str(plain)}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(git_tools.GitToolError, "no es un repositorio Git"):
                git_tools.run_operation("status")


class GitExecutionSafetyTests(unittest.TestCase):
    def test_timeout_is_reported_without_leaking_paths(self) -> None:
        cfg = {"timeout": 1, "repo": Path("."), "remote": "origin"}
        with patch.object(git_tools.subprocess, "run", side_effect=subprocess.TimeoutExpired(["git"], 1)):
            with self.assertRaisesRegex(git_tools.GitToolError, "Tiempo de espera"):
                git_tools._git(Path("."), ["status"], cfg)

    def test_output_is_truncated_and_flagged(self) -> None:
        big = b"x" * 5000
        fake = subprocess.CompletedProcess(args=["git"], returncode=0, stdout=big, stderr=b"")
        env = {"MCP_GIT_REPO_PATH": str(Path.cwd()), "MCP_GIT_EXPECTED_REMOTE": "r", "MCP_GIT_MAX_OUTPUT_BYTES": "1024"}
        with patch.dict(os.environ, env, clear=True), \
                patch.object(git_tools, "_precheck", return_value=None), \
                patch.object(git_tools.subprocess, "run", return_value=fake):
            result = git_tools.run_operation("status")
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["output"]), 1024)

    def test_error_detail_hides_repo_path_and_url_credentials(self) -> None:
        repo = Path.cwd()
        cfg = {"repo": repo}
        raw = f"fatal: cannot access https://user:s3cret@example.invalid/r.git in {repo.as_posix()}".encode()
        detail = git_tools._sanitize(raw, cfg)
        self.assertNotIn("s3cret", detail)
        self.assertNotIn(repo.as_posix(), detail)
        self.assertIn("https://***@example.invalid", detail)


if __name__ == "__main__":
    unittest.main()

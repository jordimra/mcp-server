from __future__ import annotations

import gc
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import BASE_DIR, filesystem, memory


class PortableMemoryPathTests(unittest.TestCase):
    def test_db_path_defaults_to_base_dir_without_opt(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            resolved = memory.db_path()
            self.assertEqual(resolved, BASE_DIR / "data" / "memory.db")
            self.assertNotIn("/opt", resolved.as_posix())

    def test_init_db_uses_custom_temp_path(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            custom_db = Path(tmp) / "nested" / "memory.db"
            with patch.dict(os.environ, {"MCP_DB_PATH": str(custom_db)}, clear=True):
                memory.init_db()
                self.assertTrue(custom_db.exists())
                created = memory.create_entity("test-entity", "concept", ["obs-1"])
                self.assertEqual(created["name"], "test-entity")
            gc.collect()


class PortableFilesystemRootTests(unittest.TestCase):
    def test_allowed_roots_defaults_to_base_dir(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            roots = filesystem.allowed_roots()
            self.assertEqual(roots, [BASE_DIR.resolve()])

    def test_allowed_roots_supports_multiple_os_pathsep_roots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            raw = f"{tmp1}{os.pathsep}{tmp2}"
            with patch.dict(os.environ, {"MCP_ALLOWED_ROOTS": raw}, clear=True):
                roots = filesystem.allowed_roots()
                self.assertEqual(roots, [Path(tmp1).resolve(), Path(tmp2).resolve()])

    def test_resolve_allowed_rejects_outside_and_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as allowed_dir, tempfile.TemporaryDirectory() as outside_dir:
            allowed_file = Path(allowed_dir) / "ok.txt"
            allowed_file.write_text("ok", encoding="utf-8")
            outside_file = Path(outside_dir) / "secret.txt"
            outside_file.write_text("no", encoding="utf-8")

            with patch.dict(os.environ, {"MCP_ALLOWED_ROOTS": allowed_dir}, clear=True):
                self.assertEqual(filesystem.resolve_allowed(str(allowed_file)), allowed_file.resolve())
                with self.assertRaises(ValueError):
                    filesystem.resolve_allowed("relative.txt")
                with self.assertRaises(PermissionError):
                    filesystem.resolve_allowed(str(outside_file))

                escape_link = Path(allowed_dir) / "escape.txt"
                try:
                    escape_link.symlink_to(outside_file)
                except OSError:
                    self.skipTest("Symlinks require elevated privileges on this Windows host")
                with self.assertRaises(PermissionError):
                    filesystem.resolve_allowed(str(escape_link))


if __name__ == "__main__":
    unittest.main()

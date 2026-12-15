from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import docker_tools
from app.docker_tools import DockerToolError

PATCH_RUN = "app.docker_tools.subprocess.run"


def _completed(rc: int = 0, out: bytes = b"", err: bytes = b"") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=out, stderr=err)


class DockerToolTestCase(unittest.TestCase):
    def _run_ok(self, out: bytes = b"", rc: int = 0, err: bytes = b""):
        patcher = patch(PATCH_RUN, return_value=_completed(rc, out, err))
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def _argv(self, mock) -> list[str]:
        return mock.call_args.args[0]


class ContainerOperationTests(DockerToolTestCase):
    def test_ps_builds_exact_arguments_without_shell(self) -> None:
        mock = self._run_ok(b"{}")
        docker_tools.container_operation("ps")
        self.assertEqual(self._argv(mock), ["docker", "ps", "--no-trunc", "--format", "{{json .}}"])
        self.assertIs(mock.call_args.kwargs["shell"], False)
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.FAST_TIMEOUT_SECONDS)

    def test_ps_all_adds_flag(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("ps", all=True)
        self.assertEqual(self._argv(mock)[:3], ["docker", "ps", "-a"])

    def test_inspect_start_stop_restart_use_target(self) -> None:
        for op in ("inspect", "start", "stop", "restart"):
            with self.subTest(op=op):
                mock = self._run_ok()
                docker_tools.container_operation(op, target="web")
                self.assertEqual(self._argv(mock), ["docker", op, "web"])

    def test_logs_uses_tail(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("logs", target="web", tail=25)
        self.assertEqual(self._argv(mock), ["docker", "logs", "--tail", "25", "web"])

    def test_rm_without_force_does_not_pass_f(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("rm", target="web")
        self.assertEqual(self._argv(mock), ["docker", "rm", "web"])

    def test_rm_with_force_passes_f(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("rm", target="web", force=True)
        self.assertEqual(self._argv(mock), ["docker", "rm", "-f", "web"])

    def test_rm_running_container_without_force_gives_hint(self) -> None:
        self._run_ok(rc=1, err=b"Error: cannot remove a running container")
        with self.assertRaisesRegex(DockerToolError, "force=True"):
            docker_tools.container_operation("rm", target="web")

    def test_logs_tail_out_of_range_is_rejected_before_running(self) -> None:
        mock = self._run_ok()
        for bad in (0, 1001, True, "10"):
            with self.subTest(tail=bad), self.assertRaises(DockerToolError):
                docker_tools.container_operation("logs", target="web", tail=bad)
        mock.assert_not_called()

    def test_force_is_rejected_for_non_rm_operations(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("stop", target="web", force=True)
        mock.assert_not_called()

    def test_unknown_operation_is_rejected(self) -> None:
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("exec", target="web")

    def test_target_required_and_forbidden_for_ps(self) -> None:
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("inspect")
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("ps", target="web")

    def test_invalid_identifiers_are_rejected(self) -> None:
        mock = self._run_ok()
        for bad in ("", "-f", "web app", "web;rm", " web", None):
            with self.subTest(target=bad), self.assertRaises(DockerToolError):
                docker_tools.container_operation("inspect", target=bad)
        mock.assert_not_called()

    def test_timeout_is_reported_as_tool_error(self) -> None:
        with patch(PATCH_RUN, side_effect=subprocess.TimeoutExpired(cmd="docker", timeout=30)):
            with self.assertRaisesRegex(DockerToolError, "Tiempo de espera"):
                docker_tools.container_operation("ps")

    def test_timeout_override_is_bounded(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("ps", timeout=5)
        self.assertEqual(mock.call_args.kwargs["timeout"], 5)
        docker_tools.container_operation("ps", timeout=600)
        self.assertEqual(mock.call_args.kwargs["timeout"], 600)
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("ps", timeout=601)

    def test_output_is_truncated_at_64_kib(self) -> None:
        self._run_ok(out=b"x" * (docker_tools.MAX_OUTPUT_BYTES + 10))
        result = docker_tools.container_operation("ps")
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["output"]), docker_tools.MAX_OUTPUT_BYTES)

    def test_small_output_is_not_truncated(self) -> None:
        self._run_ok(out=b"hola")
        result = docker_tools.container_operation("ps")
        self.assertFalse(result["truncated"])
        self.assertEqual(result["output"], "hola")

    def test_nonzero_exit_is_sanitized_error(self) -> None:
        self._run_ok(rc=1, err=b"Error response from daemon:\n  No such container: web")
        with self.assertRaisesRegex(DockerToolError, "No such container: web"):
            docker_tools.container_operation("inspect", target="web")

    def test_missing_binary_is_reported(self) -> None:
        with patch(PATCH_RUN, side_effect=FileNotFoundError()):
            with self.assertRaisesRegex(DockerToolError, "No se pudo ejecutar"):
                docker_tools.container_operation("ps")


class RunContainerTests(DockerToolTestCase):
    def test_builds_structured_flags_in_order(self) -> None:
        mock = self._run_ok(b"abc123")
        docker_tools.run_container(
            "nginx:1.27",
            name="web",
            command=["nginx", "-g", "daemon off;"],
            ports=["8080:80", "127.0.0.1:9090:90/tcp"],
            env={"APP_MODE": "prod"},
            volumes=["/srv/data:/data:ro", "cache:/cache"],
            detach=True,
            remove=True,
            network="backend",
            workdir="/app",
        )
        self.assertEqual(
            self._argv(mock),
            [
                "docker", "run", "-d", "--rm", "--name", "web",
                "-p", "8080:80", "-p", "127.0.0.1:9090:90/tcp",
                "-e", "APP_MODE=prod",
                "-v", "/srv/data:/data:ro", "-v", "cache:/cache",
                "--network", "backend", "-w", "/app",
                "nginx:1.27", "nginx", "-g", "daemon off;",
            ],
        )
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.SLOW_TIMEOUT_SECONDS)

    def test_defaults_are_detached_without_rm(self) -> None:
        mock = self._run_ok()
        docker_tools.run_container("alpine")
        self.assertEqual(self._argv(mock), ["docker", "run", "-d", "alpine"])

    def test_rejects_flag_like_image_and_bad_types(self) -> None:
        mock = self._run_ok()
        bad_calls = [
            dict(image=""),
            dict(image="-privileged"),
            dict(image="alpine", ports=["abc"]),
            dict(image="alpine", volumes=["no-colon"]),
            dict(image="alpine", env={"1BAD": "x"}),
            dict(image="alpine", env={"OK": "line\nbreak"}),
            dict(image="alpine", workdir="relative"),
            dict(image="alpine", detach="yes"),
        ]
        for kwargs in bad_calls:
            with self.subTest(kwargs=kwargs), self.assertRaises(DockerToolError):
                docker_tools.run_container(**kwargs)
        mock.assert_not_called()

    def test_command_must_be_non_empty_list(self) -> None:
        mock = self._run_ok()
        for bad in ("ls -la", [], [1]):
            with self.subTest(command=bad), self.assertRaises(DockerToolError):
                docker_tools.run_container("alpine", command=bad)
        mock.assert_not_called()


class ExecContainerTests(DockerToolTestCase):
    def test_builds_exec_arguments_without_tty(self) -> None:
        mock = self._run_ok(b"total 0")
        result = docker_tools.exec_container(
            "web", ["ls", "-la"], workdir="/app", user="root", env={"A": "1"}
        )
        self.assertEqual(
            self._argv(mock),
            ["docker", "exec", "-w", "/app", "-u", "root", "-e", "A=1", "web", "ls", "-la"],
        )
        self.assertNotIn("-it", self._argv(mock))
        self.assertNotIn("-i", self._argv(mock))
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"], "total 0")

    def test_command_exit_code_is_returned_not_raised(self) -> None:
        self._run_ok(out=b"", rc=3, err=b"boom")
        result = docker_tools.exec_container("web", ["false"])
        self.assertEqual(result["exit_code"], 3)
        self.assertEqual(result["stderr"], "boom")

    def test_plain_string_and_empty_list_are_rejected(self) -> None:
        mock = self._run_ok()
        for bad in ("ls -la", [], None):
            with self.subTest(command=bad), self.assertRaises(DockerToolError):
                docker_tools.exec_container("web", bad)
        mock.assert_not_called()

    def test_output_truncation_applies_to_each_stream(self) -> None:
        self._run_ok(out=b"y" * (docker_tools.MAX_OUTPUT_BYTES + 1))
        result = docker_tools.exec_container("web", ["cat", "big"])
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["stdout"]), docker_tools.MAX_OUTPUT_BYTES)


class ImageOperationTests(DockerToolTestCase):
    def test_images_lists_locally(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation("images")
        self.assertEqual(self._argv(mock), ["docker", "images", "--no-trunc", "--format", "{{json .}}"])

    def test_pull_uses_extended_timeout(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation("pull", target="nginx:1.27")
        self.assertEqual(self._argv(mock), ["docker", "pull", "nginx:1.27"])
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.SLOW_TIMEOUT_SECONDS)

    def test_rmi_force_flag_is_explicit(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation("rmi", target="nginx:1.27")
        self.assertEqual(self._argv(mock), ["docker", "rmi", "nginx:1.27"])
        docker_tools.image_operation("rmi", target="nginx:1.27", force=True)
        self.assertEqual(self._argv(mock), ["docker", "rmi", "-f", "nginx:1.27"])

    def test_force_rejected_for_pull(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.image_operation("pull", target="nginx", force=True)
        mock.assert_not_called()


class ComposeOperationTests(DockerToolTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)
        (self.project / "compose.yaml").write_text("services: {}\n", encoding="utf-8")

    def test_down_without_volumes_does_not_pass_v(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("down", str(self.project))
        self.assertEqual(self._argv(mock), ["docker", "compose", "down"])
        self.assertEqual(mock.call_args.kwargs["cwd"], str(self.project))

    def test_down_with_volumes_passes_v(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("down", str(self.project), volumes=True)
        self.assertEqual(self._argv(mock), ["docker", "compose", "down", "-v"])

    def test_up_and_ps_and_logs_arguments(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("up", str(self.project), services=["web"])
        self.assertEqual(self._argv(mock), ["docker", "compose", "up", "-d", "web"])
        docker_tools.compose_operation("ps", str(self.project))
        self.assertEqual(self._argv(mock), ["docker", "compose", "ps"])
        docker_tools.compose_operation("logs", str(self.project), tail=50)
        self.assertEqual(self._argv(mock), ["docker", "compose", "logs", "--no-color", "--tail", "50"])

    def test_volumes_rejected_outside_down(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.compose_operation("up", str(self.project), volumes=True)
        mock.assert_not_called()

    def test_services_rejected_for_down(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.compose_operation("down", str(self.project), services=["web"])
        mock.assert_not_called()

    def test_relative_missing_or_fileless_directories_are_rejected(self) -> None:
        mock = self._run_ok()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:
            cases = [
                "relative/dir",
                str(self.project / "does-not-exist"),
                empty,
                "",
            ]
            for bad in cases:
                with self.subTest(project_dir=bad), self.assertRaises(DockerToolError):
                    docker_tools.compose_operation("ps", bad)
        mock.assert_not_called()

    def test_invalid_service_name_is_rejected(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.compose_operation("up", str(self.project), services=["-x"])
        mock.assert_not_called()


class ValidatorTests(unittest.TestCase):
    def test_timeout_range_and_default(self) -> None:
        self.assertEqual(docker_tools._validate_timeout(None, 120), 120)
        self.assertEqual(docker_tools._validate_timeout(1), 1)
        self.assertEqual(docker_tools._validate_timeout(600), 600)
        for bad in (0, 601, -5, True, "30"):
            with self.subTest(timeout=bad), self.assertRaises(DockerToolError):
                docker_tools._validate_timeout(bad)

    def test_since_rejects_flags_spaces_and_control_chars(self) -> None:
        self.assertEqual(docker_tools._validate_since("10m"), "10m")
        self.assertEqual(docker_tools._validate_since("2026-01-01T10:00:00Z"), "2026-01-01T10:00:00Z")
        for bad in ("-5m", "10 m", "1h\n", "", None):
            with self.subTest(since=bad), self.assertRaises(DockerToolError):
                docker_tools._validate_since(bad)

    def test_restart_policy_is_closed_list(self) -> None:
        for ok in docker_tools.RESTART_POLICIES:
            self.assertEqual(docker_tools._validate_restart_policy(ok), ok)
        for bad in ("always-x", "on-failure:3", "", None):
            with self.subTest(restart=bad), self.assertRaises(DockerToolError):
                docker_tools._validate_restart_policy(bad)

    def test_kv_dict_rejects_equals_spaces_flags_and_control_chars(self) -> None:
        self.assertEqual(docker_tools._validate_kv_dict({"env": "prod=1"}, "labels"), {"env": "prod=1"})
        self.assertEqual(docker_tools._validate_kv_dict(None, "labels"), {})
        for bad in ({"a=b": "x"}, {"a b": "x"}, {"-x": "y"}, {"ok": "line\nbreak"}, {"": "x"}, ["k"]):
            with self.subTest(pairs=bad), self.assertRaises(DockerToolError):
                docker_tools._validate_kv_dict(bad, "labels")

    def test_subnet_must_be_valid_cidr(self) -> None:
        self.assertEqual(docker_tools._validate_subnet("172.28.0.0/16"), "172.28.0.0/16")
        for bad in ("172.28.0.0", "300.1.1.1/8", "10.0.0.0/33", "10.0.0.0/8 --x", 16):
            with self.subTest(subnet=bad), self.assertRaises(DockerToolError):
                docker_tools._validate_subnet(bad)

    def test_build_context_confines_dockerfile(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            ctx = Path(root, "ctx")
            ctx.mkdir()
            Path(ctx, "Dockerfile").write_text("FROM alpine\n", encoding="utf-8")
            Path(root, "outside").write_text("FROM alpine\n", encoding="utf-8")
            resolved_ctx, dockerfile = docker_tools._resolve_build_context(str(ctx), None)
            self.assertEqual(resolved_ctx, str(ctx.resolve()))
            self.assertIsNone(dockerfile)
            _, dockerfile = docker_tools._resolve_build_context(str(ctx), "Dockerfile")
            self.assertEqual(dockerfile, str((ctx / "Dockerfile").resolve()))
            for bad in ("../outside", str(Path(root, "outside")), "missing", "sub/../../outside"):
                with self.subTest(dockerfile=bad), self.assertRaises(DockerToolError):
                    docker_tools._resolve_build_context(str(ctx), bad)
            with self.assertRaises(DockerToolError):
                docker_tools._resolve_build_context("relative/ctx", None)
            with self.assertRaises(DockerToolError):
                docker_tools._resolve_build_context(str(Path(root, "nope")), None)

    def test_build_context_rejects_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            ctx = Path(root, "ctx")
            ctx.mkdir()
            Path(root, "outside").write_text("FROM alpine\n", encoding="utf-8")
            try:
                Path(ctx, "Dockerfile").symlink_to(Path(root, "outside"))
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not permitted on this platform")
            with self.assertRaises(DockerToolError):
                docker_tools._resolve_build_context(str(ctx), "Dockerfile")


class ExtendedContainerTests(DockerToolTestCase):
    def test_stats_top_diff_use_closed_arguments(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("stats", target="web")
        self.assertEqual(self._argv(mock), ["docker", "stats", "--no-stream", "--format", "{{json .}}", "web"])
        docker_tools.container_operation("top", target="web")
        self.assertEqual(self._argv(mock), ["docker", "top", "web"])
        docker_tools.container_operation("diff", target="web")
        self.assertEqual(self._argv(mock), ["docker", "diff", "web"])

    def test_logs_since_and_timestamps(self) -> None:
        mock = self._run_ok()
        docker_tools.container_operation("logs", target="web", tail=5, since="10m", timestamps=True)
        self.assertEqual(self._argv(mock), ["docker", "logs", "--tail", "5", "--since", "10m", "-t", "web"])

    def test_since_and_timestamps_rejected_outside_logs(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("inspect", target="web", since="1h")
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("stats", target="web", timestamps=True)
        mock.assert_not_called()

    def test_run_restart_labels_hostname_user_timeout(self) -> None:
        mock = self._run_ok(b"id")
        docker_tools.run_container(
            "alpine", restart="unless-stopped", labels={"env": "prod"},
            hostname="web-1", user="1000:1000", timeout=300,
        )
        self.assertEqual(
            self._argv(mock),
            ["docker", "run", "-d", "--restart", "unless-stopped", "--label", "env=prod",
             "--hostname", "web-1", "--user", "1000:1000", "alpine"],
        )
        self.assertEqual(mock.call_args.kwargs["timeout"], 300)

    def test_run_rejects_invalid_restart_labels_and_timeout(self) -> None:
        mock = self._run_ok()
        for kwargs in (dict(restart="sometimes"), dict(labels={"a=b": "x"}), dict(timeout=900)):
            with self.subTest(kwargs=kwargs), self.assertRaises(DockerToolError):
                docker_tools.run_container("alpine", **kwargs)
        mock.assert_not_called()

    def test_exec_timeout_is_applied(self) -> None:
        mock = self._run_ok()
        docker_tools.exec_container("web", ["sleep", "1"], timeout=300)
        self.assertEqual(mock.call_args.kwargs["timeout"], 300)


class ImageExtendedTests(DockerToolTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.ctx = Path(self._tmp.name, "app")
        self.ctx.mkdir()
        Path(self.ctx, "Dockerfile").write_text("FROM alpine\n", encoding="utf-8")

    def test_build_arguments_and_default_timeout(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation(
            "build", context_dir=str(self.ctx), tag="miapp:1.0", build_args={"V": "2"},
            no_cache=True, pull=True, stage="runtime",
        )
        ctx = str(self.ctx.resolve())
        self.assertEqual(
            self._argv(mock),
            ["docker", "build", "-t", "miapp:1.0", "--build-arg", "V=2", "--no-cache", "--pull",
             "--target", "runtime", ctx],
        )
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.BUILD_TIMEOUT_SECONDS)
        self.assertIs(mock.call_args.kwargs["shell"], False)

    def test_build_with_dockerfile_passes_resolved_path(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation("build", context_dir=str(self.ctx), tag="miapp", dockerfile="Dockerfile")
        self.assertIn("-f", self._argv(mock))

    def test_build_rejects_escaping_dockerfile_and_missing_tag(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.image_operation("build", context_dir=str(self.ctx), tag="miapp", dockerfile="../x")
        with self.assertRaises(DockerToolError):
            docker_tools.image_operation("build", context_dir=str(self.ctx))
        mock.assert_not_called()

    def test_build_timeout_is_bounded(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.image_operation("build", context_dir=str(self.ctx), tag="miapp", timeout=601)
        mock.assert_not_called()

    def test_inspect_and_tag(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation("inspect", target="nginx")
        self.assertEqual(self._argv(mock), ["docker", "image", "inspect", "nginx"])
        docker_tools.image_operation("tag", source="nginx", target="miapp:latest")
        self.assertEqual(self._argv(mock), ["docker", "tag", "nginx", "miapp:latest"])

    def test_prune_requires_force(self) -> None:
        mock = self._run_ok()
        with self.assertRaisesRegex(DockerToolError, "force=True"):
            docker_tools.image_operation("prune")
        docker_tools.image_operation("prune", force=True)
        self.assertEqual(self._argv(mock), ["docker", "image", "prune", "-f"])

    def test_build_only_params_rejected_for_other_ops(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.image_operation("pull", target="nginx", build_args={"A": "1"})
        mock.assert_not_called()

    def test_pull_timeout_override(self) -> None:
        mock = self._run_ok()
        docker_tools.image_operation("pull", target="nginx", timeout=600)
        self.assertEqual(mock.call_args.kwargs["timeout"], 600)


class ComposeExtendedTests(DockerToolTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)
        (self.project / "compose.yaml").write_text("services: {}\n", encoding="utf-8")

    def test_up_with_build_flags(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation(
            "up", str(self.project), services=["api"], build=True, force_recreate=True, remove_orphans=True,
        )
        self.assertEqual(
            self._argv(mock),
            ["docker", "compose", "up", "-d", "--build", "--force-recreate", "--remove-orphans", "api"],
        )
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.BUILD_TIMEOUT_SECONDS)

    def test_build_service_no_cache_and_timeout(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("build", str(self.project), services=["api"], no_cache=True, timeout=500)
        self.assertEqual(self._argv(mock), ["docker", "compose", "build", "--no-cache", "api"])
        self.assertEqual(mock.call_args.kwargs["timeout"], 500)

    def test_lifecycle_operations_argument_lists(self) -> None:
        mock = self._run_ok()
        for op in ("pull", "restart", "stop", "start"):
            with self.subTest(op=op):
                docker_tools.compose_operation(op, str(self.project), services=["api"])
                self.assertEqual(self._argv(mock), ["docker", "compose", op, "api"])

    def test_rm_requires_force(self) -> None:
        mock = self._run_ok()
        with self.assertRaisesRegex(DockerToolError, "force=True"):
            docker_tools.compose_operation("rm", str(self.project), services=["api"])
        docker_tools.compose_operation("rm", str(self.project), services=["api"], force=True)
        self.assertEqual(self._argv(mock)[:4], ["docker", "compose", "rm", "-f"])

    def test_exec_uses_no_tty_and_argv_list(self) -> None:
        mock = self._run_ok(b"ok")
        result = docker_tools.compose_operation(
            "exec", str(self.project), service="api", command=["pytest", "-q"],
        )
        self.assertEqual(self._argv(mock), ["docker", "compose", "exec", "-T", "api", "pytest", "-q"])
        self.assertEqual(result["exit_code"], 0)

    def test_exec_rejects_flat_string_and_bad_service(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.compose_operation("exec", str(self.project), service="api", command="pytest -q")
        with self.assertRaises(DockerToolError):
            docker_tools.compose_operation("exec", str(self.project), service="-x", command=["ls"])
        mock.assert_not_called()


class NetworkVolumeTests(DockerToolTestCase):
    def test_network_create_with_driver_subnet_internal(self) -> None:
        mock = self._run_ok()
        docker_tools.network_operation(
            "create", target="app-net", driver="bridge", subnet="172.28.0.0/16", internal=True,
        )
        self.assertEqual(
            self._argv(mock),
            ["docker", "network", "create", "--driver", "bridge", "--subnet", "172.28.0.0/16", "--internal", "app-net"],
        )

    def test_network_rejects_invalid_subnet_and_force_outside_prune(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.network_operation("create", target="n", subnet="not-a-cidr")
        with self.assertRaises(DockerToolError):
            docker_tools.network_operation("rm", target="n", force=True)
        mock.assert_not_called()

    def test_network_prune_requires_force(self) -> None:
        mock = self._run_ok()
        with self.assertRaisesRegex(DockerToolError, "force=True"):
            docker_tools.network_operation("prune")
        docker_tools.network_operation("prune", force=True)
        self.assertEqual(self._argv(mock), ["docker", "network", "prune", "-f"])

    def test_network_ls_inspect_rm(self) -> None:
        mock = self._run_ok()
        docker_tools.network_operation("ls")
        self.assertEqual(self._argv(mock), ["docker", "network", "ls", "--no-trunc", "--format", "{{json .}}"])
        docker_tools.network_operation("inspect", target="app-net")
        self.assertEqual(self._argv(mock), ["docker", "network", "inspect", "app-net"])
        docker_tools.network_operation("rm", target="app-net")
        self.assertEqual(self._argv(mock), ["docker", "network", "rm", "app-net"])

    def test_volume_create_with_driver_and_labels(self) -> None:
        mock = self._run_ok()
        docker_tools.volume_operation("create", target="pg-data", labels={"app": "db"})
        self.assertEqual(self._argv(mock), ["docker", "volume", "create", "--label", "app=db", "pg-data"])

    def test_volume_rm_force_optional_and_prune_requires_force(self) -> None:
        mock = self._run_ok()
        docker_tools.volume_operation("rm", target="pg-data", force=True)
        self.assertEqual(self._argv(mock), ["docker", "volume", "rm", "-f", "pg-data"])
        with self.assertRaisesRegex(DockerToolError, "force=True"):
            docker_tools.volume_operation("prune")
        docker_tools.volume_operation("prune", force=True)
        self.assertEqual(self._argv(mock), ["docker", "volume", "prune", "-f"])

    def test_volume_rejects_bad_labels_and_unknown_op(self) -> None:
        mock = self._run_ok()
        with self.assertRaises(DockerToolError):
            docker_tools.volume_operation("create", target="v", labels={"bad key": "x"})
        with self.assertRaises(DockerToolError):
            docker_tools.volume_operation("mount", target="v")
        mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()

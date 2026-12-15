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
        with self.assertRaises(DockerToolError):
            docker_tools.container_operation("ps", timeout=121)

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

    def test_build_arguments_and_extended_timeout(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("build", str(self.project), services=["web"])
        self.assertEqual(self._argv(mock), ["docker", "compose", "build", "web"])
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.BUILD_TIMEOUT_SECONDS)

    def test_up_with_build_and_force_recreate(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("up", str(self.project), build=True, force_recreate=True)
        self.assertEqual(
            self._argv(mock),
            ["docker", "compose", "up", "-d", "--build", "--force-recreate"],
        )
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.BUILD_TIMEOUT_SECONDS)

    def test_up_without_build_keeps_slow_timeout(self) -> None:
        mock = self._run_ok()
        docker_tools.compose_operation("up", str(self.project), force_recreate=True)
        self.assertEqual(self._argv(mock), ["docker", "compose", "up", "-d", "--force-recreate"])
        self.assertEqual(mock.call_args.kwargs["timeout"], docker_tools.SLOW_TIMEOUT_SECONDS)

    def test_build_and_force_recreate_rejected_outside_up(self) -> None:
        mock = self._run_ok()
        for op in ("ps", "build", "down", "logs"):
            for flag in ("build", "force_recreate"):
                with self.subTest(operation=op, flag=flag), self.assertRaises(DockerToolError):
                    docker_tools.compose_operation(op, str(self.project), **{flag: True})
        mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()

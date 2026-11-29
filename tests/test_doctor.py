# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/doctor.py preflight checks."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest  # noqa: F401

# Import the module under test
sys.path.insert(0, "scripts")
from doctor import (  # type: ignore[import-not-found]
    CheckResult,
    check_docker,
    check_make,
    check_port,
    check_uv,
    check_wsl,
    main,
    run_cmd,
)


class TestRunCmd:
    """Tests for run_cmd helper."""

    @patch("doctor.subprocess.run")
    def test_success(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=0, stdout="hello", stderr="")
        code, stdout, stderr = run_cmd(["echo", "hello"])
        assert code == 0
        assert stdout == "hello"
        assert stderr == ""

    @patch("doctor.subprocess.run")
    def test_failure(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="error")
        code, stdout, stderr = run_cmd(["false"])
        assert code == 1
        assert stdout == ""
        assert stderr == "error"

    @patch("doctor.subprocess.run")
    def test_timeout(self, mock_run: MagicMock) -> None:
        import subprocess as sp

        mock_run.side_effect = sp.TimeoutExpired(cmd=["sleep", "10"], timeout=10)
        code, _stdout, stderr = run_cmd(["sleep", "10"])
        assert code == -1
        assert "timed out" in stderr

    @patch("doctor.subprocess.run")
    def test_file_not_found(self, mock_run: MagicMock) -> None:
        mock_run.side_effect = FileNotFoundError("not found")
        code, _stdout, stderr = run_cmd(["nonexistent"])
        assert code == -1
        assert "not found" in stderr


class TestCheckDocker:
    """Tests for check_docker."""

    @patch("doctor.run_cmd")
    def test_docker_ok_with_compose_v2(self, mock_run: MagicMock) -> None:
        mock_run.side_effect = [
            (0, "27.3.1", ""),  # docker version --format
            (0, "Docker Compose version v2.29.7", ""),
            # docker compose version
        ]
        result = check_docker()
        assert result.ok is True
        assert "Docker 27.3.1" in result.message
        assert "Compose v2.29.7" in result.message

    @patch("doctor.run_cmd")
    def test_docker_not_installed(self, mock_run: MagicMock) -> None:
        mock_run.return_value = (-1, "", "not found")
        result = check_docker()
        assert result.ok is False
        assert "Docker not installed" in result.message
        assert result.fix is not None
        assert "Install Docker" in result.fix

    @patch("doctor.run_cmd")
    def test_docker_daemon_not_answering(self, mock_run: MagicMock) -> None:
        mock_run.return_value = (1, "", "Cannot connect to the Docker daemon")
        result = check_docker()
        assert result.ok is False
        assert "daemon not answering" in result.message

    @patch("doctor.run_cmd")
    def test_compose_v2_not_available(self, mock_run: MagicMock) -> None:
        mock_run.side_effect = [
            (0, "27.3.1", ""),  # docker version works
            (1, "", "compose not found"),  # docker compose fails
        ]
        result = check_docker()
        assert result.ok is False
        assert "Compose v2 not available" in result.message
        assert result.fix is not None
        assert "Compose v2" in result.fix


class TestCheckUv:
    """Tests for check_uv."""

    @patch("doctor.run_cmd")
    def test_uv_ok(self, mock_run: MagicMock) -> None:
        mock_run.return_value = (0, "uv 0.5.14", "")
        result = check_uv()
        assert result.ok is True
        assert "uv 0.5.14" in result.message

    @patch("doctor.run_cmd")
    def test_uv_not_installed(self, mock_run: MagicMock) -> None:
        mock_run.return_value = (-1, "", "not found")
        result = check_uv()
        assert result.ok is False
        assert "uv not installed" in result.message
        assert result.fix is not None
        assert "Install uv" in result.fix


class TestCheckMake:
    """Tests for check_make."""

    @patch("doctor.run_cmd")
    def test_make_ok(self, mock_run: MagicMock) -> None:
        mock_run.return_value = (0, "GNU Make 4.3\nBuilt for x86_64-pc-linux-gnu", "")
        result = check_make()
        assert result.ok is True
        assert "make 4.3" in result.message

    @patch("doctor.run_cmd")
    def test_make_not_installed(self, mock_run: MagicMock) -> None:
        mock_run.return_value = (-1, "", "not found")
        result = check_make()
        assert result.ok is False
        assert "make not installed" in result.message
        assert result.fix is not None
        assert "Install make" in result.fix


class TestCheckWsl:
    """Tests for check_wsl."""

    @patch("doctor.platform.system")
    def test_not_on_windows(self, mock_system: MagicMock) -> None:
        mock_system.return_value = "Linux"
        result = check_wsl()
        assert result.ok is True
        assert "WSL check skipped" in result.message

    @patch("doctor.platform.system")
    @patch("doctor.run_cmd")
    @patch("builtins.open", new_callable=MagicMock)
    def test_wsl2_ok(
        self, mock_open: MagicMock, mock_run: MagicMock, mock_system: MagicMock
    ) -> None:
        mock_system.return_value = "Windows"
        mock_open.return_value.__enter__.return_value.read.return_value = "Linux microsoft wsl2"
        mock_run.return_value = (0, "NAME STATE VERSION\n* Ubuntu Running 2\n", "")
        result = check_wsl()
        assert result.ok is True
        assert "WSL 2" in result.message

    @patch("doctor.platform.system")
    @patch("doctor.run_cmd")
    @patch("builtins.open", new_callable=MagicMock)
    def test_wsl1_needs_upgrade(
        self, mock_open: MagicMock, mock_run: MagicMock, mock_system: MagicMock
    ) -> None:
        mock_system.return_value = "Windows"
        mock_open.return_value.__enter__.return_value.read.return_value = "Linux microsoft wsl1"
        mock_run.return_value = (0, "NAME STATE VERSION\n* Ubuntu Running 1\n", "")
        result = check_wsl()
        assert result.ok is False
        assert "WSL 1" in result.message
        assert result.fix is not None
        assert "wsl --set-version" in result.fix

    @patch("doctor.platform.system")
    @patch("doctor.run_cmd")
    @patch("builtins.open", new_callable=MagicMock)
    def test_not_in_wsl(
        self, mock_open: MagicMock, mock_run: MagicMock, mock_system: MagicMock
    ) -> None:
        mock_system.return_value = "Windows"
        mock_open.return_value.__enter__.return_value.read.return_value = "Linux standard"
        mock_run.return_value = (0, "NAME STATE VERSION\n* Ubuntu Running 2\n", "")
        result = check_wsl()
        assert result.ok is False
        assert "Not running in WSL" in result.message


class TestCheckPort:
    """Tests for check_port."""

    @patch("doctor.socket.socket")
    def test_port_free(self, mock_socket: MagicMock) -> None:
        mock_sock = MagicMock()
        mock_sock.connect_ex.return_value = 1
        # Non-zero = not connected = free
        mock_socket.return_value.__enter__.return_value = mock_sock

        result = check_port(8000, "OTHOR_APP_PORT", 8000)
        assert result.ok is True
        assert "Port 8000 free" in result.message

    @patch("doctor.socket.socket")
    def test_port_taken(self, mock_socket: MagicMock) -> None:
        mock_sock = MagicMock()
        mock_sock.connect_ex.return_value = 0  # Zero = connected = taken
        mock_socket.return_value.__enter__.return_value = mock_sock

        result = check_port(8000, "OTHOR_APP_PORT", 8000)
        assert result.ok is False
        assert "Port 8000 is taken" in result.message
        assert result.fix is not None
        assert "OTHOR_APP_PORT=8001 make demo" in result.fix

    @patch("doctor.socket.socket")
    def test_port_override(self, mock_socket: MagicMock) -> None:
        mock_sock = MagicMock()
        mock_sock.connect_ex.return_value = 1
        mock_socket.return_value.__enter__.return_value = mock_sock

        with patch.dict("os.environ", {"OTHOR_APP_PORT": "8080"}):
            result = check_port(8000, "OTHOR_APP_PORT", 8000)
            assert result.ok is True
            assert "Port 8080 free" in result.message
            assert "(via OTHOR_APP_PORT=8080)" in result.message

    @patch("doctor.socket.socket")
    def test_port_override_taken(self, mock_socket: MagicMock) -> None:
        mock_sock = MagicMock()
        mock_sock.connect_ex.return_value = 0
        mock_socket.return_value.__enter__.return_value = mock_sock

        with patch.dict("os.environ", {"OTHOR_APP_PORT": "8080"}):
            result = check_port(8000, "OTHOR_APP_PORT", 8000)
            assert result.ok is False
            assert "Port 8080 is taken" in result.message
            assert "(via OTHOR_APP_PORT=8080)" in result.message
            assert "OTHOR_APP_PORT=8081 make demo" in result.fix

    @patch("doctor.socket.socket")
    def test_socket_error(self, mock_socket: MagicMock) -> None:
        mock_socket.side_effect = OSError("permission denied")
        result = check_port(8000, "OTHOR_APP_PORT", 8000)
        assert result.ok is False
        assert "Cannot check port" in result.message


class TestMain:
    """Integration tests for main() - run all checks."""

    @patch("doctor.check_docker")
    @patch("doctor.check_uv")
    @patch("doctor.check_make")
    @patch("doctor.check_wsl")
    @patch("doctor.check_port")
    def test_all_pass(
        self,
        mock_port: MagicMock,
        mock_wsl: MagicMock,
        mock_make: MagicMock,
        mock_uv: MagicMock,
        mock_docker: MagicMock,
    ) -> None:
        mock_docker.return_value = CheckResult(True, "Docker 27.3 · Compose v2")
        mock_uv.return_value = CheckResult(True, "uv 0.5")
        mock_make.return_value = CheckResult(True, "make 4.3")
        mock_wsl.return_value = CheckResult(True, "Not on Windows; WSL check skipped")
        mock_port.return_value = CheckResult(True, "Port 8000 free")

        # Need 6 port checks
        mock_port.side_effect = [
            CheckResult(True, "Port 8000 free"),
            CheckResult(True, "Port 8026 free"),
            CheckResult(True, "Port 1026 free"),
            CheckResult(True, "Port 5442 free"),
            CheckResult(True, "Port 5443 free"),
            CheckResult(True, "Port 3307 free"),
        ]

        with patch("builtins.print") as mock_print:
            exit_code = main()
            assert exit_code == 0
            # Check that all checks printed with ✓
            calls = [str(c) for c in mock_print.call_args_list]
            assert any("✓" in c for c in calls)

    @patch("doctor.check_docker")
    @patch("doctor.check_uv")
    @patch("doctor.check_make")
    @patch("doctor.check_wsl")
    @patch("doctor.check_port")
    def test_some_fail(
        self,
        mock_port: MagicMock,
        mock_wsl: MagicMock,
        mock_make: MagicMock,
        mock_uv: MagicMock,
        mock_docker: MagicMock,
    ) -> None:
        mock_docker.return_value = CheckResult(True, "Docker 27.3 · Compose v2")
        mock_uv.return_value = CheckResult(False, "uv not installed", "Install uv...")
        mock_make.return_value = CheckResult(True, "make 4.3")
        mock_wsl.return_value = CheckResult(True, "Not on Windows; WSL check skipped")
        mock_port.side_effect = [
            CheckResult(True, "Port 8000 free"),
            CheckResult(True, "Port 8026 free"),
            CheckResult(True, "Port 1026 free"),
            CheckResult(True, "Port 5442 free"),
            CheckResult(True, "Port 5443 free"),
            CheckResult(True, "Port 3307 free"),
        ]

        with patch("builtins.print") as mock_print:
            exit_code = main()
            assert exit_code == 1
            calls = [str(c) for c in mock_print.call_args_list]
            assert any("✗" in c for c in calls)
            assert any("1 problem found" in c for c in calls)

    @patch("doctor.check_docker")
    @patch("doctor.check_uv")
    @patch("doctor.check_make")
    @patch("doctor.check_wsl")
    @patch("doctor.check_port")
    def test_multiple_fail(
        self,
        mock_port: MagicMock,
        mock_wsl: MagicMock,
        mock_make: MagicMock,
        mock_uv: MagicMock,
        mock_docker: MagicMock,
    ) -> None:
        mock_docker.return_value = CheckResult(False, "Docker not installed", "Install Docker...")
        mock_uv.return_value = CheckResult(False, "uv not installed", "Install uv...")
        mock_make.return_value = CheckResult(True, "make 4.3")
        mock_wsl.return_value = CheckResult(True, "Not on Windows; WSL check skipped")
        mock_port.side_effect = [
            CheckResult(True, "Port 8000 free"),
            CheckResult(True, "Port 8026 free"),
            CheckResult(True, "Port 1026 free"),
            CheckResult(True, "Port 5443 free"),
            CheckResult(True, "Port 5443 free"),
            CheckResult(True, "Port 3307 free"),
        ]

        with patch("builtins.print") as mock_print:
            exit_code = main()
            assert exit_code == 1
            calls = [str(c) for c in mock_print.call_args_list]
            assert any("2 problems found" in c for c in calls)

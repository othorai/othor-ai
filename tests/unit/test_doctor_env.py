# SPDX-License-Identifier: Apache-2.0
"""Tests for doctor .env port overrides."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import doctor


class TestDoctorEnv(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / ".env"

    def test_missing_env_file(self) -> None:
        self.assertEqual(doctor.read_env_ports(self.path), {})

    def test_all_port_overrides(self) -> None:
        expected = {var: str(default + 1000) for var, default, _ in doctor.PORTS}
        self.path.write_text(
            "\n".join(f"{key}={value}" for key, value in expected.items()),
            encoding="utf-8",
        )
        self.assertEqual(doctor.read_env_ports(self.path), expected)

    def test_comments_and_quotes(self) -> None:
        self.path.write_text(
            "# Comment\n"
            'OTHOR_APP_PORT="9000"\n'
            "OTHOR_MAILPIT_PORT='9026'\n"
            "OTHOR_SMTP_PORT=2026 # SMTP\n"
            "UNRELATED=value\n",
            encoding="utf-8",
        )
        self.assertEqual(
            doctor.read_env_ports(self.path),
            {
                "OTHOR_APP_PORT": "9000",
                "OTHOR_MAILPIT_PORT": "9026",
                "OTHOR_SMTP_PORT": "2026",
            },
        )

    def test_env_file_override(self) -> None:
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                doctor,
                "read_env_ports",
                return_value={"OTHOR_APP_PORT": "9000"},
            ),
            patch.object(doctor, "port_free", return_value=True) as free,
        ):
            doctor.check_port("OTHOR_APP_PORT", 8000, "the app", set())
            free.assert_called_once_with(9000)

    def test_environment_takes_precedence(self) -> None:
        with (
            patch.dict(os.environ, {"OTHOR_APP_PORT": "9500"}, clear=True),
            patch.object(
                doctor,
                "read_env_ports",
                return_value={"OTHOR_APP_PORT": "9000"},
            ),
            patch.object(doctor, "port_free", return_value=True) as free,
        ):
            doctor.check_port("OTHOR_APP_PORT", 8000, "the app", set())
            free.assert_called_once_with(9500)

    def test_default_port(self) -> None:
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(doctor, "read_env_ports", return_value={}),
            patch.object(doctor, "port_free", return_value=True) as free,
        ):
            doctor.check_port("OTHOR_APP_PORT", 8000, "the app", set())
            free.assert_called_once_with(8000)


if __name__ == "__main__":
    unittest.main()

import logging
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, call, patch

from utils.installer import install_requirements


class InstallRequirementsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.logger = logging.getLogger("test.utils.installer")
        self.requirements = Path("/plugin/utils")

    @patch("utils.installer._run_python_command", new_callable=AsyncMock)
    async def test_existing_pip_is_used_without_bootstrap(self, run_command):
        run_command.side_effect = [
            (0, b"pip 24.0", b""),
            (0, b"installed", b""),
        ]

        await install_requirements(self.requirements, False, self.logger)

        self.assertEqual(
            run_command.await_args_list,
            [
                call("-m", "pip", "--version"),
                call(
                    "-m",
                    "pip",
                    "install",
                    "--upgrade",
                    str(self.requirements),
                    "-q",
                    "-q",
                ),
            ],
        )

    @patch("utils.installer._run_python_command", new_callable=AsyncMock)
    async def test_missing_pip_is_bootstrapped_before_install(self, run_command):
        run_command.side_effect = [
            (1, b"", b"No module named pip"),
            (0, b"Successfully installed pip", b""),
            (0, b"pip 24.0", b""),
            (0, b"installed", b""),
        ]

        await install_requirements(self.requirements, True, self.logger)

        self.assertEqual(
            run_command.await_args_list,
            [
                call("-m", "pip", "--version"),
                call("-m", "ensurepip", "--upgrade"),
                call("-m", "pip", "--version"),
                call(
                    "-m",
                    "pip",
                    "install",
                    "--upgrade",
                    "--user",
                    str(self.requirements),
                    "-q",
                    "-q",
                ),
            ],
        )

    @patch("utils.installer._run_python_command", new_callable=AsyncMock)
    async def test_bootstrap_failure_is_reported(self, run_command):
        run_command.side_effect = [
            (1, b"", b"No module named pip"),
            (1, b"", b"ensurepip is not available"),
        ]

        with self.assertRaisesRegex(RuntimeError, "ensurepip.*exit code 1"):
            await install_requirements(self.requirements, False, self.logger)

        self.assertEqual(run_command.await_count, 2)

    @patch("utils.installer._run_python_command", new_callable=AsyncMock)
    async def test_pip_still_missing_after_bootstrap_is_reported(self, run_command):
        run_command.side_effect = [
            (1, b"", b"No module named pip"),
            (0, b"ensurepip completed", b""),
            (1, b"", b"No module named pip"),
        ]

        with self.assertRaisesRegex(RuntimeError, "pip is still unavailable"):
            await install_requirements(self.requirements, False, self.logger)

        self.assertEqual(run_command.await_count, 3)

    @patch("utils.installer._run_python_command", new_callable=AsyncMock)
    async def test_install_success_with_stderr_warning_is_accepted(self, run_command):
        run_command.side_effect = [
            (0, b"pip 24.0", b""),
            (0, b"Successfully installed package", b"WARNING: Running pip as root"),
        ]

        await install_requirements(self.requirements, False, self.logger)

        self.assertEqual(run_command.await_count, 2)

    @patch("utils.installer._run_python_command", new_callable=AsyncMock)
    async def test_install_failure_includes_return_code_and_diagnostics(self, run_command):
        run_command.side_effect = [
            (0, b"pip 24.0", b""),
            (1, b"", b"Could not build wheels"),
        ]

        with self.assertRaisesRegex(RuntimeError, "exit code 1") as raised:
            await install_requirements(self.requirements, False, self.logger)

        self.assertIn("Could not build wheels", str(raised.exception))


if __name__ == "__main__":
    unittest.main()

"""Helpers for installing the Extended Utils local package."""

import asyncio
import sys
from pathlib import Path
from subprocess import PIPE


async def _run_python_command(*args):
    """Run a Python module command with the current interpreter."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        *args,
        stdout=PIPE,
        stderr=PIPE,
    )
    stdout, stderr = await process.communicate()
    return process.returncode, stdout, stderr


def _log_output(logger, stdout, stderr):
    if stdout:
        logger.debug("[stdout]\n%s", stdout.decode(errors="replace").rstrip())
    if stderr:
        logger.debug("[stderr]\n%s", stderr.decode(errors="replace").rstrip())


async def _ensure_pip(logger):
    """Ensure pip is available in the interpreter used by the bot."""
    returncode, stdout, stderr = await _run_python_command("-m", "pip", "--version")
    if returncode == 0:
        return

    _log_output(logger, stdout, stderr)
    logger.warning("pip is unavailable; attempting to bootstrap it with ensurepip.")
    returncode, bootstrap_stdout, bootstrap_stderr = await _run_python_command(
        "-m", "ensurepip", "--upgrade"
    )
    _log_output(logger, bootstrap_stdout, bootstrap_stderr)
    if returncode != 0:
        detail = (bootstrap_stderr or bootstrap_stdout).decode(errors="replace").strip()
        raise RuntimeError(
            "Unable to bootstrap pip with ensurepip "
            f"(exit code {returncode}). {detail or 'No diagnostic output was returned.'}"
        )

    returncode, verify_stdout, verify_stderr = await _run_python_command(
        "-m", "pip", "--version"
    )
    _log_output(logger, verify_stdout, verify_stderr)
    if returncode != 0:
        detail = (verify_stderr or verify_stdout).decode(errors="replace").strip()
        raise RuntimeError(
            "ensurepip completed, but pip is still unavailable "
            f"(exit code {returncode}). {detail or 'No diagnostic output was returned.'}"
        )


async def install_requirements(requirements: Path, user_install: bool, logger) -> None:
    """Install a local package, bootstrapping pip if the interpreter lacks it."""
    await _ensure_pip(logger)

    args = ["-m", "pip", "install", "--upgrade"]
    if user_install:
        args.append("--user")
    args.extend([str(requirements), "-q", "-q"])

    logger.debug("Installing `%s`.", requirements)
    returncode, stdout, stderr = await _run_python_command(*args)
    _log_output(logger, stdout, stderr)

    if returncode != 0:
        detail = (stderr or stdout).decode(errors="replace").strip()
        logger.error(
            "Failed to install `%s` (pip exit code %s): %s",
            requirements,
            returncode,
            detail or "No diagnostic output was returned.",
        )
        raise RuntimeError(
            f"Unable to install requirements (pip exit code {returncode}): "
            f"```\n{detail or 'No diagnostic output was returned.'}\n```"
        )

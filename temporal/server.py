#!/usr/bin/env python3
"""Local Temporal dev server with the Web UI for development only.

History is kept in memory. The server stays running until Ctrl+C or SIGTERM:
    .venv/bin/python temporal/server.py
Then open http://localhost:8233.
"""
try:
    import temporalio  # noqa: F401
except ImportError:
    import os
    import sys

    _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _venv = os.path.join(_project_root, ".venv")
    _python = (
        os.path.join(_venv, "Scripts", "python.exe")
        if os.name == "nt"
        else os.path.join(_venv, "bin", "python")
    )
    if sys.prefix != _venv and os.path.exists(_python):
        if os.name == "nt":
            import subprocess

            raise SystemExit(
                subprocess.call([_python, os.path.abspath(__file__), *sys.argv[1:]])
            )
        os.execv(_python, [_python, os.path.abspath(__file__), *sys.argv[1:]])
    raise

import asyncio
import signal
from datetime import timedelta

from temporalio.testing import WorkflowEnvironment


async def main() -> None:
    env = await WorkflowEnvironment.start_local(
        dev_server_download_version="v1.10.1",
        dev_server_startup_timeout=timedelta(minutes=1),
        port=7233,
        ui=True,
        ui_port=8233,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    try:
        print("Temporal dev server listens on localhost:7233")
        print("Open the Temporal Web UI at http://localhost:8233")
        print("Development only: workflow history is kept in memory.")
        await stop.wait()
    finally:
        await env.shutdown()
        print("Temporal dev server stopped.")


if __name__ == "__main__":
    asyncio.run(main())

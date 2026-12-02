"""Regression test for the watchdog tick-socket fallback patch in the built Hermes image."""
from image_probe import run_probe


PROBE = r'''
import asyncio
import errno
import json
import os
import tempfile
from pathlib import Path

from gateway import shutdown_watchdog


async def refuse_unix(*args, **kwargs):
    # Docker Desktop 4.41 bind mounts refuse AF_UNIX nodes with EPERM.
    raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))


asyncio.start_unix_server = refuse_unix


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        await shutdown_watchdog.loop_heartbeat_forever(home=home, should_continue=lambda: False)
        payload = json.loads(shutdown_watchdog.get_loop_heartbeat_path(home).read_text())
        assert payload.get("loop_tick_socket") is True, payload
        assert int(payload.get("loop_tick_tcp_port") or 0) > 0, payload


asyncio.run(main())
'''


if __name__ == "__main__":
    run_probe(
        PROBE,
        "HERMES_SOCKET_TEST_IMAGE",
        "watchdog tick socket fallback regressed",
        "serves the loop tick witness on loopback TCP when AF_UNIX is refused",
    )

"""Regression test for the control-socket stale-inode patch in the built Hermes image."""
from image_probe import run_probe


PROBE = r'''
import asyncio
import errno
import os
import tempfile
from pathlib import Path

from gateway import control_socket
from gateway.control_socket import GatewayControlServer, resolve_client_socket_path

original_bind = GatewayControlServer._bind_posix
refusal = errno.EADDRINUSE


async def bind_like_docker_desktop(self, bind_path, pointer_file):
    # A bind mount refuses the in-home path with ``refusal``; any other path (the private
    # temp-dir fallback) binds normally.
    if bind_path == self._home / control_socket._SOCKET_FILENAME:
        raise OSError(refusal, os.strerror(refusal))
    return await original_bind(self, bind_path, pointer_file)


GatewayControlServer._bind_posix = bind_like_docker_desktop


async def start(home):
    server = GatewayControlServer(home)
    try:
        return await server.start(), server._bind_path
    finally:
        await server.stop()


async def main():
    global refusal
    # Nothing stat-able at the path: a stale inode, so the gateway falls back and clients follow it.
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        started, bound = await start(home)
        assert started, "stale inode must fall back to the private temp dir"
        assert bound.parent != home, bound
        server = GatewayControlServer(home)
        assert await server.start()
        assert resolve_client_socket_path(home) == server._bind_path
        await server.stop()

    # A visible file at the path stands for a live sibling: keep failing loudly.
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        (home / control_socket._SOCKET_FILENAME).touch()
        started, _ = await start(home)
        assert not started, "EADDRINUSE with a visible socket must not fall back"

    # Docker Desktop 4.41 file sharing refuses AF_UNIX nodes with EPERM: fall back as well.
    refusal = errno.EPERM
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        started, bound = await start(home)
        assert started, "EPERM from the bind mount must fall back to the private temp dir"
        assert bound.parent != home, bound


asyncio.run(main())
'''


if __name__ == "__main__":
    run_probe(
        PROBE,
        "HERMES_SOCKET_TEST_IMAGE",
        "control socket stale-inode fallback regressed",
        "falls back past a stale or EPERM-refused control socket and still refuses a live one",
    )

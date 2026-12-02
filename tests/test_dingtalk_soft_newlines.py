"""Regression test for the DingTalk soft-newlines patch in the built Hermes image."""
import os
import subprocess
import sys


# Same image name the build produces; the env vars match config/compose.env.
IMAGE = os.environ.get("HERMES_DINGTALK_TEST_IMAGE") or (
    f"{os.environ.get('HERMES_IMAGE', 'kakalin/hermes-agent')}:{os.environ.get('HERMES_VERSION', 'v0.23.1')}"
)
PROBE = r'''
import asyncio
import json
from types import SimpleNamespace

import httpx

from plugins.platforms.dingtalk import adapter

normalize = adapter.DingTalkAdapter._normalize_markdown

# DingTalk joins single newlines into one paragraph: each line before another line gets a hard break.
assert normalize("第一句，\n第二句。") == "第一句，  \n第二句。", repr(normalize("第一句，\n第二句。"))
# Blank lines, the last line, and lines already ending in a hard break stay as they are.
assert normalize("一\n\n二") == "一\n\n二"
assert normalize("一  \n二") == "一  \n二"
# Code inside ``` fences is not touched.
assert normalize("```\na = 1\nb = 2\n```") == "```\na = 1\nb = 2\n```", repr(normalize("```\na = 1\nb = 2\n```"))


def sent_text():
    """Run _standalone_send against a fake robot API; return the markdown text it posted."""
    seen = {}

    def handler(request):
        body = json.loads(request.content or b"{}")
        seen[request.url.path] = body
        if request.url.path == "/v1.0/oauth2/accessToken":
            return httpx.Response(200, json={"accessToken": "token"})
        return httpx.Response(200, json={"processQueryKey": "k"})

    real_client = httpx.AsyncClient
    httpx.AsyncClient = lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)
    try:
        pconfig = SimpleNamespace(extra={"client_id": "app", "client_secret": "secret"})
        asyncio.run(adapter._standalone_send(pconfig, "cidAbC123==", "第一句，\n第二句。"))
    finally:
        httpx.AsyncClient = real_client
    return json.loads(seen["/v1.0/robot/groupMessages/send"]["msgParam"])["text"]


# Cron scripts send through `hermes send` (_standalone_send), which must apply the same fix.
assert sent_text() == "第一句，  \n第二句。", repr(sent_text())
'''


def main() -> int:
    result = subprocess.run(
        [
            "docker", "run", "--rm",
            "--entrypoint", "/opt/hermes/.venv/bin/python",
            "-w", "/opt/hermes",
            IMAGE, "-c", PROBE,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        "DingTalk soft newlines regressed\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    print(f"OK: {IMAGE} turns single newlines into hard breaks for DingTalk, live and standalone")
    return 0


if __name__ == "__main__":
    sys.exit(main())

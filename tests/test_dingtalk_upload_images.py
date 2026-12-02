"""Regression test for the DingTalk upload-images patch in the built Hermes image."""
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
import tempfile
from types import SimpleNamespace

import httpx

from plugins.platforms.dingtalk import adapter


def send_image(conversation_type):
    """Run send_image_file on a bare adapter against a fake DingTalk; return (result, {path: request})."""
    seen = {}

    def handler(request):
        seen[request.url.path] = request
        if request.url.path == "/media/upload":
            return httpx.Response(200, json={"errcode": 0, "media_id": "@lADPmedia"})
        return httpx.Response(200, json={"processQueryKey": "k"})

    bot = object.__new__(adapter.DingTalkAdapter)
    bot.platform = SimpleNamespace(value="dingtalk")  # read by the name property in log lines
    bot._http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    bot._robot_code = "robot"
    bot._message_contexts = {"cidChat==": SimpleNamespace(conversation_type=conversation_type, sender_staff_id="staff1")}

    async def token():
        return "token"

    bot._get_access_token = token
    with tempfile.NamedTemporaryFile(suffix=".png") as image:
        image.write(b"\x89PNG")
        image.flush()
        result = asyncio.run(bot.send_image_file(chat_id="cidChat==", image_path=image.name))
    return result, seen


# A DM: upload the file, then send it one-on-one to the sender's staff id.
result, seen = send_image("1")
assert result.success, result
upload = seen["/media/upload"]
assert upload.url.params["type"] == "image" and upload.url.params["access_token"] == "token", upload.url
body = json.loads(seen["/v1.0/robot/oToMessages/batchSend"].content)
assert body["userIds"] == ["staff1"] and body["robotCode"] == "robot", body
assert body["msgKey"] == "sampleImageMsg" and json.loads(body["msgParam"]) == {"photoURL": "@lADPmedia"}, body

# A group: same upload, sent to the group's openConversationId.
result, seen = send_image("2")
assert result.success, result
body = json.loads(seen["/v1.0/robot/groupMessages/send"].content)
assert body["openConversationId"] == "cidChat==", body
assert json.loads(body["msgParam"]) == {"photoURL": "@lADPmedia"}, body


def embed(upload_reply):
    """Run _embed_images on a bare adapter against a fake media upload; return (text, remaining media)."""
    bot = object.__new__(adapter.DingTalkAdapter)
    bot.platform = SimpleNamespace(value="dingtalk")  # read by the name property in log lines
    bot._http_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=upload_reply)))

    async def token():
        return "token"

    bot._get_access_token = token
    with tempfile.NamedTemporaryFile(suffix=".png") as image:
        image.write(b"\x89PNG")
        image.flush()
        media = [(image.name, False), ("/tmp/voice.ogg", True)]
        text, remaining = asyncio.run(bot._embed_images("全文", media))
        return text, remaining, image.name


# Image and text go out as ONE markdown message: the image is embedded by media_id, other media stay.
text, remaining, image_path = embed({"errcode": 0, "media_id": "@lADPmedia"})
assert text == "全文\n\n![image](@lADPmedia)", repr(text)
assert remaining == [("/tmp/voice.ogg", True)], remaining
# A failed upload keeps the image as a separate attachment, so it still goes out via send_image_file.
text, remaining, image_path = embed({"errcode": 40035, "errmsg": "bad"})
assert text == "全文", repr(text)
assert remaining == [(image_path, False), ("/tmp/voice.ogg", True)], remaining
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
        "DingTalk image upload regressed\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    print(f"OK: {IMAGE} uploads local images and sends them through the DingTalk robot API")
    return 0


if __name__ == "__main__":
    sys.exit(main())

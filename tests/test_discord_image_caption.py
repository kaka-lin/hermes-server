"""Regression test for the Discord image-caption patch in the built Hermes image."""
import os
import subprocess
import sys


# Same image name the build produces; the env vars match config/compose.env.
IMAGE = os.environ.get("HERMES_DISCORD_TEST_IMAGE") or (
    f"{os.environ.get('HERMES_IMAGE', 'kakalin/hermes-agent')}:{os.environ.get('HERMES_VERSION', 'v0.23.1')}"
)
PROBE = r'''
from gateway.platforms.base import _ExtractedResponse
from plugins.platforms.discord.adapter import DiscordAdapter

bot = object.__new__(DiscordAdapter)


def extracted(text, media, force_document=False):
    return _ExtractedResponse(text_content=text, images=[], media_files=media, local_files=[],
                              force_document_attachments=force_document, pre_extract=text)


# Text + a MEDIA image: the text becomes the image's caption, so Discord sends ONE message.
e = extracted("全文", [("/tmp/a b.png", False), ("/tmp/voice.ogg", True)])
bot._attach_text_to_images(e)
assert e.text_content == "", repr(e.text_content)
assert e.images == [("file:///tmp/a%20b.png", "全文")], e.images
assert e.media_files == [("/tmp/voice.ogg", True)], e.media_files

# Too long for one Discord message, [[as_document]], or no image: left as it was (text sent separately).
for e in (extracted("字" * 2001, [("/tmp/a.png", False)]),
          extracted("全文", [("/tmp/a.png", False)], force_document=True),
          extracted("全文", [("/tmp/voice.ogg", True)])):
    before = (e.text_content, list(e.images), list(e.media_files))
    bot._attach_text_to_images(e)
    assert (e.text_content, e.images, e.media_files) == before, e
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
        "Discord image caption regressed\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    print(f"OK: {IMAGE} sends a reply's text and its MEDIA image as one Discord message")
    return 0


if __name__ == "__main__":
    sys.exit(main())

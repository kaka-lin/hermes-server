"""Regression test for the Discord image-caption patch in the built Hermes image."""
from image_probe import run_probe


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


if __name__ == "__main__":
    run_probe(
        PROBE,
        "HERMES_DISCORD_TEST_IMAGE",
        "Discord image caption regressed",
        "sends a reply's text and its MEDIA image as one Discord message",
    )

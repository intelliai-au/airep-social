"""The two places Chromium is used for real: build.py's cards and shots.py's screenshots.

A session's sandbox may not let Chromium start, so these skip there; CI does not skip.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build
import posts
import shots
from tests import skip


class ChromiumTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            from PIL import Image
            from playwright.sync_api import Error
        except ImportError as exc:
            skip(self, f"{exc.name} is not installed")
        self.image = Image
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        self.renderer = build.PlaywrightRenderer()
        self.addCleanup(self.renderer.close)
        try:
            self.renderer("<body>", self.site / "probe.png", (10, 10))
        except (Error, OSError) as exc:
            skip(self, f"Chromium does not start: {str(exc).splitlines()[0]}")

    def test_every_template_renders_its_own_card_at_full_size(self) -> None:
        # One real post a template, so a broken template or stylesheet shows here and not
        # in a published picture.
        by_template = {p.template: p for p in posts.load_posts() if p.template}
        self.assertGreaterEqual(len(by_template), 4)
        for template, post in by_template.items():
            with self.subTest(template):
                width, height = size = build.SIZES.get(template, build.DEFAULT_SIZE)
                out = self.site / f"{template}.png"
                self.renderer(build.render_html(template, post.fields), out, size)
                with self.image.open(out) as im:
                    self.assertEqual(im.size, (width * 2, height * 2))
                    rgb = im.convert("RGB")
                    # base.css reached the page (its --bg cream), and the card is not blank.
                    self.assertEqual(rgb.getpixel((5, 5)), (0xF4, 0xF2, 0xEC))
                    self.assertGreater(len(rgb.getcolors(1 << 24)), 500)

    def test_a_site_is_shot_on_both_screens_without_its_hidden_parts(self) -> None:
        page = self.site / "page.html"
        page.write_text(
            '<meta name="viewport" content="width=device-width">'
            "<style>body{margin:0;background:#00f;height:2000px}"
            ".bar{background:#f00;height:300px}</style><div class=bar>Coach Sam</div>"
        )
        site = shots.Site("acme", "Acme", page.as_uri(), "acme.au", hide=(".bar",))
        browser = self.renderer._browser  # one Chromium a test is enough
        # _settle waits out animations a page on disk does not have (3 s of the suite).
        with mock.patch.object(shots, "_settle"):
            written = shots.shoot(site, browser, self.site, films="never", log=lambda _m: None)
        sizes = {}
        for path in written:
            with self.image.open(path) as im:
                sizes[path.name] = im.size
                self.assertEqual(im.convert("RGB").getpixel((5, 5)), (0, 0, 255), path.name)
        self.assertEqual(sizes, {"acme-phone.png": (780, 1688), "acme-laptop.png": (2880, 1800)})


if __name__ == "__main__":
    unittest.main()

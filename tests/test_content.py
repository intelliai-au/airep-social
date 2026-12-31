"""The posts that are really going out: every file in content/ and content/held/ can be built.

Run before anything reaches the Sunday job, which would otherwise be the first to notice.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import build
import posts

ROOT = Path(build.__file__).resolve().parent
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def placeholders(name: str) -> set[str]:
    return set(PLACEHOLDER.findall((ROOT / "templates" / name).read_text(encoding="utf-8")))


class RealPostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.posts = posts.load_posts() + posts.load_posts(posts.CONTENT_DIR / "held")

    def test_every_asset_exists_or_can_be_rendered(self) -> None:
        # build.py renders a missing picture on Sunday, but only from a template; it has
        # no way to make a film, a hand-placed card or an original that is not here.
        for post in self.posts:
            with self.subTest(post.slug):
                path = posts.SITE_DIR / post.asset
                if path.is_file():
                    head = path.read_bytes()[:8]
                    if post.is_video:
                        self.assertEqual(head[4:8], b"ftyp", "not an mp4")
                    elif path.suffix == ".png":
                        self.assertEqual(head, b"\x89PNG\r\n\x1a\n", "not a PNG")
                elif post.asset.startswith("images/legacy/"):
                    self.assertTrue((build.LEGACY_DIR / path.name).is_file(), post.asset)
                else:
                    self.assertTrue(post.template, f"{post.asset} is missing")

    def test_every_template_renders_with_the_posts_own_fields(self) -> None:
        for post in self.posts:
            if post.template:
                with self.subTest(post.slug):
                    build.render_html(post.template, post.fields)

    def test_no_field_is_misspelt(self) -> None:
        # An unknown field is ignored and its placeholder goes blank: `headine:` rendered
        # a card with no headline and nothing said so.
        for post in self.posts:
            if not post.template:
                continue
            with self.subTest(post.slug):
                known = placeholders(f"{post.template}.html")
                self.assertLessEqual(set(post.fields), known)
                for row in post.fields.get("rows") or []:
                    self.assertLessEqual(set(row), placeholders(f"{post.template}.row.html"))

    def test_every_picture_says_what_it_shows(self) -> None:
        for post in self.posts:
            if not post.is_video:
                self.assertTrue(post.alt.strip(), f"{post.slug} has no alt text")


if __name__ == "__main__":
    unittest.main()

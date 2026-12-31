"""shots.py's site list, output names and the mpv encode (no browser, no network)."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import shots
from tests import skip


class SiteListTests(unittest.TestCase):
    def test_sites_yaml_lists_live_client_sites_with_facts(self) -> None:
        sites = shots.load_sites()
        self.assertEqual(
            [s.slug for s in sites], ["gripswich", "ascot-vale-driving", "mike-trace-engineering"]
        )
        for site in sites:
            self.assertTrue(site.url.startswith("https://"), site.slug)
            self.assertGreaterEqual(len(site.facts), 2, site.slug)
            self.assertTrue(site.sector and site.plan, site.slug)
        # The pitch demos never appear until their owner says yes.
        text = shots.SITES_YAML.read_text().lower()
        for banned in ("rb-electrical", "hfr-sweeping", "tallowwood", "onrender.com"):
            self.assertNotIn(f"url: https://{banned}", text)

    def test_gripswich_hides_its_day_notice_bar_and_peoples_names(self) -> None:
        site = next(s for s in shots.load_sites() if s.slug == "gripswich")
        self.assertEqual(site.hide[:3], (".site-notice", ".visitbar__now", ".visitbar__dot"))
        # The standings board and Member of the Week name members, and the class
        # lineup names its coaches: never in a post.
        self.assertIn(".sendband", site.hide)
        self.assertIn(".class-card__slot-coach", site.hide)
        self.assertIn(".card__video", site.hide)
        self.assertIn(".class-card__slot-left", site.hide)

    def test_output_paths_follow_the_slug(self) -> None:
        site = shots.Site("acme", "Acme", "https://acme.au", "acme.au")
        self.assertEqual(site.phone_shot, "shots/acme-phone.png")
        self.assertEqual(site.laptop_shot, "shots/acme-laptop.png")
        self.assertEqual(site.film, "video/website_acme_scroll.mp4")
        self.assertEqual(shots.page_slug(site, "/prices/"), "acme-prices")
        self.assertEqual(shots.page_slug(site, "/"), "acme-home")

    def test_every_page_films_on_the_phone_and_the_home_page_on_the_laptop(self) -> None:
        site = shots.Site("acme", "Acme", "https://acme.au", "acme.au", pages=("/prices/",))
        self.assertEqual(site.laptop_film, "video/website_acme_laptop.mp4")
        self.assertEqual(site.film_for("acme", "phone"), site.film)
        page = shots.page_slug(site, "/prices/")
        self.assertEqual(site.film_for(page, "phone"), "video/website_acme-prices_scroll.mp4")
        self.assertIsNone(site.film_for(page, "laptop"))

    def test_film_is_long_enough_and_even_sized_for_the_networks(self) -> None:
        self.assertGreaterEqual(shots.FILM_SECONDS, 3)
        self.assertEqual(shots.PHONE[0] * shots.DEVICE_SCALE % 2, 0)
        self.assertEqual(shots.PHONE[1] * shots.DEVICE_SCALE % 2, 0)


class ShootTests(unittest.TestCase):
    """shoot() and main() with a stand-in browser (test_browser.py uses a real one)."""

    def _films(self, films: str) -> list[str]:
        browser = mock.MagicMock()
        page = browser.new_context.return_value.new_page.return_value
        page.evaluate.return_value = 900
        page.viewport_size = {"height": 844}
        site = shots.Site("acme", "Acme", "https://acme.au", "acme.au", pages=("/prices/",))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "video").mkdir()
            (out / site.film).write_bytes(b"already filmed")
            with mock.patch.object(shots, "_film") as film:
                shots.shoot(site, browser, out, films=films, log=lambda _m: None)
        return [call.args[1].name for call in film.call_args_list]

    def test_a_film_is_made_only_when_asked_for_or_missing(self) -> None:
        # Every new film is a few MB more in git for good.
        new = ["website_acme_laptop.mp4", "website_acme-prices_scroll.mp4"]
        self.assertEqual(self._films("never"), [])
        self.assertEqual(self._films("missing"), new)
        self.assertEqual(self._films("always"), ["website_acme_scroll.mp4", *new])

    def test_one_site_down_does_not_stop_the_others_but_fails_the_run(self) -> None:
        tried: list[str] = []

        def shoot(site: shots.Site, *_a: object, **_k: object) -> None:
            tried.append(site.slug)
            if len(tried) == 1:
                raise TimeoutError("site down")

        sync_api = mock.MagicMock()
        with (
            mock.patch.dict(
                sys.modules, {"playwright": mock.MagicMock(), "playwright.sync_api": sync_api}
            ),
            mock.patch.object(shots, "shoot", shoot),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            code = shots.main(["--films", "never"])
        self.assertEqual(code, 1)
        self.assertEqual(tried, [s.slug for s in shots.load_sites()])
        self.assertIn("site down", err.getvalue())


class EncodeTests(unittest.TestCase):
    def test_mpv_encodes_a_frame_sequence_to_mp4(self) -> None:
        if not shutil.which("mpv"):
            self.skipTest("mpv not installed")
        try:
            from PIL import Image
        except ImportError:  # pragma: no cover
            skip(self, "Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            frames = Path(tmp) / "frames"
            frames.mkdir()
            for i in range(6):
                Image.new("RGB", (64, 128), (i * 40, 80, 120)).save(frames / f"{i:04d}.png")
            out = Path(tmp) / "out.mp4"
            shots.encode_frames(frames, out, fps=6)
            data = out.read_bytes()
        self.assertGreater(len(data), 500)
        self.assertEqual(data[4:8], b"ftyp")
        # faststart: the moov index comes before the media data.
        self.assertLess(data.find(b"moov"), data.find(b"mdat"))

    def test_a_laptop_film_is_scaled_down_to_its_css_size(self) -> None:
        # 2880 x 1800 frames are past H.264 level 4.0; the film is encoded at 1440 x 900.
        if not shutil.which("mpv"):
            self.skipTest("mpv not installed")
        try:
            from PIL import Image
        except ImportError:  # pragma: no cover
            skip(self, "Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            frames = Path(tmp) / "frames"
            frames.mkdir()
            for i in range(4):
                Image.new("RGB", (128, 80), (i * 40, 80, 120)).save(frames / f"{i:04d}.png")
            out = Path(tmp) / "out.mp4"
            shots.encode_frames(frames, out, fps=4, size=(64, 40))
            probe = subprocess.run(
                [
                    "mpv",
                    "--no-config",
                    "--vo=null",
                    "--ao=null",
                    "--frames=1",
                    "--term-playing-msg=SIZE=${width}x${height}",
                    str(out),
                ],
                capture_output=True,
                text=True,
            )
        self.assertIn("SIZE=64x40", probe.stdout)

    def test_a_failed_encode_leaves_no_half_written_film_to_commit(self) -> None:
        # mpv writes its output as it goes; one that dies part-way left
        # website_<slug>_scroll.part.mp4 in site/video/, which refresh_shots then committed.
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake = bin_dir / "mpv"
            fake.write_text(
                "#!/bin/sh\n"
                'for a in "$@"; do case "$a" in --o=*) printf partial > "${a#--o=}";; esac; done\n'
                "echo 'encode failed' >&2\nexit 1\n"
            )
            fake.chmod(0o755)
            frames = Path(tmp) / "frames"
            frames.mkdir()
            video = Path(tmp) / "video"
            video.mkdir()
            out = video / "website_acme_scroll.mp4"
            with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ['PATH']}"}):
                with self.assertRaises(RuntimeError):
                    shots.encode_frames(frames, out, fps=6)
            self.assertEqual(list(video.iterdir()), [])

    def test_git_never_picks_up_a_half_written_film(self) -> None:
        # A run killed mid-encode (author.py's shots timeout) cannot clean up after itself.
        proc = subprocess.run(
            ["git", "check-ignore", "-q", "site/video/website_acme_scroll.part.mp4"],
            cwd=shots.ROOT,
        )
        self.assertEqual(proc.returncode, 0)
        proc = subprocess.run(
            ["git", "check-ignore", "-q", "site/video/website_acme_scroll.mp4"], cwd=shots.ROOT
        )
        self.assertEqual(proc.returncode, 1)


if __name__ == "__main__":
    unittest.main()

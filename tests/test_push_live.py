"""push.py --live from start to finish, with Buffer, Pages and Telegram stubbed.

This is the run that posts to the real pages every Sunday, so what reaches Buffer, what is
remembered and what Keiran is told are all checked together.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import requests

import buffer_api
import push
import schedule
import state

ENV = {
    "BUFFER_API_KEY": "secret-buffer-key",
    "BUFFER_LINKEDIN_CHANNEL_ID": "chan-li",
    "BUFFER_FACEBOOK_CHANNEL_ID": "chan-fb",
    "ASTRID_WEBHOOK_URL": "https://example.invalid/webhooks/hook-id",
}
BASE = push.DEFAULT_PAGES_BASE_URL
IMAGE, FILM = "2027-01-12-card", "2027-01-13-film"
CAPTION = (
    "linkedin: |\n  LI line\n  https://intelliai.au/\nfacebook: |\n  FB line\n  intelliai.au\n"
)


class FrozenClock(datetime):
    """Sunday 10 Jan 2027, 18:00 AEST: when the timer fires."""

    @classmethod
    def now(cls, tz=None):
        return cls(2027, 1, 10, 18, 0, tzinfo=schedule.AEST).astimezone(tz)


class LivePushTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.state_path = self.tmp / "pushed.json"
        self.env_path = self.tmp / "env"
        self.env_path.write_text("".join(f"{k}={v}\n" for k, v in ENV.items()))
        self.env_path.chmod(0o600)
        content = self.tmp / "content"
        content.mkdir()
        (content / f"{IMAGE}.yaml").write_text(
            f"date: 2027-01-12\nslot: website\nimage: images/card.png\nalt: a card\n{CAPTION}"
        )
        (content / f"{FILM}.yaml").write_text(
            "date: 2027-01-13\nslot: website\nvideo: video/film.mp4\n"
            f"thumbnail_offset_ms: 3000\n{CAPTION}"
        )
        self.channels = [
            {"id": "chan-li", "service": "linkedin", "isDisconnected": False},
            {"id": "chan-fb", "service": "facebook", "isDisconnected": False},
        ]
        self.missing: set[str] = set()  # asset URLs Pages does not serve
        self.refused: set[tuple[str, str]] = set()  # (channel id, asset URL) Buffer refuses
        self.created: list[dict] = []
        self.sent: list[str] = []

    def _create(self, token: str, create_input: dict) -> str:
        self.assertEqual(token, ENV["BUFFER_API_KEY"])
        if (create_input["channelId"], self._url(create_input)) in self.refused:
            raise buffer_api.BufferError("Buffer createPost failed: queue full")
        self.created.append(create_input)
        return f"post-{len(self.created)}"

    @staticmethod
    def _url(create_input: dict) -> str:
        (asset,) = create_input["assets"]
        return next(iter(asset.values()))["url"]

    def _run(self) -> int:
        self.head = mock.Mock(side_effect=lambda url: url not in self.missing)
        out = io.StringIO()
        with (
            mock.patch.object(push, "datetime", FrozenClock),
            mock.patch.object(push.buffer_api, "list_channels", lambda _token: self.channels),
            mock.patch.object(push.buffer_api, "create_post", self._create),
            mock.patch.object(push, "head_ok", self.head),
            mock.patch.object(push, "notify", lambda _url, _secret, text: self.sent.append(text)),
            contextlib.redirect_stdout(out),
        ):
            code = push.main(
                [
                    "--live",
                    *("--env", str(self.env_path)),
                    *("--state", str(self.state_path)),
                    *("--content", str(self.tmp / "content")),
                ]
            )
        self.assertNotIn(ENV["BUFFER_API_KEY"], out.getvalue())
        return code

    def _pushed(self) -> dict[str, list[str]]:
        return {slug: sorted(chs) for slug, chs in state.load_state(self.state_path).items()}

    def test_a_clean_sunday_schedules_records_and_reports_every_post(self) -> None:
        self.assertEqual(self._run(), 0)
        self.assertEqual(
            [(c["channelId"], self._url(c), c["dueAt"]) for c in self.created],
            [
                ("chan-li", f"{BASE}images/card.png", "2027-01-11T21:30:00Z"),
                ("chan-fb", f"{BASE}images/card.png", "2027-01-12T08:30:00Z"),
                ("chan-li", f"{BASE}video/film.mp4", "2027-01-12T21:30:00Z"),
                ("chan-fb", f"{BASE}video/film.mp4", "2027-01-13T08:30:00Z"),
            ],
        )
        linkedin, facebook, film, _ = self.created
        self.assertIn("LI line", linkedin["text"])
        self.assertIn("#WebDesign", linkedin["text"])
        self.assertIn("FB line", facebook["text"])
        self.assertNotIn("#", facebook["text"])
        self.assertEqual(linkedin["assets"][0]["image"]["metadata"], {"altText": "a card"})
        self.assertEqual(film["assets"][0]["video"]["metadata"], {"thumbnailOffset": 3000})
        saved = state.load_state(self.state_path)
        self.assertEqual(
            saved[IMAGE]["facebook"],
            {
                "post_id": "post-2",
                "due_at": "2027-01-12T08:30:00Z",
                "pushed_at": "2027-01-10T18:00:00+10:00",
            },
        )
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Scheduled 4 of 4 posts", self.sent[0])

    def test_a_second_run_creates_nothing(self) -> None:
        self._run()
        self.created.clear()
        self.assertEqual(self._run(), 0)
        self.assertEqual(self.created, [])

    def test_a_disconnected_page_holds_back_only_itself(self) -> None:
        # The live case of 27 Dec 2026: Facebook lost its authorisation, LinkedIn had not.
        self.channels[1]["isDisconnected"] = True
        self.assertEqual(self._run(), 1)
        self.assertEqual(self._pushed(), {IMAGE: ["linkedin"], FILM: ["linkedin"]})
        self.assertIn("⚠ facebook page is no longer authorised", self.sent[0])
        # Reconnected, the next run picks up exactly what was held back.
        self.channels[1]["isDisconnected"] = False
        self.created.clear()
        self.assertEqual(self._run(), 0)
        self.assertEqual([c["channelId"] for c in self.created], ["chan-fb", "chan-fb"])

    def test_a_channel_the_key_cannot_see_is_an_alert(self) -> None:
        self.channels.pop(0)
        self.assertEqual(self._run(), 1)
        self.assertEqual(self._pushed(), {IMAGE: ["facebook"], FILM: ["facebook"]})
        self.assertIn("⚠ linkedin channel id is not visible", self.sent[0])

    def test_an_asset_not_on_pages_is_skipped_on_both_channels_and_told_once(self) -> None:
        self.missing.add(f"{BASE}images/card.png")
        self.assertEqual(self._run(), 1)
        self.assertEqual(self._pushed(), {FILM: ["facebook", "linkedin"]})
        self.assertEqual(self.sent[0].count("did not answer HEAD 200"), 1)
        self.assertEqual(self.head.call_count, 2)  # each miss costs minutes of retries

    def test_a_post_buffer_refuses_is_not_recorded_and_the_rest_still_go(self) -> None:
        self.refused.add(("chan-li", f"{BASE}images/card.png"))
        self.assertEqual(self._run(), 1)
        self.assertEqual(self._pushed(), {IMAGE: ["facebook"], FILM: ["facebook", "linkedin"]})
        self.assertIn(f"⚠ {IMAGE} linkedin: Buffer createPost failed: queue full", self.sent[0])
        self.assertIn("Scheduled 3 of 4", self.sent[0])

    def test_a_crash_part_way_keeps_what_buffer_already_holds(self) -> None:
        # Saved after every post: one save at the end would lose them all here, and the
        # next Sunday would post each of them a second time.
        create = self._create

        def crash_on_the_third(token: str, create_input: dict) -> str:
            if len(self.created) == 2:
                raise KeyboardInterrupt
            return create(token, create_input)

        with mock.patch.object(self, "_create", crash_on_the_third):
            with self.assertRaises(KeyboardInterrupt):
                self._run()
        self.assertEqual(self._pushed(), {IMAGE: ["facebook", "linkedin"]})

    def test_an_incomplete_or_open_env_file_stops_the_run(self) -> None:
        for body, mode in (("BUFFER_API_KEY=k\n", 0o600), (self.env_path.read_text(), 0o644)):
            self.env_path.write_text(body)
            self.env_path.chmod(mode)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self._run(), 2)
        self.assertEqual(self.created, [])


class WebhookTests(unittest.TestCase):
    def _post(self, secret: str) -> mock.Mock:
        with mock.patch.object(push.requests, "post") as post:
            push.notify("https://example.invalid/w", secret, "héllo")
        post.return_value.raise_for_status.assert_called_once_with()
        return post

    def test_the_message_is_signed_over_the_exact_bytes_sent(self) -> None:
        call = self._post("s3cret").call_args
        body = call.kwargs["data"]
        self.assertEqual(json.loads(body), {"event_type": "airep_social", "message": "héllo"})
        self.assertEqual(
            call.kwargs["headers"]["X-Hub-Signature-256"],
            "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest(),
        )

    def test_no_secret_means_no_signature(self) -> None:
        self.assertNotIn("X-Hub-Signature-256", self._post("").call_args.kwargs["headers"])


class HeadOnceTests(unittest.TestCase):
    def test_only_a_200_counts(self) -> None:
        for status, ok in ((200, True), (404, False), (503, False)):
            with mock.patch.object(push.requests, "head") as head:
                head.return_value.status_code = status
                self.assertIs(push.head_once("https://x/a.png"), ok, status)
        with mock.patch.object(push.requests, "head", side_effect=requests.ConnectionError):
            self.assertIs(push.head_once("https://x/a.png"), False)


if __name__ == "__main__":
    unittest.main()

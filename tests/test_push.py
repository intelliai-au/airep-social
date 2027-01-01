"""push.py's dry run, env-file guard, createPost shapes and the Telegram preview."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime
from pathlib import Path

import buffer_api
import posts
import push
import schedule


class DryRunTests(unittest.TestCase):
    def test_dry_run_prints_the_fortnight_and_sends_nothing(self) -> None:
        # Pin the tree to November so the "runs out" line does not move as months are written.
        real = posts.load_posts

        def november_only(*args, **kwargs):
            return [p for p in real(*args, **kwargs) if p.date < date(2026, 12, 1)]

        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with (
                unittest.mock.patch.object(push.posts_mod, "load_posts", november_only),
                contextlib.redirect_stdout(out),
            ):
                code = push.main(
                    ["--today", "2026-11-15", "--state", str(Path(tmp) / "pushed.json")]
                )
            text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("DRY RUN", text)
        # Never more than six queued a channel: Thu 26 Nov waits for the next Sunday.
        self.assertIn("Already queued in Buffer: LinkedIn 0, Facebook 0 (cap 6 a channel)", text)
        self.assertIn("12 createPost call(s) planned", text)
        self.assertIn("Tue 17 Nov 07:30 LI", text)
        self.assertIn("Wed 25 Nov 18:30 FB", text)
        self.assertNotIn("Thu 26 Nov 07:30", text)
        self.assertIn("video/airep_reorder_music.mp4", text)
        self.assertIn("images/2026-11-20-website-gripswich.png", text)
        self.assertIn(push.VETO_LINE, text)
        self.assertIn("LinkedIn 6, Facebook 6", text)
        # The last November post is Thu 26 Nov (the tree is pinned to November above).
        self.assertIn("Content runs out Thu 26 Nov: the author timer writes December", text)

    def test_next_sunday_queues_the_next_fortnight_under_the_cap(self) -> None:
        # State as the 15 Nov live run leaves it (17-25 Nov queued on both pages).
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "pushed.json"
            import state as state_mod

            now = datetime(2026, 11, 15, 18, 0, tzinfo=schedule.AEST)
            data: dict = {}
            for item in schedule.plan(posts.load_posts(), now, {}):
                state_mod.record(
                    data,
                    item.slug,
                    item.channel,
                    "id",
                    schedule.due_at_iso(item.date, item.channel),
                    "at",
                )
            state_mod.save_state(data, state_path)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                push.main(["--today", "2026-11-22", "--state", str(state_path)])
        text = out.getvalue()
        self.assertIn("Already queued in Buffer: LinkedIn 2, Facebook 2", text)
        # Three a week from 23 Nov, so the fortnight to 6 Dec holds Thu 26 Nov and Tue 1,
        # Wed 2 (the spreadsheets film, on a day held for it) and Thu 3 Dec: four a channel
        # on top of the two queued fills the cap of six exactly.
        self.assertIn("8 createPost call(s) planned", text)
        self.assertIn("Thu 26 Nov 07:30 LI", text)
        self.assertIn("Wed 02 Dec 07:30 LI", text)
        self.assertIn("Thu 03 Dec 18:30 FB", text)
        self.assertNotIn("Tue 08 Dec", text)

    def test_second_run_after_a_push_plans_nothing_new(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "pushed.json"
            import state as state_mod

            data: dict = {}
            for post in posts.load_posts():
                for channel in schedule.CHANNELS:
                    state_mod.record(data, post.slug, channel, "id", "due", "at")
            state_mod.save_state(data, state_path)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                push.main(["--today", "2026-11-15", "--state", str(state_path)])
        self.assertIn("0 createPost call(s) planned", out.getvalue())


class LiveGuardTests(unittest.TestCase):
    def test_live_refuses_a_pretend_date_before_touching_buffer(self) -> None:
        # --today is a dry-run aid: with --live it would createPost with past dueAts.
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text(
                "BUFFER_API_KEY=k\nBUFFER_LINKEDIN_CHANNEL_ID=l\n"
                "BUFFER_FACEBOOK_CHANNEL_ID=f\nASTRID_WEBHOOK_URL=u\n"
            )
            os.chmod(env_path, 0o600)

            def boom(*_a, **_k):
                raise AssertionError("Buffer was called")

            err = io.StringIO()
            with (
                unittest.mock.patch.object(buffer_api, "list_channels", boom),
                unittest.mock.patch.object(buffer_api, "create_post", boom),
                contextlib.redirect_stderr(err),
            ):
                code = push.main(["--live", "--today", "2026-11-15", "--env", str(env_path)])
        self.assertEqual(code, 2)
        self.assertIn("--today is for dry runs", err.getvalue())

    def test_a_buffer_outage_on_sunday_still_sends_the_alert(self) -> None:
        # list_channels raised straight out of main(): no Telegram, a traceback in the
        # journal, and the week's posts silently unscheduled.
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text(
                "BUFFER_API_KEY=k\nBUFFER_LINKEDIN_CHANNEL_ID=l\n"
                "BUFFER_FACEBOOK_CHANNEL_ID=f\nASTRID_WEBHOOK_URL=u\n"
            )
            os.chmod(env_path, 0o600)
            state_path = Path(tmp) / "pushed.json"

            def outage(*_a, **_k):
                raise buffer_api.BufferError("Buffer HTTP 503: upstream unavailable")

            def boom(*_a, **_k):
                raise AssertionError("createPost was called")

            sent: list[str] = []
            with (
                unittest.mock.patch.object(buffer_api, "list_channels", outage),
                unittest.mock.patch.object(buffer_api, "create_post", boom),
                unittest.mock.patch.object(push, "notify", lambda _u, _s, text: sent.append(text)),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = push.main(
                    ["--live", "--env", str(env_path), "--state", str(state_path), "--skip-head"]
                )
            self.assertFalse(state_path.exists())  # nothing recorded as pushed
        self.assertEqual(code, 1)
        self.assertEqual(len(sent), 1)
        self.assertIn("Buffer HTTP 503", sent[0])

    def test_a_content_file_that_does_not_load_on_sunday_reaches_telegram(self) -> None:
        # One bad file holds back the whole fortnight; on --live it went to stderr only,
        # which nobody reads on a Sunday, and the posts quietly stopped.
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text(
                "BUFFER_API_KEY=k\nBUFFER_LINKEDIN_CHANNEL_ID=l\n"
                "BUFFER_FACEBOOK_CHANNEL_ID=f\nASTRID_WEBHOOK_URL=u\n"
            )
            os.chmod(env_path, 0o600)
            content = Path(tmp) / "content"
            content.mkdir()
            (content / "2027-01-05-x.yaml").write_text("date: 2027-01-05\n")

            def boom(*_a, **_k):
                raise AssertionError("Buffer was called")

            sent: list[str] = []
            with (
                unittest.mock.patch.object(buffer_api, "list_channels", boom),
                unittest.mock.patch.object(buffer_api, "create_post", boom),
                unittest.mock.patch.object(push, "notify", lambda _u, _s, text: sent.append(text)),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                live = ["--env", str(env_path), "--content", str(content), "--skip-head"]
                code = push.main(["--live", *live, "--state", str(Path(tmp) / "s.json")])
                self.assertEqual(code, 2)
                self.assertEqual(len(sent), 1)
                self.assertIn("2027-01-05-x.yaml", sent[0])
                push.main(["--live", "--no-notify", *live])
                push.main(live)  # a dry run never notifies
        self.assertEqual(len(sent), 1)

    def test_alert_sends_its_text_and_touches_nothing_else(self) -> None:
        # run.sh's own failures (a pull that stops the run) reach Telegram through this.
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text("ASTRID_WEBHOOK_URL=u\n")
            os.chmod(env_path, 0o600)

            def boom(*_a, **_k):
                raise AssertionError("Buffer was called")

            sent: list[str] = []
            with (
                unittest.mock.patch.object(buffer_api, "list_channels", boom),
                unittest.mock.patch.object(buffer_api, "create_post", boom),
                unittest.mock.patch.object(push, "notify", lambda _u, _s, text: sent.append(text)),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                code = push.main(["--alert", "git pull failed", "--env", str(env_path)])
                self.assertEqual((code, sent), (0, ["git pull failed"]))
                env_path.write_text("")
                self.assertEqual(push.main(["--alert", "x", "--env", str(env_path)]), 2)
        self.assertEqual(sent, ["git pull failed"])

    def test_a_failed_webhook_is_one_line_that_never_shows_its_url(self) -> None:
        # requests names the URL in its error, and the webhook's URL is the credential:
        # a traceback in the journal would carry it.
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text("ASTRID_WEBHOOK_URL=https://example.invalid/webhooks/hook-id\n")
            os.chmod(env_path, 0o600)

            def refuse(url, *_a, **_k):
                raise push.requests.HTTPError(f"404 Client Error: Not Found for url: {url}")

            err = io.StringIO()
            with (
                unittest.mock.patch.object(push, "notify", refuse),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err),
            ):
                code = push.main(["--alert", "x", "--env", str(env_path)])
        self.assertEqual(code, 1)
        self.assertIn("HTTPError", err.getvalue())
        self.assertNotIn("hook-id", err.getvalue())


class EnvTests(unittest.TestCase):
    def test_env_file_must_be_private(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "env"
            path.write_text("BUFFER_API_KEY=k\n")
            os.chmod(path, 0o644)
            with self.assertRaisesRegex(push.EnvError, "must be 600"):
                push.load_env(path, require_secrets=False)
            os.chmod(path, 0o600)
            with self.assertRaisesRegex(push.EnvError, "lacks"):
                push.load_env(path, require_secrets=True)
            path.write_text(
                "# c\nBUFFER_API_KEY='k'\nBUFFER_LINKEDIN_CHANNEL_ID=l\n"
                'BUFFER_FACEBOOK_CHANNEL_ID=f\nASTRID_WEBHOOK_URL="u"\n'
            )
            env = push.load_env(path, require_secrets=True)
            self.assertEqual(env["BUFFER_API_KEY"], "k")
            self.assertEqual(env["ASTRID_WEBHOOK_URL"], "u")

    def test_missing_env_is_fine_for_a_dry_run_only(self) -> None:
        missing = Path(tempfile.gettempdir()) / "airep-social-no-such-env"
        self.assertEqual(push.load_env(missing, require_secrets=False), {})
        with self.assertRaises(push.EnvError):
            push.load_env(missing, require_secrets=True)


class CreateInputTests(unittest.TestCase):
    def test_image_post_for_facebook(self) -> None:
        inp = buffer_api.build_create_input(
            "fb1",
            "facebook",
            "hi https://intelliai.au",
            "https://x/a.png",
            "2026-11-17T08:30:00Z",
            alt_text="alt",
        )
        self.assertEqual(inp["mode"], "customScheduled")
        self.assertEqual(inp["dueAt"], "2026-11-17T08:30:00Z")
        self.assertEqual(
            inp["assets"], [{"image": {"url": "https://x/a.png", "metadata": {"altText": "alt"}}}]
        )
        self.assertEqual(inp["metadata"], {"facebook": {"type": "post"}})
        self.assertEqual(inp["schedulingType"], "automatic")

    def test_video_post_for_linkedin(self) -> None:
        inp = buffer_api.build_create_input(
            "li1",
            "linkedin",
            "t",
            "https://x/v.mp4",
            "2026-11-16T21:30:00Z",
            is_video=True,
            thumbnail_offset_ms=3000,
        )
        self.assertEqual(
            inp["assets"],
            [{"video": {"url": "https://x/v.mp4", "metadata": {"thumbnailOffset": 3000}}}],
        )
        self.assertNotIn("metadata", inp)  # LinkedIn needs no post type
        self.assertNotIn("thumbnailUrl", inp["assets"][0]["video"])  # the API rejects it


class TelegramTextTests(unittest.TestCase):
    def test_preview_lists_each_post_once_with_its_url(self) -> None:
        post_list = posts.load_posts()
        by_slug = {p.slug: p for p in post_list}
        now = push._now("2026-11-15")
        plan = schedule.plan(post_list, now, {})
        text = push.telegram_text(
            date(2026, 11, 15),
            plan,
            by_slug,
            "https://pages/site/",
            scheduled=plan,
            alerts=["facebook page is no longer authorised"],
            runs_out=date(2026, 11, 26),
            write_ahead=True,
            dry_run=False,
        )
        self.assertEqual(text.count("airep_reorder_music.mp4"), 1)
        self.assertIn("Scheduled 12 of 12", text)
        self.assertIn("Fri 20 Nov · website", text)
        self.assertIn("⚠ facebook page is no longer authorised", text)
        self.assertIn("Content runs out Thu 26 Nov", text)
        self.assertLessEqual(len(text), 3500)

    def test_a_disconnected_page_is_not_counted_as_scheduled(self) -> None:
        # 27 Dec 2026: Facebook had lost its sign-in and got nothing, but the summary said
        # "LinkedIn 2, Facebook 2" and gave every post a Facebook time.
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text(
                "BUFFER_API_KEY=k\nBUFFER_LINKEDIN_CHANNEL_ID=l\n"
                "BUFFER_FACEBOOK_CHANNEL_ID=f\nASTRID_WEBHOOK_URL=u\n"
            )
            os.chmod(env_path, 0o600)
            channels = [
                {"id": "l", "service": "linkedin", "isDisconnected": False},
                {"id": "f", "service": "facebook", "isDisconnected": True},
            ]
            sent: list[str] = []
            with (
                unittest.mock.patch.object(
                    push, "_now", lambda _t: datetime(2026, 11, 15, 18, 0, tzinfo=schedule.AEST)
                ),
                unittest.mock.patch.object(buffer_api, "list_channels", lambda _k: channels),
                unittest.mock.patch.object(buffer_api, "create_post", lambda *_a: "id"),
                unittest.mock.patch.object(push, "notify", lambda _u, _s, text: sent.append(text)),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                live = ["--live", "--env", str(env_path), "--skip-head"]
                code = push.main([*live, "--state", str(Path(tmp) / "pushed.json")])
        self.assertEqual(code, 1)
        self.assertIn("Scheduled 6 of 12 posts in Buffer (LinkedIn 6, Facebook 0)", sent[0])
        self.assertIn("LI 07:30", sent[0])
        self.assertNotIn("FB 18:30", sent[0])
        self.assertIn("⚠ facebook page is no longer authorised", sent[0])

    def test_a_post_no_page_took_says_so(self) -> None:
        post_list = posts.load_posts()
        plan = schedule.plan(post_list, push._now("2026-11-15"), {})
        text = push.telegram_text(
            date(2026, 11, 15),
            plan,
            {p.slug: p for p in post_list},
            "https://pages/site/",
            scheduled=[],
            alerts=[],
            runs_out=date(2026, 11, 26),
            write_ahead=False,
            dry_run=False,
        )
        self.assertIn("Tue 17 Nov · feature · not scheduled", text)


class HeadRetryTests(unittest.TestCase):
    """Pages may still be rebuilding when push.py runs, so a HEAD miss is retried."""

    def test_succeeds_after_pages_catches_up(self) -> None:
        answers = iter([False, False, True])
        slept: list[float] = []
        logged: list[str] = []
        with unittest.mock.patch.object(push, "head_once", lambda _u: next(answers)):
            ok = push.head_ok("https://x/a.png", sleep=slept.append, log=logged.append)
        self.assertTrue(ok)
        self.assertEqual(slept, [30, 60])
        self.assertEqual(len(logged), 2)
        self.assertIn("attempt 1/4", logged[0])

    def test_gives_up_after_a_bounded_wait(self) -> None:
        calls = 0

        def never(_url: str) -> bool:
            nonlocal calls
            calls += 1
            return False

        slept: list[float] = []
        with unittest.mock.patch.object(push, "head_once", never):
            ok = push.head_ok("https://x/a.png", sleep=slept.append, log=lambda _m: None)
        self.assertFalse(ok)
        self.assertEqual(calls, len(push.HEAD_RETRY_DELAYS) + 1)
        self.assertLessEqual(sum(slept), 240)  # ~4 minutes at most
        self.assertEqual(slept, list(push.HEAD_RETRY_DELAYS))


class SentListingTests(unittest.TestCase):
    def test_first_line_prints_plainly_not_as_a_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            env_path.write_text(
                "BUFFER_API_KEY=k\nBUFFER_LINKEDIN_CHANNEL_ID=l\n"
                "BUFFER_FACEBOOK_CHANNEL_ID=f\nASTRID_WEBHOOK_URL=u\n"
            )
            os.chmod(env_path, 0o600)
            channels = [{"organization_id": "o", "id": "l", "service": "linkedin"}]
            sent = [
                {
                    "id": "p1",
                    "dueAt": "2026-01-02T07:30:00Z",
                    "channel": {"service": "linkedin"},
                    "text": "First line\nsecond line",
                }
            ]
            out = io.StringIO()
            with (
                unittest.mock.patch.object(buffer_api, "list_channels", lambda _k: channels),
                unittest.mock.patch.object(buffer_api, "sent_posts", lambda *_a: sent),
                contextlib.redirect_stdout(out),
            ):
                code = push.main(["--sent", "--env", str(env_path)])
        self.assertEqual(code, 0)
        self.assertIn("2026-01-02 linkedin  p1  First line", out.getvalue())
        self.assertNotIn("['First line']", out.getvalue())


if __name__ == "__main__":
    unittest.main()

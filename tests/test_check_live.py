"""check_live.py: the checks that say whether the pages and the Sunday run are healthy."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import requests

import check_live
import posts
import schedule
from tests.test_schedule import as_pushed

SUNDAY_RUN = datetime(2027, 1, 10, 18, 0, tzinfo=schedule.AEST)
MONDAY = datetime(2027, 1, 11, 8, 0, tzinfo=schedule.AEST)


def _post(day: date, image: str | None = None, video: str | None = None) -> posts.Post:
    return posts.Post(f"{day}-x", day, "website", "x", "x", image=image, video=video)


class LastRunTests(unittest.TestCase):
    def test_it_is_the_sunday_evening_just_gone(self) -> None:
        self.assertEqual(check_live.last_run(MONDAY), SUNDAY_RUN)
        self.assertEqual(check_live.last_run(SUNDAY_RUN), SUNDAY_RUN)
        before = SUNDAY_RUN.replace(hour=17, minute=59)
        self.assertEqual(check_live.last_run(before).date(), date(2027, 1, 3))

    def test_it_matches_the_timer(self) -> None:
        timer = (Path(check_live.__file__).parent / "deploy" / "airep-social.timer").read_text()
        self.assertEqual(check_live.RUN_WEEKDAY, 6)  # Sunday
        self.assertIn(f"\nOnCalendar=Sun *-*-* {check_live.RUN_HOUR}:00:00\n", timer)


class QueueTests(unittest.TestCase):
    def setUp(self) -> None:
        # More posts than one run may queue, so the cap is in play.
        days = schedule.cadence(date(2027, 1, 12), date(2027, 2, 25))
        self.posts = [_post(day, image="images/x.png") for day in days]
        self.pushed = as_pushed(schedule.plan(self.posts, SUNDAY_RUN, {}))

    def test_a_clean_sunday_has_no_problems_all_week(self) -> None:
        for day in (11, 14, 17):
            now = MONDAY.replace(day=day)
            self.assertEqual(check_live.queue_problems(self.posts, self.pushed, now), [], day)

    def test_one_page_left_behind_is_named(self) -> None:
        # 27 Dec 2026: LinkedIn was scheduled, Facebook had lost its authorisation.
        for channels in self.pushed.values():
            del channels["facebook"]
        problems = check_live.queue_problems(self.posts, self.pushed, MONDAY)
        self.assertEqual(len(problems), len(self.pushed))
        self.assertEqual(problems[0], "2027-01-12-x is not scheduled on facebook (due Tue 12 Jan)")

    def test_a_run_that_never_happened_is_caught(self) -> None:
        self.assertTrue(check_live.queue_problems(self.posts, self.pushed, MONDAY.replace(day=18)))


class PagesTests(unittest.TestCase):
    TODAY = date(2027, 1, 11)

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        for name in ("images/a.png", "video/b.mp4", "images/old.png"):
            (self.site / name).parent.mkdir(exist_ok=True)
            (self.site / name).write_bytes(b"12345")
        self.posts = [
            _post(date(2027, 1, 5), image="images/old.png"),
            _post(date(2027, 1, 12), image="images/a.png"),
            _post(date(2027, 1, 13), video="video/b.mp4"),
            _post(date(2027, 1, 14), image="images/not-rendered-yet.png"),
        ]
        self.replies: dict[str, list[object]] = {
            "images/a.png": [(200, "image/png", "5")],
            "video/b.mp4": [(200, "video/mp4", "5")],
        }
        self.slept: list[float] = []

    def _head(self, url: str, **_kw: object) -> mock.Mock:
        # The last reply repeats. An asset with none listed fails the test by KeyError.
        queue = self.replies[url.removeprefix("https://pages/site/")]
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, Exception):
            raise reply
        status, kind, length = reply
        return mock.Mock(
            status_code=status, headers={"Content-Type": kind, "Content-Length": length}
        )

    def _problems(self, wait: float = 0) -> list[str]:
        with mock.patch.object(check_live.requests, "head", self._head):
            return check_live.page_problems(
                self.posts,
                self.TODAY,
                wait=wait,
                base="https://pages/site/",
                site_dir=self.site,
                sleep=self.slept.append,
            )

    def test_the_coming_assets_are_checked_and_past_or_unrendered_ones_are_not(self) -> None:
        self.assertEqual(self._problems(), [])

    def test_everything_buffer_would_choke_on_is_a_problem(self) -> None:
        for reply, reason in (
            ((404, "text/html", "9"), "HTTP 404"),
            ((200, "text/html", "5"), "served as 'text/html'"),
            ((200, "video/mp4", "4"), "4 bytes served, 5 in the repo"),
            (requests.ConnectionError(), "ConnectionError"),
        ):
            self.replies["video/b.mp4"] = [reply]
            (problem,) = self._problems()
            self.assertIn("https://pages/site/video/b.mp4", problem)
            self.assertIn(reason, problem)

    def test_wait_gives_a_deploy_time_to_land_but_not_forever(self) -> None:
        self.replies["images/a.png"].insert(0, (404, "text/html", "9"))
        self.assertEqual(self._problems(wait=600), [])
        self.assertEqual(self.slept, [20])
        self.replies["images/a.png"] = [(404, "text/html", "9")]
        self.slept.clear()
        self.assertEqual(len(self._problems(wait=50)), 1)
        self.assertEqual(self.slept, [20, 20, 10])


class MainTests(unittest.TestCase):
    def _main(self, *args: str, queue: list[str], pages: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(check_live, "queue_problems", lambda *_a: queue),
            mock.patch.object(check_live, "page_problems", lambda *_a, **_k: pages),
            contextlib.redirect_stdout(out),
        ):
            return check_live.main(list(args)), out.getvalue()

    def test_the_exit_code_is_what_turns_ci_red(self) -> None:
        self.assertEqual(self._main("--queue", "--pages", queue=[], pages=[])[0], 0)
        for queue, pages in ((["q"], []), ([], ["p"])):
            code, text = self._main("--queue", "--pages", queue=queue, pages=pages)
            self.assertEqual(code, 1)
            self.assertIn(f"PROBLEM  {(queue + pages)[0]}", text)
        self.assertEqual(self._main("--pages", queue=["not asked for"], pages=[])[0], 0)

    def test_checking_nothing_is_a_usage_error_not_a_pass(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            check_live.main([])


if __name__ == "__main__":
    unittest.main()

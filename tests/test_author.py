"""author.py's planning and brief rendering, without the SDK, git or a network."""

from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import author  # noqa: E402
import schedule  # noqa: E402


class PlanningTests(unittest.TestCase):
    def test_missing_days_cover_the_month_after_next_and_skip_what_exists(self) -> None:
        have = {date(2026, 11, 17), date(2026, 11, 18), date(2026, 11, 19)}
        days = author.missing_days(have, date(2026, 11, 8))
        self.assertEqual(days[0], date(2026, 11, 20))  # the next unwritten day: a Friday
        self.assertEqual(days[1], date(2026, 11, 24))  # then the Tuesday
        self.assertEqual(days[-1], date(2027, 1, 28))  # last Thursday of January (Tue-Thu)
        self.assertTrue(all(schedule.allowed_slots(d) for d in days))
        self.assertNotIn(date(2026, 11, 17), days)
        # A day held for a front-page film is never handed to a writer.
        self.assertNotIn(date(2026, 12, 2), days)
        self.assertIn(date(2026, 12, 3), days)
        # Christmas keeps Tuesdays only: 22 and 29 Dec, nothing on 23/24 or 30/31.
        december = [d for d in days if d.month == 12 and d.day >= 22]
        self.assertEqual(december, [date(2026, 12, 22), date(2026, 12, 29)])

    def test_past_days_are_never_written(self) -> None:
        days = author.missing_days(set(), date(2026, 12, 10))
        self.assertTrue(all(d > date(2026, 12, 10) for d in days))

    def test_by_month_keeps_order(self) -> None:
        groups = author.by_month(author.missing_days(set(), date(2026, 11, 8)))
        self.assertEqual(list(groups), [(2026, 11), (2026, 12), (2027, 1)])

    def test_add_months_wraps_the_year(self) -> None:
        self.assertEqual(author.add_months(date(2026, 11, 8), 2), (2027, 1))
        self.assertEqual(author.add_months(date(2027, 12, 1), 1), (2028, 1))


class YearTableTests(unittest.TestCase):
    def test_year_md_parses_every_plan_month(self) -> None:
        rows = author.year_rows(author.YEAR_MD.read_text())
        self.assertIn((2027, 2), rows)
        self.assertIn("BAS", rows[(2027, 2)].theme)
        self.assertIn("28 Feb", rows[(2027, 2)].hooks)
        self.assertEqual(len([k for k in rows if k[0] == 2027]), 11)
        # The fourth column is the Friday website angle; every month has one.
        self.assertIn("Ascot Vale", rows[(2027, 3)].web)
        self.assertTrue(all(row.web for row in rows.values()))

    def test_existing_films_are_named_for_the_first_three_months(self) -> None:
        rows = author.year_rows(author.YEAR_MD.read_text())
        for key in ((2026, 11), (2026, 12), (2027, 1)):
            self.assertIn("(existing)", rows[key].films)
        self.assertNotIn("(existing)", rows[(2027, 2)].films)

    def test_month_outside_the_table_still_briefs(self) -> None:
        brief = author.month_brief(2028, 3, year_text="")
        self.assertEqual(brief.name, "March 2028")
        self.assertIn("docs/YEAR.md", brief.theme)


class BriefTests(unittest.TestCase):
    def test_write_brief_names_the_dates_theme_and_python(self) -> None:
        brief = author.month_brief(2026, 12)
        days = [d for d in schedule.cadence() if d.month == 12 and d.year == 2026]
        text = author.render_brief(
            "write",
            brief,
            days,
            python="/opt/venv/bin/python",
            films_present=["airep_quote_to_invoice_music.mp4", "airep_payment_music.mp4"],
        )
        self.assertIn("December 2026", text)
        self.assertIn("2026-12-22", text)
        self.assertIn("Get paid before the break", text)
        self.assertIn('"/opt/venv/bin/python" build.py', text)
        self.assertIn("first and third Tuesday", text)  # both films exist
        self.assertIn("holiday hours", text)  # the month's website angle
        self.assertIn("GRIPswich Bouldering (gripswich.au", text)  # the sites a post may show
        self.assertNotIn("$web", text)
        self.assertNotIn("$sites", text)
        self.assertNotIn("$dates", text)  # every placeholder filled ($2,500 is a price)

    def test_site_lines_name_only_the_shots_that_exist(self) -> None:
        import shots

        site = shots.Site("x", "X Pty Ltd", "https://x.au", "x.au", "Plumbing", "Simple site")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIn("no screenshots yet", author.site_lines(root, [site]))
            (root / "shots").mkdir()
            (root / "shots" / "x-phone.png").write_bytes(b"png")
            text = author.site_lines(root, [site])
        self.assertIn("X Pty Ltd (x.au; Plumbing; Simple site): shots/x-phone.png", text)
        self.assertNotIn("laptop", text)

    def test_write_brief_falls_back_to_images_when_films_are_missing(self) -> None:
        brief = author.month_brief(2027, 2)
        days = [d for d in schedule.cadence() if (d.year, d.month) == (2027, 2)]
        text = author.render_brief("write", brief, days, python="python3", films_present=[])
        self.assertIn("EVERY Tuesday as a feature image", text)

    def test_film_brief_names_the_month_and_films(self) -> None:
        brief = author.month_brief(2027, 2)
        text = author.render_brief("film", brief, [], python="python3", films_present=[])
        self.assertIn("February 2027", text)
        self.assertIn("three-way match", text)
        self.assertIn("content/2027-02-*-feature-*.yaml", text)


class EnvTests(unittest.TestCase):
    def test_credentials_are_blanked_and_the_api_key_always_is(self) -> None:
        env = author.env_overrides(
            {
                "HOME": "/h",
                "GITHUB_TOKEN": "x",
                "ANTHROPIC_API_KEY": "k",
                "PGPASSWORD": "p",
                "CLAUDECODE": "1",
                "CLAUDE_CODE_MESSAGING_SOCKET": "/run/x",
                "AWS_SECRET_ACCESS_KEY": "a",
                "AWS_ACCESS_KEY_ID": "b",
                "ASTRID_WEBHOOK_URL": "https://example.invalid/webhooks/id",
                "GOOGLE_APPLICATION_CREDENTIALS": "/h/key.json",
            }
        )
        for name in (
            "AWS_SECRET_ACCESS_KEY",
            "AWS_ACCESS_KEY_ID",
            "ASTRID_WEBHOOK_URL",
            "GOOGLE_APPLICATION_CREDENTIALS",
        ):
            self.assertEqual(env[name], "", name)
        self.assertEqual(env["ANTHROPIC_API_KEY"], "")
        self.assertEqual(env["GITHUB_TOKEN"], "")
        self.assertEqual(env["PGPASSWORD"], "")
        self.assertEqual(env["CLAUDECODE"], "")
        self.assertEqual(env["CLAUDE_CODE_MESSAGING_SOCKET"], "")
        self.assertNotIn("HOME", env)
        self.assertEqual(env["DISABLE_AUTOUPDATER"], "1")

    def test_a_month_that_is_not_one_is_a_usage_error(self) -> None:
        import contextlib
        import io

        for bad in ("2027-13", "feb", "2027-2"):
            with self.assertRaises(SystemExit, msg=bad), contextlib.redirect_stderr(io.StringIO()):
                author.main(["write", "--dry-run", "--month", bad])

    def test_api_key_blanked_even_when_absent(self) -> None:
        self.assertEqual(author.env_overrides({})["ANTHROPIC_API_KEY"], "")


class DryRunTests(unittest.TestCase):
    def test_dry_run_prints_briefs_and_starts_nothing(self) -> None:
        import contextlib
        import io

        # Pin the tree to November, as it stood on 2026-11-08, so a month written
        # later does not move the briefs this test expects.
        real = author.posts_mod.load_posts

        def november_only(*args, **kwargs):
            return [p for p in real(*args, **kwargs) if p.date < date(2026, 12, 1)]

        out = io.StringIO()
        with (
            unittest.mock.patch.object(author.posts_mod, "load_posts", november_only),
            contextlib.redirect_stdout(out),
        ):
            code = author.main(
                ["write", "--dry-run", "--today", "2026-11-08", "--python", "python3"]
            )
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("December 2026", text)
        self.assertIn("January 2027", text)
        self.assertIn("# Write the AIREP social posts for December 2026", text)

    def test_today_requires_dry_run(self) -> None:
        with self.assertRaises(SystemExit):
            author.main(["write", "--today", "2026-11-08"])


if __name__ == "__main__":
    unittest.main()


class GuardTests(unittest.TestCase):
    def test_only_content_and_media_may_change(self) -> None:
        bad = author.disallowed_changes(
            [
                "content/2026-12-02-x.yaml",
                "site/images/2026-12-02-x.png",
                "site/video/airep_x_music.mp4",
                "tests/test_push.py",
                "templates/feature.html",
                "site/shots/gripswich-phone.png",  # shots.py's, taken before the session
                "sites.yaml",
                "",
            ]
        )
        self.assertEqual(
            bad,
            [
                "site/shots/gripswich-phone.png",
                "sites.yaml",
                "templates/feature.html",
                "tests/test_push.py",
            ],
        )

    def _session_repo(self, tmp: Path) -> tuple[Path, Path, str, Callable[..., str]]:
        root, wt = tmp / "repo", tmp / "wt"

        def git(*args: str, cwd: Path = wt) -> str:
            return LandTests._git(*args, cwd=cwd)

        root.mkdir()
        git("init", "-q", "-b", "main", cwd=root)
        (root / "templates").mkdir()
        (root / "templates" / "feature.html").write_text("".join(f"{i}\n" for i in range(50)))
        (root / "push.py").write_text("print('push')\n")
        git("add", ".", cwd=root)
        git("commit", "-q", "-m", "init", cwd=root)
        base = git("rev-parse", "HEAD", cwd=root).strip()
        git("worktree", "add", "-q", "-b", "author/write-2027-01", str(wt), "main", cwd=root)
        return root, wt, base, git

    def test_a_moved_file_counts_where_it_left_from(self) -> None:
        # `git show --name-only` names a rename by its new path only, so moving a template
        # into site/images/ passed the guard and deleted it from main.
        with tempfile.TemporaryDirectory() as tmp:
            _root, wt, base, git = self._session_repo(Path(tmp))
            (wt / "site" / "images").mkdir(parents=True)
            git("mv", "templates/feature.html", "site/images/feature.html")
            git("commit", "-q", "-m", "write: tidy")
            report = author.RunReport("write")
            self.assertFalse(author.guard(wt, base, report))
            self.assertIn("templates/feature.html", "\n".join(report.lines))

    def test_a_side_branch_merged_by_the_session_is_checked(self) -> None:
        # The walk skipped merge commits, so code merged in from a side branch went unseen.
        with tempfile.TemporaryDirectory() as tmp:
            _root, wt, base, git = self._session_repo(Path(tmp))
            git("checkout", "-q", "-b", "side")
            (wt / "push.py").write_text("print('changed')\n")
            git("commit", "-q", "-am", "side")
            git("checkout", "-q", "author/write-2027-01")
            git("merge", "-q", "--no-ff", "-m", "write: merge", "side")
            report = author.RunReport("write")
            self.assertFalse(author.guard(wt, base, report))
            self.assertIn("push.py", "\n".join(report.lines))

    def test_main_merged_in_by_catch_up_does_not_count_against_the_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, wt, base, git = self._session_repo(Path(tmp))
            (wt / "content").mkdir()
            (wt / "content" / "2027-01-05-x.yaml").write_text("slug: x\n")
            git("add", "content")
            git("commit", "-q", "-m", "write: January")
            (root / "push.py").write_text("print('fixed on main')\n")
            git("commit", "-q", "-am", "fix: push", cwd=root)
            self.assertEqual(author.session_paths(wt, base), ["content/2027-01-05-x.yaml"])
            git("merge", "-q", "--no-edit", "main")  # catch_up, then the run stops short
            # The resumed run reads base from main again, so the fix is main's, not ours.
            new_base = git("rev-parse", "HEAD", cwd=root).strip()
            report = author.RunReport("write")
            self.assertTrue(author.guard(wt, new_base, report), report.lines)
            self.assertEqual(author.session_paths(wt, new_base), ["content/2027-01-05-x.yaml"])


class ShippedRefreshTests(unittest.TestCase):
    def _post(self, day: date, slot: str) -> object:
        import types

        return types.SimpleNamespace(slug=f"{day.isoformat()}-{slot}", date=day, slot=slot)

    def test_due_in_the_first_week_when_buffer_lacks_it(self) -> None:
        post_list = [
            self._post(date(2026, 12, 17), "shipped"),
            self._post(date(2026, 12, 2), "field_note"),
        ]
        due = author.shipped_refresh_due(date(2026, 12, 6), post_list, {})
        self.assertIsNotNone(due)
        self.assertEqual(due.slug, "2026-12-17-shipped")

    def test_not_due_later_in_the_month_or_once_pushed(self) -> None:
        post_list = [self._post(date(2026, 12, 17), "shipped")]
        self.assertIsNone(author.shipped_refresh_due(date(2026, 12, 13), post_list, {}))
        pushed = {"2026-12-17-shipped": {"linkedin": {}}}
        self.assertIsNone(author.shipped_refresh_due(date(2026, 12, 6), post_list, pushed))

    def test_not_due_when_the_month_has_no_shipped_post(self) -> None:
        self.assertIsNone(author.shipped_refresh_due(date(2027, 1, 3), [], {}))


class RunLockTests(unittest.TestCase):
    """author.py and deploy/run.sh share one lock instead of systemd's Conflicts=."""

    def test_the_lock_is_held_inside_and_released_after(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "run.lock"

            def free() -> bool:
                # flock(1) is what run.sh waits with; -n answers at once.
                return subprocess.run(["flock", "-n", str(path), "true"]).returncode == 0

            with author.hold_run_lock(path):
                self.assertFalse(free())
            self.assertTrue(free())

    def test_the_default_is_the_lock_run_sh_takes(self) -> None:
        with unittest.mock.patch.dict(author.os.environ, {}, clear=False):
            author.os.environ.pop("AIREP_SOCIAL_LOCK", None)
            self.assertEqual(
                author.run_lock_path(), Path.home() / ".local/state/airep-social/run.lock"
            )
        run_sh = (author.ROOT / "deploy" / "run.sh").read_text(encoding="utf-8")
        self.assertIn('"${AIREP_SOCIAL_LOCK:-$HOME/.local/state/airep-social/run.lock}"', run_sh)

    def test_a_dry_run_never_takes_it(self) -> None:
        import contextlib
        import io

        def refuse(*_args, **_kwargs):
            raise AssertionError("a dry run took the run lock")

        with (
            unittest.mock.patch.object(author, "hold_run_lock", refuse),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            author.main(["film", "--dry-run", "--today", "2026-11-08", "--python", "python3"])


class LandTests(unittest.TestCase):
    """land() merges a session's commits; it must never throw away work it did not commit."""

    @staticmethod
    def _git(*args: str, cwd: Path) -> str:
        import subprocess

        env = {
            **author.os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        return subprocess.run(
            ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
        ).stdout

    def _repo(self, tmp: Path) -> tuple[Path, Path, str, str]:
        root, wt, branch = tmp / "repo", tmp / "wt", "author/film-2027-01"

        def git(*args: str, cwd: Path = root) -> str:
            return self._git(*args, cwd=cwd)

        root.mkdir()
        git("init", "-q", "-b", "main")
        (root / "README.md").write_text("x\n")
        git("add", "README.md")
        git("commit", "-q", "-m", "init")
        base = git("rev-parse", "HEAD").strip()
        git("worktree", "add", "-q", "-b", branch, str(wt), "main")
        return root, wt, branch, base

    def test_uncommitted_work_with_no_commits_is_kept_not_removed(self) -> None:
        # A film session that ends "ok" but never commits leaves its mp4s untracked; the
        # empty-branch path force-removed the worktree with them and reported success.
        with tempfile.TemporaryDirectory() as tmp:
            root, wt, branch, base = self._repo(Path(tmp))
            film = wt / "site" / "video" / "airep_x_music.mp4"
            film.parent.mkdir(parents=True)
            film.write_bytes(b"two hours of filming")
            report = author.RunReport("film")
            with (
                unittest.mock.patch.object(author, "ROOT", root),
                unittest.mock.patch("builtins.print"),
            ):
                landed = author.land(wt, branch, base, report)
            self.assertFalse(landed)
            self.assertFalse(report.ok)
            self.assertTrue(film.is_file())

    def test_a_clean_empty_worktree_is_still_tidied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, wt, branch, base = self._repo(Path(tmp))
            report = author.RunReport("write")
            with (
                unittest.mock.patch.object(author, "ROOT", root),
                unittest.mock.patch("builtins.print"),
            ):
                landed = author.land(wt, branch, base, report)
            self.assertTrue(landed)
            self.assertTrue(report.ok)
            self.assertFalse(wt.exists())

    def test_a_push_that_landed_during_the_session_is_merged_then_pushed(self) -> None:
        # A write run takes hours and the swarm lane ships this repo on green meanwhile.
        # The rejected push raised after the merge, leaving local main diverged from
        # origin, so every later Sunday stopped at run.sh's `git pull --ff-only`.
        with tempfile.TemporaryDirectory() as tmp:
            root, wt, branch, base = self._repo(Path(tmp))
            origin, other = Path(tmp) / "origin.git", Path(tmp) / "other"
            self._git("init", "-q", "--bare", "-b", "main", str(origin), cwd=root)
            self._git("remote", "add", "origin", str(origin), cwd=root)
            self._git("push", "-q", "-u", "origin", "main", cwd=root)
            post = wt / "content" / "2027-01-05-x.yaml"
            post.parent.mkdir()
            post.write_text("x\n")
            self._git("add", "content", cwd=wt)
            self._git("commit", "-q", "-m", "write: January", cwd=wt)
            self._git("clone", "-q", str(origin), str(other), cwd=root)
            (other / "fix.py").write_text("x\n")
            self._git("add", "fix.py", cwd=other)
            self._git("commit", "-q", "-m", "fix: from the lane", cwd=other)
            self._git("push", "-q", "origin", "main", cwd=other)
            report = author.RunReport("write")
            with (
                unittest.mock.patch.object(author, "ROOT", root),
                unittest.mock.patch("builtins.print"),
            ):
                landed = author.land(wt, branch, base, report)
            self.assertTrue(landed, report.lines)
            on_origin = self._git("log", "--format=%s", "origin/main", cwd=root)
            self.assertIn("write: January", on_origin)
            self.assertIn("fix: from the lane", on_origin)
            self.assertEqual(
                self._git("rev-parse", "main", cwd=root),
                self._git("rev-parse", "origin/main", cwd=root),
            )
            self.assertFalse(wt.exists())

    def test_a_push_that_landed_while_shots_ran_is_merged_then_pushed(self) -> None:
        # shots.py takes minutes (a film per new site). A lane push meanwhile rejected the
        # shots commit's push: the write run died before writing the month, with local
        # main diverged from origin.
        with tempfile.TemporaryDirectory() as tmp:
            root, _wt, _branch, _base = self._repo(Path(tmp))
            (root / "site" / "video").mkdir(parents=True)
            (root / "site" / "video" / "old.mp4").write_bytes(b"mp4")
            self._git("add", "site", cwd=root)
            self._git("commit", "-q", "-m", "films", cwd=root)
            origin, other = Path(tmp) / "origin.git", Path(tmp) / "other"
            self._git("init", "-q", "--bare", "-b", "main", str(origin), cwd=root)
            self._git("remote", "add", "origin", str(origin), cwd=root)
            self._git("push", "-q", "-u", "origin", "main", cwd=root)
            self._git("clone", "-q", str(origin), str(other), cwd=root)
            fake = Path(tmp) / "fakepy"
            fake.write_text(
                "#!/usr/bin/env bash\n"
                "mkdir -p site/shots && echo png > site/shots/x-phone.png\n"
                f'git -C "{other}" -c user.name=t -c user.email=t@x '
                "commit -q --allow-empty -m race\n"
                f'git -C "{other}" push -q origin main\n'
            )
            fake.chmod(0o755)
            report = author.RunReport("write")
            with (
                unittest.mock.patch.object(author, "ROOT", root),
                unittest.mock.patch("builtins.print"),
            ):
                author.refresh_shots(str(fake), report)
            self.assertTrue(report.ok, report.lines)
            on_origin = self._git("log", "--format=%s", "origin/main", cwd=root)
            self.assertIn("chore(shots)", on_origin)
            self.assertIn("race", on_origin)
            self.assertEqual(
                self._git("rev-parse", "main", cwd=root),
                self._git("rev-parse", "origin/main", cwd=root),
            )


class MainNotifyTests(unittest.TestCase):
    def test_a_failed_pull_is_reported_on_telegram(self) -> None:
        # Nobody reads the journal at 02:00: a pull that fails (main diverged, no network)
        # must still reach Telegram like every other failure of the run.
        import contextlib

        def sh(args: list[str], _cwd: Path) -> str:
            if args[:2] == ["git", "pull"]:
                raise RuntimeError("git pull --ff-only failed: Not possible to fast-forward")
            raise AssertionError(f"unexpected command {args}")

        sent: list[author.RunReport] = []
        with (
            unittest.mock.patch.object(author, "hold_run_lock", contextlib.nullcontext),
            unittest.mock.patch.object(author, "sh", sh),
            unittest.mock.patch.object(author, "notify", sent.append),
            unittest.mock.patch("builtins.print"),
        ):
            code = author.main(["write", "--python", "python3"])
        self.assertEqual(code, 1)
        self.assertEqual(len(sent), 1)
        self.assertFalse(sent[0].ok)
        self.assertIn("fast-forward", "\n".join(sent[0].lines))

    def test_an_invalid_post_on_main_is_reported_on_telegram(self) -> None:
        # A ContentError is a ValueError, not the RuntimeError main() caught: a bad file
        # on main crashed the monthly run with a journal traceback and no Telegram.
        import contextlib

        def load_posts(*_args: object) -> list:
            raise author.posts_mod.ContentError("2027-01-05-x.yaml: not valid YAML")

        sent: list[author.RunReport] = []
        with (
            unittest.mock.patch.object(author, "hold_run_lock", contextlib.nullcontext),
            unittest.mock.patch.object(author, "sh", lambda *_a: ""),
            unittest.mock.patch.object(author.posts_mod, "load_posts", load_posts),
            unittest.mock.patch.object(author, "notify", sent.append),
            unittest.mock.patch("builtins.print"),
        ):
            code = author.main(["write", "--python", "python3"])
        self.assertEqual(code, 1)
        self.assertEqual(len(sent), 1)
        self.assertIn("not valid YAML", "\n".join(sent[0].lines))


class ResumeTests(unittest.TestCase):
    def test_a_resumed_month_with_a_half_written_post_reruns_the_writer(self) -> None:
        # Resuming exists for an attempt cut short (out of turns, a reboot), which is when
        # a post is likeliest to be half-written. Reading it crashed the resume before the
        # writer could finish the month, so every later run stopped at the same file.
        with tempfile.TemporaryDirectory() as tmp:
            wt = Path(tmp)
            (wt / "CLAUDE.md").write_text("rules\n")
            (wt / "content").mkdir()
            (wt / "content" / "2027-01-05-half.yaml").write_text("linkedin: Fix: this\n")
            real = author.posts_mod.load_posts
            sessions: list[str] = []

            def load_posts(content_dir: Path | None = None) -> list:
                return [] if content_dir is None else real(content_dir)

            def run_session(_prompt: str, _cwd: Path, *, phase: str, **_kw: str):
                sessions.append(phase)
                return author.SessionResult(False, reason="out of turns")

            report = author.RunReport("write")
            with (
                unittest.mock.patch.object(author.posts_mod, "load_posts", load_posts),
                unittest.mock.patch.object(author, "refresh_shots", lambda *_a: None),
                unittest.mock.patch.object(author, "sh", lambda *_a: "base\n"),
                unittest.mock.patch.object(
                    author, "worktree_for", lambda *_a: (wt, "author/write-2027-01", True)
                ),
                unittest.mock.patch.object(author, "run_session", run_session),
                unittest.mock.patch("builtins.print"),
            ):
                author.phase_write(
                    date(2026, 11, 12), "python3", report, dry_run=False, only="2027-01"
                )
            self.assertEqual(sessions, ["write"])
            self.assertFalse(report.ok)

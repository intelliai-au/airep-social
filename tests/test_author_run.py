"""author.py's whole run in a throwaway repo: a stand-in session, the real git and checks.

The sessions themselves cost plan allowance, so nothing here starts one. What is tested is
what decides whether a session's work reaches main, and what the session is allowed.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import author

# March 2027 is on the ordinary grid: 4 Mar is a Thursday, 5 Mar a Friday.
DAYS = [date(2027, 3, 4), date(2027, 3, 5)]
TODAY = date(2027, 1, 10)


def _post(day: date, slot: str) -> str:
    return (
        f"date: {day}\nslot: {slot}\nimage: images/{day}-x.png\n"
        "linkedin: |\n  One.\n  https://intelliai.au\n"
        "facebook: |\n  One.\n  https://intelliai.au\n"
    )


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


class WriteRunTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        (self.root / "CLAUDE.md").write_text("rules\n")
        (self.root / "content").mkdir()
        (self.root / "content" / ".keep").write_text("")
        _git(self.root, "init", "-q", "-b", "main")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-q", "-m", "init")
        _git(self.root, "clone", "-q", "--bare", ".", str(self.tmp / "origin.git"))
        _git(self.root, "remote", "add", "origin", str(self.tmp / "origin.git"))
        self.sessions: list[str] = []
        self.write = {DAYS[0]: "pain", DAYS[1]: "website"}
        self.extra: dict[str, str] = {}
        self.wt = self.tmp / "state" / "worktrees" / "write-2027-03"
        # A python that logs its arguments and fails when they contain $FAIL_ON's text.
        self.log = self.tmp / "python.log"
        self.python = self.tmp / "python"
        self._python_failing_on("nothing")

    def _python_failing_on(self, text: str) -> None:
        self.python.write_text(
            f'#!/bin/sh\necho "$*" >> "{self.log}"\n'
            f'case "$*" in *"{text}"*) echo broken; exit 1;; esac\n'
        )
        self.python.chmod(0o755)

    def _session(self, _prompt: str, cwd: Path, *, phase: str, **_kw: str):
        self.sessions.append(phase)
        if phase == "write":
            for day, slot in self.write.items():
                (cwd / "content" / f"{day}-x.yaml").write_text(_post(day, slot))
            for name, body in self.extra.items():
                (cwd / name).write_text(body)
            _git(cwd, "add", ".")
            _git(cwd, "commit", "-q", "-m", "write: March")
        return author.SessionResult(True, text="done", turns=3)

    def _run(self) -> author.RunReport:
        report = author.RunReport("write")
        real = author.posts_mod.load_posts
        with (
            mock.patch.object(author, "ROOT", self.root),
            mock.patch.object(author, "STATE_DIR", self.tmp / "state"),
            mock.patch.object(author, "missing_days", lambda *_a: DAYS),
            mock.patch.object(author, "refresh_shots", lambda *_a: None),
            mock.patch.object(author, "run_session", self._session),
            mock.patch.object(
                author.posts_mod, "load_posts", lambda d=self.root / "content": real(d)
            ),
            mock.patch("builtins.print"),
        ):
            author.phase_write(TODAY, str(self.python), report, dry_run=False, only=None)
        return report

    def _on_origin(self) -> list[str]:
        return _git(self.root, "ls-tree", "-r", "--name-only", "origin/main").split()

    def _assert_held_back(self, report: author.RunReport, reason: str) -> None:
        self.assertFalse(report.ok)
        self.assertIn(reason, "\n".join(report.lines))
        self.assertTrue(self.wt.is_dir(), "the work must be kept for a person to look at")
        self.assertEqual(_git(self.root, "log", "--format=%s").split("\n")[0], "init")

    def test_a_good_month_is_reviewed_checked_merged_and_pushed(self) -> None:
        report = self._run()
        self.assertTrue(report.ok, report.lines)
        self.assertEqual(self.sessions, ["write", "review"])
        self.assertIn("content/2027-03-05-x.yaml", self._on_origin())
        self.assertFalse(self.wt.exists())
        calls = self.log.read_text().splitlines()
        self.assertEqual(calls[-3:], ["-m ruff check .", "-m unittest", "build.py"])
        self.assertIn("build.py --force --only 2027-03-04-x", calls)

    def test_a_failed_check_merges_nothing(self) -> None:
        self._python_failing_on("-m unittest")
        self._assert_held_back(self._run(), "tests failed:\nbroken")

    def test_a_missing_day_merges_nothing(self) -> None:
        del self.write[DAYS[1]]
        self._assert_held_back(self._run(), "no post for 2027-03-05")

    def test_a_session_that_strayed_merges_nothing(self) -> None:
        self.extra["push.py"] = "print('mine now')\n"
        self._assert_held_back(self._run(), "outside content/ and site/: push.py")
        self.assertNotIn("-m ruff check .", self.log.read_text())  # its code never runs

    def test_the_next_run_resumes_the_kept_worktree_without_paying_again(self) -> None:
        self._python_failing_on("-m ruff")
        self.assertFalse(self._run().ok)
        _git(self.wt, "commit", "-q", "--allow-empty", "-m", "review: March")
        self._python_failing_on("nothing")
        self.sessions.clear()
        report = self._run()
        self.assertTrue(report.ok, report.lines)
        self.assertEqual(self.sessions, [])
        self.assertIn("content/2027-03-05-x.yaml", self._on_origin())


class SessionOptionsTests(unittest.TestCase):
    """_run_session against a stand-in Agent SDK."""

    def _run(self, phase: str, messages, timeout: float = 5):
        seen = {}

        async def query(*, prompt, options):
            seen.update(prompt=prompt, **vars(options))
            async for message in messages():
                yield message

        sdk = types.SimpleNamespace(ClaudeAgentOptions=types.SimpleNamespace, query=query)
        with (
            mock.patch.dict(sys.modules, {"claude_agent_sdk": sdk}),
            mock.patch.dict(author.os.environ, {"ANTHROPIC_API_KEY": "k", "GITHUB_TOKEN": "t"}),
            mock.patch.dict(author.TIMEOUT_S, {phase: timeout}),
        ):
            result = author.run_session("go", Path("/tmp"), phase=phase, system_append="rules")
        return result, seen

    @staticmethod
    async def _good():
        yield types.SimpleNamespace()  # any other message is passed over
        yield type("ResultMessage", (), {"num_turns": 4, "result": "done", "is_error": False})()

    def test_a_writer_has_no_network_no_keys_and_no_questions(self) -> None:
        result, options = self._run("write", self._good)
        self.assertEqual((result.ok, result.turns, result.text), (True, 4, "done"))
        self.assertEqual(options["env"]["ANTHROPIC_API_KEY"], "")  # else it bills the API
        self.assertEqual(options["env"]["GITHUB_TOKEN"], "")
        self.assertTrue(options["sandbox"]["enabled"])
        self.assertFalse(options["sandbox"]["allowUnsandboxedCommands"])
        self.assertEqual(options["sandbox"]["network"], {"deniedDomains": ["*"]})
        self.assertIn("WebFetch", options["disallowed_tools"])
        self.assertEqual(options["permission_mode"], "dontAsk")
        self.assertEqual(options["max_turns"], author.MAX_TURNS["write"])

    def test_only_the_film_run_is_unsandboxed(self) -> None:
        self.assertEqual(self._run("film", self._good)[1]["sandbox"], {"enabled": False})
        self.assertTrue(self._run("review", self._good)[1]["sandbox"]["enabled"])

    def test_an_error_a_crash_a_hang_and_silence_are_all_failures(self) -> None:
        async def errored():
            yield type("ResultMessage", (), {"is_error": True, "subtype": "error_max_turns"})()

        async def crashed():
            raise RuntimeError("CLI died")
            yield

        async def hung():
            await asyncio.sleep(60)
            yield

        async def silent():
            return
            yield

        for messages, reason in (
            (errored, "error_max_turns"),
            (crashed, "CLI died"),
            (hung, "exceeded"),
            (silent, ""),
        ):
            result, _ = self._run("write", messages, timeout=0.05)
            self.assertFalse(result.ok, messages.__name__)
            self.assertIn(reason, result.reason)


if __name__ == "__main__":
    unittest.main()

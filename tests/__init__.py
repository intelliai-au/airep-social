"""What every test runs under: no network, a git that ignores the machine's own settings,
and one switch that turns a skip into a failure."""

from __future__ import annotations

import os
import socket
import unittest


class NetworkAccessInTests(BaseException):
    """A test tried to reach the network. BaseException, so no `except Exception` hides it."""


def _refuse(_sock: socket.socket, address: object) -> None:
    raise NetworkAccessInTests(f"a test tried to connect to {address!r}: stub the call")


# Buffer and Telegram are real services: a test that forgets to stub one must fail, not
# post. Loopback is refused too, since a proxy there leads out. Subprocesses are not
# covered; the ones the tests start (git, bash, mpv, Chromium) work on local files.
socket.socket.connect = _refuse  # type: ignore[method-assign]
socket.socket.connect_ex = _refuse  # type: ignore[method-assign]

# The throwaway repos must behave the same on every machine: no signing key, hooks or
# default branch from the person's git config. A GIT_DIR left by a hook that runs the
# suite would point these gits at the real repo.
for _name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
    os.environ.pop(_name, None)
os.environ.update(
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_CONFIG_NOSYSTEM="1",
    GIT_AUTHOR_NAME="t",
    GIT_AUTHOR_EMAIL="t@example.com",
    GIT_COMMITTER_NAME="t",
    GIT_COMMITTER_EMAIL="t@example.com",
)


def skip(test: unittest.TestCase, reason: str) -> None:
    """Skip *test* for a missing tool, or fail it where CI promises to have every tool."""
    if os.environ.get("AIREP_SOCIAL_NO_SKIPS"):
        test.fail(f"{reason}, and AIREP_SOCIAL_NO_SKIPS is set")
    test.skipTest(reason)

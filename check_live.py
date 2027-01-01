"""Is the live side healthy? Reads public pages and the state file; changes nothing.

    check_live.py --pages             # GitHub Pages serves every coming post's asset
    check_live.py --pages --wait 600  # the same, giving a fresh push time to deploy
    check_live.py --queue             # last Sunday's run scheduled all it should have

CI runs --pages after every push to main and both every Monday morning. It needs no
secrets, and it runs away from the home box on purpose: when the box is off or its
Telegram webhook is broken, the Sunday job cannot report its own silence.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

import posts as posts_mod
import push
import schedule
import state as state_mod

POLL_SECONDS = 20
# deploy/airep-social.timer (tests/test_check_live.py keeps the two in step).
RUN_WEEKDAY, RUN_HOUR = 6, 18


def last_run(now: datetime) -> datetime:
    """The latest Sunday 18:00 AEST at or before *now*."""
    local = now.astimezone(schedule.AEST)
    run = local.replace(hour=RUN_HOUR, minute=0, second=0, microsecond=0)
    run -= timedelta(days=(local.weekday() - RUN_WEEKDAY) % 7)
    return run if run <= local else run - timedelta(weeks=1)


def queue_problems(
    post_list: list[posts_mod.Post], pushed: dict[str, dict[str, dict[str, str]]], now: datetime
) -> list[str]:
    """What last Sunday's run should have scheduled and state/pushed.json does not hold.

    The run's own plan, replayed for the moment it started against the state it left: a
    clean run leaves nothing to plan. The queue cap is counted the same way, so a post
    held back by it is not a problem.
    """
    missed = schedule.plan(post_list, last_run(now), pushed)
    return [f"{p.slug} is not scheduled on {p.channel} (due {p.due_at:%a %d %b})" for p in missed]


def page_problem(url: str, path: Path) -> str | None:
    """Why Buffer could not use *url*, or None when Pages serves the same file as *path*."""
    kind = "video/mp4" if path.suffix == ".mp4" else "image/"
    try:
        # identity: a compressed reply would carry the compressed length.
        response = requests.head(
            url, allow_redirects=True, timeout=20, headers={"Accept-Encoding": "identity"}
        )
    except requests.RequestException as exc:
        return f"{url}: {type(exc).__name__}"
    if response.status_code != 200:
        return f"{url}: HTTP {response.status_code}"
    if not response.headers.get("Content-Type", "").startswith(kind):
        return f"{url}: served as {response.headers.get('Content-Type')!r}, not {kind}"
    served, local = response.headers.get("Content-Length"), path.stat().st_size
    if served != str(local):
        return f"{url}: {served} bytes served, {local} in the repo (an old copy?)"
    return None


def page_problems(
    post_list: list[posts_mod.Post],
    today: date,
    *,
    wait: float = 0,
    base: str = push.DEFAULT_PAGES_BASE_URL,
    site_dir: Path = posts_mod.SITE_DIR,
    sleep: Callable[[float], None] = time.sleep,
) -> list[str]:
    """Problems with the assets of every post dated *today* or later, retried for *wait* s."""
    pending: dict[str, Path] = {}
    for post in post_list:
        path = site_dir / post.asset
        # A picture not rendered yet is normal (build.py does it on Sunday). A missing
        # film is not, but tests/test_content.py already fails on that.
        if post.date >= today and path.is_file():
            pending[push.asset_url(base, post)] = path
    while True:
        problems = {url: page_problem(url, path) for url, path in pending.items()}
        pending = {url: path for url, path in pending.items() if problems[url]}
        if not pending or wait <= 0:
            return [str(problems[url]) for url in pending]
        sleep(min(POLL_SECONDS, wait))
        wait -= POLL_SECONDS


def main(argv: list[str] | None = None) -> int:
    """CLI entry; 1 when anything is wrong."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pages", action="store_true", help="check the assets on GitHub Pages")
    parser.add_argument("--queue", action="store_true", help="check what last Sunday scheduled")
    parser.add_argument("--wait", type=float, default=0, metavar="SECONDS", help="retry --pages")
    args = parser.parse_args(argv)
    if not (args.pages or args.queue):
        parser.error("say what to check: --pages, --queue or both")

    now = datetime.now(schedule.AEST)
    post_list = posts_mod.load_posts()
    problems: list[str] = []
    if args.queue:
        problems += queue_problems(post_list, state_mod.load_state(), now)
    if args.pages:
        problems += page_problems(post_list, now.date(), wait=args.wait)
    for problem in problems:
        print(f"PROBLEM  {problem}")
    print(f"{len(problems)} problem(s)" if problems else "live side healthy")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

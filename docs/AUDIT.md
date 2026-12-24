# Audit: airep-social, 24 Dec 2026

A security and code review of the whole repo (the eight Python modules, `deploy/`, the
templates, the tests and the docs). What mattered was fixed in the same pull request as
this file; the list below is what was left alone, and why. Nothing here is urgent.

## What was checked and found clean

- **No secret is in the tree or in the history.** All 76 commits on `main` were searched
  for API keys, tokens, private keys, webhook URLs and filled-in env lines. The only hits
  are the tests' one-letter placeholders. `.gitignore` keeps `env` and `.env` out.
- **The Buffer key never reaches a log.** `buffer_api.py` sends it in a header only, and
  no error message or return value carries it.
- **Subprocesses take argument lists, never a shell string**, and YAML is read with
  `safe_load` everywhere.
- **The env file's mode is enforced** (`push.load_env` refuses anything but 600).

## Fixed in the pull request (for the record)

- A content file's `template:` and `fields.shot` could name a file outside `templates/`
  and `site/shots/`. `build.py` runs outside the writing session's sandbox, so
  `shot: ../../.config/airep-social/env` had it read the env file. Both are now held to
  the rule `image:` and `video:` already had.
- Field values were escaped without their quotes, though some placeholders sit inside an
  HTML attribute.
- A failed Telegram webhook raised an error that names the webhook's URL into the
  journal. It is now one line with the kind of failure only.
- `state/pushed.json` was written in place after every post; a run killed mid-write left
  a truncated file. It is now written beside the file and swapped in.
- `author.py` now also blanks `*ACCESS_KEY*`, `*PRIVATE_KEY*`, `*CREDENTIAL*` and
  `*WEBHOOK*` variables in the child session's environment.
- Two tests failed for anybody but the home box's user; `--month` with a bad value and
  `--channels` / `--sent` during a Buffer outage ended in a traceback.
- The "plan is stopped" openings of `CLAUDE.md` and `README.md` were out of date.

## Left alone: security

1. **An authoring session can read files outside its worktree.** The Read tool is not
   confined to the worktree, and the film run is unsandboxed by design. The guards today
   are the no-network sandbox (write and review), the brief, and `author.guard`, which
   refuses a merge that touches anything but `content/` and `site/`. A deny rule for
   `~/.config/airep-social/` in the session options would close it. Not changed here
   because it cannot be tested without the box's Claude Code login.
2. **`ASTRID_WEBHOOK_SECRET` is optional.** Without it, anyone who learns the webhook URL
   can post to Telegram as this job. Worth setting if it is empty on the box.
3. **A Buffer HTTP error carries up to 500 characters of Buffer's reply** into the
   Telegram alert and the journal. Buffer does not echo the key, so this is tidiness.
4. **The repo is public on purpose** (README), so everything in it is public: the units'
   home path, the Buffer post ids in `state/`, the held posts, and the closing comment of
   `sites.yaml`, which names businesses that were pitched and have not said yes. The rule
   in `CLAUDE.md` is that such a business is never named. Rewording that comment is
   Keiran's call; the names stay in the history either way.

## Left alone: code quality

5. **No CI.** `ruff check .` and the tests run only by hand and inside an authoring run.
   The tests need only `pyyaml` and `requests` and now pass on any machine, so a small
   workflow on the home-box runners would do it.
6. **`requirements.txt` gives lower bounds only, and ruff is not in it.** The sibling
   repos pin ruff (0.16.x) so a new release cannot turn the lint red by itself.
7. **`push.main` is about 170 lines.** The live loop could be its own function. Left as
   it is because the Sunday job is live and the change would be pure reshuffling.
8. **A `state/pushed.json` that does not parse ends the Sunday run with a traceback and no
   Telegram message.** Much less likely now that the save is atomic.
9. **`author.phase_shipped` ignores `build.py`'s exit code** when it re-renders the post.
   `checks()` runs the build again straight after and reports a failure, so nothing is
   missed; it is only read twice.
10. **`telegram_text` cuts the message at 3,500 characters**, which on a very long alert
    list could drop the closing veto line.
11. **`shots._settle` waits fixed times** (150 ms a screen, then a second). It has been
    enough for the three sites; a slower site would need a longer wait.
12. **`site/video/` holds about 120 MB of films in git**, and every re-film adds more.
    `shots.py` already films only what is missing for this reason.
13. **The units have no systemd sandboxing** (`ProtectSystem=`, `PrivateTmp=` and so on).
    They are user units that need the home folder, git and the network, so little applies.

## Already tracked in OUTSTANDING.md (not repeated here)

A Buffer timeout after it accepted a post creates the post twice; renaming a pushed post
posts it again; the briefs under `deploy/briefs/` still read as AIREP posts; the "Not
yet" site in `sites.yaml` went live on 3 Dec and can be added once it is listed on
intelliai.au/work/.

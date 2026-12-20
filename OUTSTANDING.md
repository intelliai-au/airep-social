# Outstanding work: airep-social

Written 21 Dec 2026 at the end of a Claude Code session, to carry on in a new one. Run
`git log --oneline -10` first, since anything below may have been done since.

## 1. Six held "how it works" films are waiting for Keiran's yes (time-sensitive)

Each film's post is in `content/held/`. `push.py` and `author.py` read only `content/*.yaml`,
so none of the six can reach Buffer yet. Keiran reviews them in the gallery
(https://claude.ai/artifact/Sapk4RWoEAFZV7zLXD5My1, private to him). Nothing moves out of
`content/held/` until he says yes to that film.

**To approve one:**
1. `git mv content/held/<file> content/`.
2. Commit and push to `main`.

The Sunday 18:00 AEST run (`deploy/run.sh`) does `git pull` first. It schedules what falls in
the next 14 days, oldest first, and stops at 6 queued posts per channel. Push the file before
the first Sunday run whose window reaches the post's date, because later runs can already be
full.

| Held file | State | Approve and push before |
|---|---|---|
| `2026-12-08-website-enquiry-film.yaml` | **Its date has passed.** Give it a new date in both the file name and `date:`. Every free Tuesday up to 25 Feb is taken by another held film. Open weekdays: Fri 8, Mon 11, Fri 15, Fri 22, Fri 29 Jan; Fri 5, Fri 12, Fri 19 Feb. Or hold it for the next quarter. | the run 14 days before its new date |
| `2027-01-05-website-facebook-film.yaml` | Ready | **Sun 27 Dec 18:00** |
| `2027-01-19-website-move-film.yaml` | Ready | Sun 10 Jan 18:00 |
| `2027-02-02-website-change-film.yaml` | Ready. Keiran chose to keep 2 Feb, the day before the demo film. | Sun 24 Jan 18:00 |
| `2027-02-16-website-two-weeks-film.yaml` | Ready | Sun 7 Feb 18:00 |
| `2027-03-05-website-month-film.yaml` | Comes after the content runs out (section 3), so it goes with the next quarter | n/a |

**Keiran decided on 27 Nov:**
- Keep the change film on 2 Feb.
- Keep the films' small invented details.
- Keep the move film's "without losing an order". The film says the old shop keeps selling
  until the switch.

**Optional touch-up to the Facebook film.** airep 674e8d65 rewrote the public copy, so the
film's form no longer matches the live form exactly:
- The field labels and the button still match.
- The film's heading says "Get your free demo" / "A live demo in 48 hours. No payment, no
  sign-up."
- The live form now says "Get a free live demo of your website in 48 hours." / "No payment,
  no sign-up, no strings attached. Tell us where to send it and we build it for your
  business." (`airep/templates/pages/websites.html`, `#demo-h`).

To bring it in line:
1. Edit `../tools/website-film-facebook/film.html` (around lines 297–298).
2. Run `film.py check all`, then `film.py render all`, from that folder with
   `"../../nova/Nova/venv/bin/python"`. That box has no ffmpeg; mpv encodes.
3. Copy `out/website-film-facebook-{4x5,9x16}.mp4` to `site/video/website_film_facebook_{4x5,9x16}.mp4`.
4. Rebuild the gallery (below).

No other film shows the old heading.

**Prices drawn into the films:** "$2,500 + GST once" and "$120 + GST a month". Both are still
right. The site has since added a $1,000 + GST simple site (airep a968397c). The films don't
mention it, which is fine unless Keiran wants it in.

**Rebuilding the gallery after any film or caption change:**
1. From `../tools/social-gallery`, run `"../../nova/Nova/venv/bin/python" held.py <out_dir>`.
2. Republish `<out_dir>` (`index.html`, `media/…`, `video/…`) to the same artifact
   (slug `Sapk4RWoEAFZV7zLXD5My1`) so the link stays the same.

## 2. Instagram is not on Buffer

**Why it was never set up:** Buffer can only post automatically to a *professional* Instagram
account (Business or Creator). A personal account just gets a reminder to post by hand. There's
no record of an Intelli AI Instagram account at all. Instagram was flagged as a manual connect in
May 2026 and never done.

**Keiran's steps** (in the apps; Claude can't do these):
1. Create the account, or switch it to professional: Settings → Account type and tools →
   Switch to professional account. It's free.
2. Link it to the Intelli AI Facebook Page.
3. Connect it in Buffer → Channels as a full-control admin. Buffer's free plan allows 3
   channels, so it fits.
4. Set the Instagram bio link to https://intelliai.au/.

Buffer's guide: https://support.buffer.com/article/568-connecting-your-instagram-business-or-creator-account-to-buffer

**The code changes, once it's connected.** Right now only LinkedIn and Facebook are wired up:
- `schedule.py:15`: add `"instagram"` to `CHANNELS`.
- `push.py`: add `BUFFER_INSTAGRAM_CHANNEL_ID` to the required env list (~line 30), the
  `--sent` ids (~line 234) and `channel_ids` (~line 292).
- `env.example`: add `BUFFER_INSTAGRAM_CHANNEL_ID=`. The real value goes only in
  `~/.config/airep-social/env`, never in the tree. `push.py --channels` lists the id.
- `posts.py`: add an `instagram` caption field with its own rules:
  - Caption links aren't clickable on Instagram, so the caption says the link is in the bio.
  - Hashtags are allowed there.
  - Decide what happens to posts with no Instagram caption: skip them, or fall back to the
    Facebook text minus the link.
- Instagram posts need a picture or video. The feed takes the 4:5 cuts; Reels take 9:16.
- Run `python -m unittest` (currently 111 tests), then a dry run with `push.py`.
  **Never run `push.py --live` by hand.** The timer does that.

## 3. The content runs out on 25 Feb 2027

The last post is `content/2027-02-25-website-free-demo.yaml`. Before then, either write the
next quarter of website posts, or turn the author timers back on with a website-voice prompt.
Both `airep-social-author@write.timer` and `airep-social-author@film.timer` are off, and their
prompts still read as AIREP posts. `push.py` warns as the end gets close. The held month film
(dated 5 Mar) belongs in that next quarter.

## 4. Formats suggested for the next quarter (27 Nov sales research)

A research session on 27 Nov 2026 looked at what content helps sell website builds. Its
notes are kept outside this repo. Nothing in it is approved: check with Keiran before
writing any of these. It feeds section 3.

- **One job, twenty seconds.** A single task on a built demo site, with captions: booking
  a table, joining a gym and paying, asking a tradie for a quote.
- **A local owner asked.** One real question as the caption and a straight answer,
  including when the answer is no.
- **The 48-hour build.** A 30 to 45 second screen time-lapse of a demo being built for an
  invented business, with a clock in the corner.
- **Launch-day handover.** Twenty seconds of a new site on its owner's phone, with their OK.
- It advised no more than two company posts a week. The schedule to 25 Feb already runs at
  one to three a week, so there is nothing to cut.
- Any piece to camera is Keiran's to make himself. "Company voice only" still holds here.

## Rules for this repo

The full rules are in `CLAUDE.md`. The ones that matter most here:
- Company voice only.
- Captions: at most 3 lines plus 1 link line. https://intelliai.au/ appears exactly once,
  never `/websites/`.
- No `#` in captions. LinkedIn tags go in `hashtags:`.
- Every price says "+ GST".
- Never name Wix; say "website builder".
- No invented testimonials or figures.

## 5. Also worth knowing (added 21 Dec 2026)

**Timers and where things run.**
- The Sunday push timer is on. It last ran on Sun 20 Dec and runs next on Sun 27 Dec at 18:00 AEST.
- Both author timers (`airep-social-author@write` and `@film`) are off.
- The whole chain runs on the Linux box only: the env file, the systemd user units and everything under
  `../tools/` (the film rigs and the social gallery). The units are mirrored in linux-setup.
- From any other machine, the only way to change what gets posted is to push to `main`. The box pulls before
  every Sunday run.

**When the next quarter has to land.** Each Sunday run queues the next 14 days.
- Posts dated from 26 Feb onward must be on `main` before the Sun 21 Feb 2027 run, which is the first run whose
  window reaches them.
- Aim for about 7 Feb, so there's time to review them.
- If the author timers come back instead of hand-written posts:
  - `deploy/briefs/write.md` and `deploy/briefs/film.md` need website-voice prompts first;
  - `docs/YEAR.md` and `docs/WEBSITES.md` need the new months.

**Rules the sections above leave out.**
- Never run `push.py --live` from any session. Only the timer does that.
- Showcase only sites that are listed on intelliai.au/work/, and never a pitch demo. A client site can be
  featured once it is listed there.
- One is close: the client site the "Not yet" comment in `sites.yaml` (about line 68) waits for went live on
  3 Dec. Add it to `sites.yaml` once it appears on intelliai.au/work/ (an open item in airep's OUTSTANDING.md).
  The 27 Jan review post (`content/2027-01-27-*.yaml`, comment near line 13) has no shot for the same reason,
  so it can get one then. [sites.yaml] [airep `core/views/public.py` comments, 21 Dec]

**Known gaps in `push.py`.** These are low priority and still unfixed.
- If Buffer times out after accepting a post, the next Sunday creates it again. Nothing dedupes by source,
  channel and due time.
- State is keyed by file name, so renaming a post that has already been pushed posts it again. Re-dating the
  held enquiry film is safe, because it was never pushed.
- If `main` diverges, `run.sh`'s fast-forward-only pull fails and it sends an alert. Nothing is scheduled until
  someone rebases.

## From the memory-notes check (21 Dec)

- **`CLAUDE.md`'s opening paragraph is out of date**: it says the plan is stopped with timers disabled. Keiran restarted it on 18 Nov and the Sunday timer is on (section 5). It also says the AIREP grid resumes after 26 Feb, as does `docs/YEAR.md`; what runs after 25 Feb is Keiran's call (section 3), so fix both once he decides.
- **Facebook's authorisation lapsed once (May 2026)** and only Keiran can reconnect it in Buffer; `push.py --alert` reports a disconnected page. A post is vetoed with Astrid's Telegram Skip card or by deleting it from Buffer's queue before it goes out.

## Added when the 21 Dec sessions were wrapped up

From the data audit. Only what the sections above don't have; not re-checked since.

- **`README.md` is out of date too.** Its "Install" section says the same as `CLAUDE.md`'s opening: the timers were disabled on 16 Nov and the Buffer queue was emptied. In fact `airep-social.timer` is enabled, and `state/` has a commit for every Sunday push from 22 Nov to 20 Dec. Only the two author timers are off. Update it together with `CLAUDE.md`. [README "Install"; `git log -- state/`]
- **Where the old grid comes back (goes with section 3).** After 26 Feb the old slot grid comes back unless the window is extended (`schedule.WEBSITE_LED_SLOTS`).

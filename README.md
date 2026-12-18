# Bondistry Shorts autopilot: training around a demanding job

Read CHANNEL.md first: it explains the niche, the 14-day series and the channel setup.

One command makes one finished Short: hook-first script (30 niche scripts included: a 14-day series, follow-along workouts, relatable scenarios) -> free AI voice -> stock footage cuts -> animated
karaoke captions + hook card -> upload to YouTube with title, description, hashtags and a first comment.

## One-time setup (about 30 minutes)

1. Install: Python 3.10+, ffmpeg, then `pip install -r requirements.txt`
2. Free Pexels API key (pexels.com/api) -> `export PEXELS_API_KEY=...` (without it you get plain gradient backgrounds)
3. Optional: free Gemini key (aistudio.google.com) -> `export GEMINI_API_KEY=...` to auto-write new scripts when the bank of 30 runs out
4. Optional: drop royalty-free tracks (YouTube Audio Library) into `music/`; one is mixed in quietly under the voice
5. YouTube API: Google Cloud Console -> new project -> enable "YouTube Data API v3" -> OAuth consent screen
   (External, add yourself as a test user) -> Credentials -> OAuth client ID -> "Desktop app" -> download as
   `client_secret.json` into this folder. Then run `python upload.py --auth` and sign in with the Bondistry account.

## Daily use

    python run.py --no-upload      # build one video into out/ and watch it first (do this 3-5 times)
    python run.py                  # build + publish the next script
    python run.py --publish-at 2026-12-19T14:00:00Z   # schedule it

## Fully automatic (free): GitHub Actions, twice a day

(See AUTOPILOT section at the bottom for what the loop decides on its own.)

Push this folder to a private GitHub repo. Add repo secrets: `PEXELS_API_KEY`, `GEMINI_API_KEY` (**required for long-run
autopilot**, see below), `YT_TOKEN_JSON` (contents of `token.json` after step 5) and `YT_CLIENT_SECRET_JSON` (contents of
`client_secret.json`). `daily.yml` publishes at 2pm and 7pm Eastern; `weekly-report.yml` opens your report every Sunday.
If you created `token.json` earlier, delete it and run `python upload.py --auth` again: analytics needs a new permission.

## Things you must know

- **Unverified API projects upload as private.** Google locks videos uploaded through the API to private for
  projects that have not passed its API compliance audit. If your uploads show as private, either submit the audit
  form (search "YouTube API Services audit"), or run with `--no-upload` and schedule the files from `out/` in
  YouTube Studio (it takes about a minute per video).
- **Upload quota:** each upload costs about 1,600 of the default 10,000 daily units, so up to ~6 per day.
- **Monetization is the hard part.** You can only earn once you join the YouTube Partner Program (thresholds change,
  check Studio > Earn; Shorts-based eligibility has needed a large number of public Shorts views). YouTube also
  refuses to pay channels that post mass-produced, template-like content with little variation. This pipeline is a
  template, so to stay eligible: keep the formats varied (the bank rotates 5 formats), add your own stories and
  opinions to `scripts_bank.json`, mix in clips of your own training, and rotate voices (already done). Do not
  post 5+ near-identical videos a day.
- Footage from Pexels is free to use commercially without credit. Use only music you have the right to use.
- Nothing here has been tested against live Pexels, Edge TTS or YouTube (this sandbox had no access); the render
  stage was tested end to end offline.

## Growing it

- Post 1-2 per day at a steady time, check Studio > Analytics > "Viewed vs swiped away" per video.
- Double down on formats whose retention is best; edit `scripts_bank.json` accordingly (the `format` field).
- Write new hooks in the first 2 seconds; they decide almost everything.

## AUTOPILOT: what the loop does on its own

Every run (2pm and 7pm Eastern):
1. **Learns.** Pulls views, likes, comments, shares, % watched and subscribers gained for every video it posted
   (`growth.py`), scores each format (series / workout / scenario / myth / trick) and updates `strategy.json`.
   With few videos it stays cautious (weights shrink toward equal), then leans harder as data builds. Weights are
   capped between 0.4x and 2.5x so no format ever disappears.
2. **Decides.** Morning slot = the next day of the 14-day series while episodes remain. Every other slot = a random pick
   weighted by format performance.
3. **Restocks.** If fewer than 8 fresh scripts are left it asks Gemini for 12 more, shown the best performers as
   examples. Every script passes `quality.py` first (length, hook length, no medical/diet claims, no invented
   numbers or personal-transformation claims, no near-duplicates). Rejected ones are dropped, never posted.
4. **Makes and posts** the video, then comments the engagement question on it.
5. **Weekly:** `report.py` files a GitHub issue (GitHub emails you) with best/worst videos, format table, what it is
   changing and the queue size. Failed runs also trigger GitHub's failure email.

Without a `GEMINI_API_KEY` the 30 included scripts run out in about two weeks and the channel stops posting.

Limits: it can only optimise what it can measure (views, likes, comments, retention, subs); it cannot judge taste.
If you ever want to veto a topic, delete it from `scripts_bank.json` or add words to `BANNED` in `quality.py`.

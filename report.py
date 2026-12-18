"""Weekly report. Syncs stats, writes reports/<date>.md and (in CI) opens a GitHub issue so you get one email.

    python report.py --issue        # real run (GitHub Actions)
    python report.py --fake         # offline test with simulated stats
"""
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

import growth

HERE = Path(__file__).parent


def channel_totals():
    try:
        import upload
        r = upload.get_service().channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
        return int(r.get("subscriberCount", 0)), int(r.get("viewCount", 0)), int(r.get("videoCount", 0))
    except Exception:
        return None


def build(fake=False):
    state, strategy = growth.sync(fake=fake)
    posts, stats = state.get("posts", {}), state.get("stats", {})
    now = dt.datetime.utcnow()
    week = {sid: p for sid, p in posts.items() if (now - dt.datetime.fromisoformat(p["ts"])).days < 7}
    rows = []
    for sid, p in week.items():
        s = stats.get(p["video_id"], {})
        rows.append(dict(id=sid, title=p["title"], fmt=p["format"], slot=p.get("slot") or "-", views=s.get("views", 0),
                         likes=s.get("likes", 0), comments=s.get("comments", 0), ret=s.get("retention"),
                         subs=s.get("subs", 0), score=growth.score(s)))
    rows.sort(key=lambda r: -r["score"])
    tot = lambda k: sum(r[k] for r in rows)

    L = [f"# Bondistry weekly report, week ending {now.date()}", ""]
    totals = channel_totals() if not fake else (123, 45678, len(posts))
    L.append(f"**{len(rows)} Shorts posted this week** (target 14). Views on them so far: **{tot('views'):,}**, "
             f"likes **{tot('likes'):,}**, comments **{tot('comments'):,}**, subscribers gained **{tot('subs'):,}**.")
    if totals:
        L.append(f"Channel now: **{totals[0]:,} subscribers**, {totals[1]:,} total views, {totals[2]} videos.")
    if len(rows) < 14:
        L.append(f"\n> Heads up: only {len(rows)} of 14 planned videos went out. Check the failed runs in the Actions tab.")
    if rows and tot("views") == 0:
        L.append("\n> Every video shows 0 views. If they are marked Private in Studio, the YouTube API audit is still pending (see README).")

    if rows:
        L += ["", "## Best performers", "| Video | Format | Views | Likes | Comments | Avg % watched | Subs |", "|---|---|---|---|---|---|---|"]
        for r in rows[:3]:
            L.append(f"| {r['title']} | {r['fmt']} | {r['views']:,} | {r['likes']} | {r['comments']} | "
                     f"{'%.0f%%' % r['ret'] if r['ret'] is not None else 'n/a'} | {r['subs']} |")
        if len(rows) > 3:
            L += ["", "## Weakest", "| Video | Format | Views | Likes | Comments |", "|---|---|---|---|---|"]
            for r in rows[-2:]:
                L.append(f"| {r['title']} | {r['fmt']} | {r['views']:,} | {r['likes']} | {r['comments']} |")

        L += ["", "## By format", "| Format | Videos | Avg views | Avg likes | Avg comments |", "|---|---|---|---|---|"]
        for f in growth.FORMATS:
            fr = [r for r in rows if r["fmt"] == f]
            if fr:
                n = len(fr)
                L.append(f"| {f} | {n} | {sum(r['views'] for r in fr)/n:,.0f} | {sum(r['likes'] for r in fr)/n:.1f} | "
                         f"{sum(r['comments'] for r in fr)/n:.1f} |")

    w, pw = strategy.get("format_weights", {}), strategy.get("previous_weights", {})
    L += ["", "## What I'm changing for next week"]
    if w:
        for f in growth.FORMATS:
            if f == "series":
                continue
            old, new = pw.get(f, 1.0), w.get(f, 1.0)
            arrow = "more" if new > old + 0.05 else ("fewer" if new < old - 0.05 else "about the same")
            L.append(f"- **{f}**: {arrow} (weight {old} -> {new}, based on {strategy.get('samples', {}).get(f, 0)} videos)")
        L.append("- New scripts are generated using the top performers as examples.")
    else:
        L.append("- Not enough data yet; every format keeps equal weight.")

    bank = json.loads((HERE / "scripts_bank.json").read_text())
    left = sum(1 for s in bank if s["id"] not in state.get("used", []))
    L += ["", f"Script queue: **{left}** unused scripts (it tops itself up automatically when it drops below 8).", ""]
    return "\n".join(L), now.date().isoformat()


if __name__ == "__main__":
    fake = "--fake" in sys.argv
    md, day = build(fake)
    (HERE / "reports").mkdir(exist_ok=True)
    path = HERE / "reports" / f"{day}.md"
    path.write_text(md)
    print(md)
    if "--issue" in sys.argv and shutil.which("gh"):
        subprocess.run(["gh", "issue", "create", "--title", f"Weekly report {day}", "--body-file", str(path)], check=False)

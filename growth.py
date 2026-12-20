"""Analytics loop: pull stats for every video we posted, score each format, update strategy.json.

    python growth.py            # sync stats from YouTube and update strategy
    python growth.py --fake     # simulated stats (offline test)
"""
import datetime as dt
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).parent
FORMATS = ["series", "workout", "scenario", "myth", "trick"]


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def fetch_stats(video_ids, first_date):
    import upload
    yt = upload.get_service()
    out = {v: {} for v in video_ids}
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i:i + 50]
        r = yt.videos().list(part="statistics", id=",".join(chunk)).execute()
        for it in r.get("items", []):
            s = it["statistics"]
            out[it["id"]].update(views=int(s.get("viewCount", 0)), likes=int(s.get("likeCount", 0)),
                                 comments=int(s.get("commentCount", 0)))
    try:  # retention, subscribers gained, shares (needs the analytics scope)
        ya = upload.get_service("youtubeAnalytics", "v2")
        for i in range(0, len(video_ids), 50):
            chunk = video_ids[i:i + 50]
            r = ya.reports().query(
                ids="channel==MINE", startDate=first_date, endDate=dt.date.today().isoformat(),
                metrics="views,estimatedMinutesWatched,averageViewPercentage,subscribersGained,shares",
                dimensions="video", filters="video==" + ",".join(chunk), maxResults=200).execute()
            cols = [c["name"] for c in r["columnHeaders"]]
            for row in r.get("rows", []):
                d = dict(zip(cols, row))
                vid = d.pop("video")
                out[vid].update(retention=d["averageViewPercentage"], subs=d["subscribersGained"],
                                shares=d["shares"], minutes=d["estimatedMinutesWatched"])
    except Exception as e:
        print("[growth] analytics API unavailable, using public stats only:", str(e)[:120])
    return out


def fake_stats(video_ids, posts):
    """Pretend 'workout' videos do best, to test the loop offline."""
    boost = {"workout": 3.0, "scenario": 1.4, "series": 1.0, "myth": 0.7, "trick": 0.9}
    out = {}
    by_vid = {p["video_id"]: p for p in posts.values()}
    for v in video_ids:
        b = boost.get(by_vid[v]["format"], 1.0)
        views = int(random.uniform(200, 900) * b)
        out[v] = dict(views=views, likes=int(views * random.uniform(.02, .06)), comments=int(views * random.uniform(.002, .01)),
                      retention=random.uniform(45, 85) * (1.1 if b > 2 else 1), subs=int(views * 0.004), shares=int(views * .003))
    return out


def score(s):
    base = s.get("views", 0) + 15 * s.get("likes", 0) + 40 * s.get("comments", 0) + 120 * s.get("subs", 0) + 30 * s.get("shares", 0)
    mult = 0.6 + s["retention"] / 100 if "retention" in s else 1.0
    return base * mult


def sync(fake=False):
    state = load(HERE / "state.json", {})
    posts = state.get("posts", {})
    if not posts:
        print("[growth] nothing posted yet")
        return state, load(HERE / "strategy.json", {})
    ids = [p["video_id"] for p in posts.values()]
    first = min(p["ts"] for p in posts.values())[:10]
    stats = fake_stats(ids, posts) if fake else fetch_stats(ids, first)
    now = dt.datetime.utcnow()
    state["stats"] = stats
    state["stats_at"] = now.isoformat()

    # score every posted video, normalised by days live (capped at 7) so new and old videos compare fairly
    per = {f: [] for f in FORMATS}
    for sid, p in posts.items():
        age = (now - dt.datetime.fromisoformat(p["ts"])).total_seconds() / 86400
        if age >= 0 and p["format"] in per:
            per[p["format"]].append(score(stats.get(p["video_id"], {})) / min(max(age, 0.5), 7))  # per day live, capped at 7 days
    allv = [x for v in per.values() for x in v]
    overall = sum(allv) / len(allv) if allv else 0
    old = load(HERE / "strategy.json", {})
    weights = {}
    for f, v in per.items():
        if overall > 0 and v:
            ratio = (sum(v) / len(v)) / overall
            n = len(v)
            ratio = (n * ratio + 3 * 1.0) / (n + 3)  # shrink toward 1 while there are few samples
            weights[f] = round(min(2.5, max(0.4, ratio)), 2)
        else:
            weights[f] = 1.0
    # when do viewers respond? score by slot and by UTC posting hour (settled videos only)
    by_slot, by_hour = {}, {}
    for sid, p in posts.items():
        age = (now - dt.datetime.fromisoformat(p["ts"])).total_seconds() / 86400
        if age < 0:
            continue
        sc = score(stats.get(p["video_id"], {})) / min(max(age, 0.5), 7)
        hr = str(dt.datetime.fromisoformat(p["ts"]).hour)
        by_slot.setdefault(p.get("slot") or "?", []).append(sc)
        by_hour.setdefault(hr, []).append(sc)
    avg = lambda v: round(sum(v) / len(v))
    slot_scores = {k: {"avg": avg(v), "n": len(v)} for k, v in by_slot.items()}
    hour_scores = {k: {"avg": avg(v), "n": len(v)} for k, v in by_hour.items()}
    # only suggest a shift once every slot has >= 4 settled videos and one clearly wins (+40%)
    rec = None
    if len(slot_scores) >= 2 and all(s["n"] >= 4 for s in slot_scores.values()):
        best = max(slot_scores, key=lambda k: slot_scores[k]["avg"])
        worst = min(slot_scores, key=lambda k: slot_scores[k]["avg"])
        if slot_scores[best]["avg"] > 1.4 * max(1, slot_scores[worst]["avg"]):
            rec = f"slot {best} outperforms slot {worst}; consider moving {worst} closer to the {best} hour"
    worst3 = sorted(((score(stats.get(p["video_id"], {})), p) for p in posts.values()
                     if (now - dt.datetime.fromisoformat(p["ts"])).total_seconds() / 86400 >= 0),
                    key=lambda x: x[0])[:3]
    top = sorted(((score(stats.get(p["video_id"], {})), p) for p in posts.values()), key=lambda x: -x[0])[:5]
    strategy = {
        "updated": now.date().isoformat(),
        "format_weights": weights,
        "previous_weights": old.get("format_weights", {}),
        "samples": {f: len(v) for f, v in per.items()},
        "slot_scores": slot_scores,
        "hour_scores_utc": hour_scores,
        "schedule_note": rec or "not enough data yet to change posting hours",
        "bottom": [{"title": p["title"], "format": p["format"]} for s, p in worst3],
        "top": [{"title": p["title"], "format": p["format"], "score": round(s)} for s, p in top],
    }
    (HERE / "strategy.json").write_text(json.dumps(strategy, indent=1))
    (HERE / "state.json").write_text(json.dumps(state, indent=1))
    print("[growth] weights:", weights)
    return state, strategy


if __name__ == "__main__":
    sync(fake="--fake" in sys.argv)

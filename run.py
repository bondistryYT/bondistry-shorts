"""One command = one finished Short (and, optionally, published).

    python run.py                 # make + upload the next unused script
    python run.py --no-upload     # make only, review in out/
    python run.py --fake-tts      # offline test: silent audio, no network needed
    python run.py --publish-at 2026-12-19T14:00:00Z   # schedule instead of publishing immediately
"""
import argparse
import json
import random
import shutil
import sys
from pathlib import Path

import datetime as dt
import re

import footage
import quality
import render
import tts

HERE = Path(__file__).parent
OUT, WORK = HERE / "out", HERE / "work"


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def is_episode(s):
    return bool(re.fullmatch(r"d\d\d", s["id"]))


def fmt_of(s):
    return "series" if is_episode(s) else s["format"]


def pick_script(bank, state, strategy, slot):
    """AM slot: next episode of the 14-day series while any remain. Otherwise (evening): weighted pick by format
    performance, leaning toward relatable scenario/myth scripts (the motivating, you-can-do-this ones)."""
    unused = [s for s in bank if s["id"] not in state["used"] and quality.check(s)[0]]
    eps = sorted((s for s in unused if is_episode(s)), key=lambda s: s["id"])
    if eps and slot in ("am", None):
        return eps[0]
    pool = [s for s in unused if not is_episode(s)] or eps
    if not pool:
        return None
    w = strategy.get("format_weights", {})
    # lean toward short practical workday habits over generic motivation (still scaled by learned weights)
    lean = {"scenario": 1.4, "trick": 1.4, "workout": 1.2, "myth": 0.6}
    return random.choices(pool, weights=[w.get(fmt_of(s), 1.0) * lean.get(fmt_of(s), 1.0) for s in pool], k=1)[0]


def hints_from(strategy):
    top = strategy.get("top", [])[:4]
    w = strategy.get("format_weights", {})
    if not top:
        return ""
    best = ", ".join(f for f, _ in sorted(w.items(), key=lambda x: -x[1])[:2])
    ex = "; ".join(f'"{t["title"]}" ({t["format"]})' for t in top)
    return f"Our best performing videos so far: {ex}. Formats doing best: {best}. Write more in that spirit with new topics. "


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--fake-tts", action="store_true")
    ap.add_argument("--publish-at")
    ap.add_argument("--script-id")
    ap.add_argument("--slot", choices=["am", "pm"])
    ap.add_argument("--no-sync", action="store_true")
    a = ap.parse_args()

    cfg = load(HERE / "config.json", {})
    bank = load(HERE / "scripts_bank.json", [])
    state = load(HERE / "state.json", {"used": [], "uploaded": {}})
    state.setdefault("posts", {})

    # learn from analytics before deciding what to make (never blocks publishing)
    if not (a.no_upload or a.no_sync or a.fake_tts):
        try:
            import growth
            growth.sync()
            state = load(HERE / "state.json", state)
        except Exception as e:
            print("[growth] skipped:", str(e)[:150])
    strategy = load(HERE / "strategy.json", {})

    # keep the queue stocked, steering toward what works
    unused_free = [s for s in bank if s["id"] not in state["used"] and not is_episode(s)]
    if len(unused_free) < 8 and not a.script_id:
        try:
            import generate_scripts
            print("Queue low, generating fresh scripts...")
            generate_scripts.generate(12, hints_from(strategy))
            bank = load(HERE / "scripts_bank.json", [])
        except BaseException as e:
            print("[generate] skipped:", str(e)[:150])

    script = next((s for s in bank if s["id"] == a.script_id), None) if a.script_id else pick_script(bank, state, strategy, a.slot)
    if script is None:
        sys.exit("No scripts left. Add some to scripts_bank.json.")

    OUT.mkdir(exist_ok=True)
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    sid = script["id"]
    if is_episode(script):  # series: give viewers a clear reason to subscribe for tomorrow
        n = int(sid[1:])
        script = dict(script, cta=(f"Subscribe so you don't miss Day {n + 1} tomorrow." if n < 14
                                   else "That's the reset. Subscribe, and tell us which day helped most."))
    # lines may be plain strings or {"say": ..., "card": ...} (card = follow-along checklist item)
    lines = [l if isinstance(l, dict) else {"say": l} for l in script["lines"]]
    narration = " ".join([script["hook"], *[l["say"] for l in lines], script["cta"]])
    voice = cfg["voices"][len(state["used"]) % len(cfg["voices"])]
    cfg = dict(cfg, highlight_color=cfg["highlights"][len(state["used"]) % len(cfg["highlights"])])
    print(f"[{sid}] {script['title']}  (voice {voice})")

    voice_path = WORK / "voice.mp3"
    words, dur = tts.synth(narration, voice_path, voice, cfg["rate"], cfg["pitch"], fake=a.fake_tts)
    print(f"  narration {dur:.1f}s, {len(words)} words")

    n_cuts = int(dur / cfg["seconds_per_cut"]) + 2
    clips = footage.get_clips(script["search_terms"], min(n_cuts, 12))
    bg = WORK / "bg.mp4"
    render.build_background(clips, dur + 0.5, cfg["seconds_per_cut"], bg, WORK)

    audio = render.mix_audio(voice_path, HERE / "music", cfg["music_volume"], WORK / "mixed.m4a")
    video = OUT / f"{sid}.mp4"
    # time at which each card's spoken line starts
    cards, idx = [], len(script["hook"].split())
    for l in lines:
        if l.get("card"):
            cards.append((words[min(idx, len(words) - 1)][1], l["card"]))
        idx += len(l["say"].split())
    render.render(bg, audio, words, script["hook"], dur, video, cfg,
                  label=script.get("label", ""), panel_title=script.get("card_title", ""), cards=cards)
    print(f"  rendered {video}")

    hashtags = cfg["default_hashtags"]  # keep at 15 or fewer: YouTube ignores ALL hashtags past 15
    title = script["title"]
    if "#shorts" not in title.lower():
        title = f"{title} #shorts"
    seo = cfg.get("seo_line", "")
    meta = {
        "title": title,
        "description": (f"{script['hook']} {seo}\n\n{script['comment']}\n\n"
                        + (f"Series: {script['series']}. New episode daily, follow so you do not miss the next one.\n\n"
                           if script.get("series") else "") + hashtags),
        "tags": cfg["default_tags"],
        "comment": script["comment"],
    }
    (OUT / f"{sid}.json").write_text(json.dumps(meta, indent=1))

    if not a.no_upload:
        import upload
        vid = upload.upload(video, meta["title"], meta["description"], meta["tags"],
                            cfg["category_id"], cfg["privacy"], a.publish_at)
        print(f"  uploaded https://youtube.com/shorts/{vid}")
        state["uploaded"][sid] = vid
        state["posts"][sid] = {"video_id": vid, "format": fmt_of(script), "title": script["title"],
                               "slot": a.slot, "ts": dt.datetime.utcnow().isoformat()}
        if cfg.get("post_first_comment"):
            try:
                upload.post_comment(vid, meta["comment"])
            except Exception as e:
                print("  (first comment skipped:", e, ")")
    state["used"].append(sid)
    (HERE / "state.json").write_text(json.dumps(state, indent=1))


if __name__ == "__main__":
    main()

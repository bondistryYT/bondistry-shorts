"""Top up scripts_bank.json with fresh scripts using Google's free Gemini API tier.


Needs GEMINI_API_KEY (free at aistudio.google.com). Usage: python generate_scripts.py 10
The bank is also hand-editable: add your own personal stories, they make the channel more original.
"""
import json
import os
import sys
from pathlib import Path


import requests


import quality


HERE = Path(__file__).parent
BANK = HERE / "scripts_bank.json"
FORMATS = "series, workout, scenario, myth, trick"


PROMPT = """You write 20-30 second YouTube Shorts scripts for a faceless channel called Bondistry, for ONE audience:
people who train around a demanding job (9-to-5, desk and tech workers, long commutes, business travel).
Write {n} NEW scripts as a JSON array. Each item has these keys:
id ("x"), series ("Desk Job Strong"), label (short on-screen tag, e.g. "Crowded Gym"), format (one of: {formats}),
hook (max 9 words; the first 2 seconds decide everything. Open on a specific moment, a small tension, or a
question the viewer instantly answers in their head, e.g. "Your 4pm meeting just ran over. Now what?"),
lines (array of 4-5 short spoken sentences; for format "workout" each line is an object
{{"say": "...", "card": "Goblet squat . 3 x 10"}} and the last line has no card), card_title (workout only),
cta (one short line that loops back to the hook or teases the next video; never a generic "like and subscribe"),
title (max 60 chars, no hashtags), comment (an easy-to-answer question or a one-word "comment X" prompt),
search_terms (array of 4 stock-footage phrases showing offices, commutes, home gyms, etc.; no brand names).
Voice: write it to be SPOKEN by a calm friend who also works a desk job, not read from a page. Use contractions
(you're, don't, it's), sentences of 3-9 words, and vary rhythm: one very short line ("That's it.") after a longer one.
Say "you". No filler openers ("In today's video", "Let's talk about"), no hype words (crushing it, grind, beast,
game changer), no lists of three adjectives. Put the single most useful idea in line 2, not at the end.
Each script is one idea a viewer can do tonight.
Rules: 40-60 words total. Be concrete (6:40pm after a late meeting, packed gym, hotel room, standing desk).
NEVER claim personal experience ("I lost 20 pounds") and never invent statistics, quotes, studies or testimonials.
No medical, diet or supplement claims; workouts must be basic bodyweight or dumbbell moves with a note to go at
your own level. Vary formats.
{hints}Do not reuse these titles: {titles}. Return ONLY the JSON array."""




def generate(n=10, hints=""):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("Set GEMINI_API_KEY (free) or add scripts to scripts_bank.json by hand.")
    bank = json.loads(BANK.read_text())
    model = json.loads((HERE / "config.json").read_text()).get("gemini_model", "gemini-2.5-flash")
    prompt = PROMPT.format(n=n, formats=FORMATS, hints=hints, titles="; ".join(b["title"] for b in bank))
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        params={"key": key}, timeout=120,
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0}})
    r.raise_for_status()
    items = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    need = {"format", "hook", "lines", "cta", "title", "comment", "search_terms"}
    nxt = len(bank) + 1
    added = 0
    for it in items:
        if not need <= it.keys() or not isinstance(it["lines"], list):
            continue
        ok, why = quality.check(it)
        if not ok or quality.is_duplicate(it, bank):
            print("[generate] rejected:", it.get("title"), "-", why or "duplicate")
            continue
        it["id"] = f"g{nxt:03d}"
        nxt += 1

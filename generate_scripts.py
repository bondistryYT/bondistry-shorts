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
hook (max 10 words; a specific moment or belief, not a generic motivation line),
lines (array of 4-5 short spoken sentences, plain conversational words; for format "workout" each line is an object
{{"say": "...", "card": "Goblet squat . 3 x 10"}} and the last line has no card), card_title (workout only),
cta (short; tease what comes next, e.g. "Follow so you do not miss the next one"), title (max 60 chars, no hashtags),
comment (a specific question or "comment X" prompt), search_terms (array of 4 stock-footage phrases showing
offices, commutes, home gyms, etc.; no brand names).
Rules: 40-60 words total. Be concrete and practical (real moments: 6:40pm after a late meeting, packed gym, hotel room).
Sound like a calm, helpful person, not a hype coach. Second person only ("you"). NEVER claim personal experience
("I lost 20 pounds") and never invent statistics, quotes or testimonials. No medical, diet or supplement claims;
workouts must be basic bodyweight or dumbbell moves with a note to go at your own level. Vary formats.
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
        bank.append(it)
        added += 1
    BANK.write_text(json.dumps(bank, indent=1, ensure_ascii=False))
    return added


if __name__ == "__main__":
    print("Added", generate(int(sys.argv[1]) if len(sys.argv) > 1 else 10), "scripts")

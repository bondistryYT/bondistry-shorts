"""Guard rails for every script, hand-written or AI-generated, before it can be published unattended."""
import re

BANNED = [
    r"\b(cure[sd]?|diagnos\w*|guarantee[sd]?|steroids?|supplements?|detox|prescri\w*|pills?|fat[- ]?burner)\b",
    r"\b(lose|lost|drop|dropped|gain|gained)\s+\d+",
    r"\b\d+\s?(%|percent|pounds|lbs|kg)\b",
    r"\bI (lost|gained|did|was|used to|went|tried)\b",
    r"\bmy (journey|transformation|story|results)\b",
    r"\b(doctors?|studies show|scientists?|research shows)\b",
]


def words(script):
    parts = [script["hook"], script["cta"]] + [l["say"] if isinstance(l, dict) else l for l in script["lines"]]
    return " ".join(parts).split()


def check(script):
    """Returns (ok, reason)."""
    try:
        text = " ".join(words(script))
    except Exception:
        return False, "malformed"
    n = len(text.split())
    if not 35 <= n <= 80:
        return False, f"length {n} words"
    if len(script["hook"].split()) > 12:
        return False, "hook too long"
    if len(script["title"]) > 70:
        return False, "title too long"
    for pat in BANNED:
        m = re.search(pat, text, re.I)
        if m:
            return False, f"banned phrase: {m.group(0)}"
    if script.get("format") == "workout" and not any(isinstance(l, dict) and l.get("card") for l in script["lines"]):
        return False, "workout without cards"
    return True, ""


def _tok(s):
    return set(re.findall(r"[a-z]+", s.lower()))


def is_duplicate(script, bank):
    a = _tok(script["title"] + " " + script["hook"])
    for b in bank:
        t = _tok(b["title"] + " " + b["hook"])
        if a and t and len(a & t) / len(a | t) > 0.6:
            return True
    return False

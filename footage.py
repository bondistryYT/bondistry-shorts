"""Stock footage from Pixabay (free key, primary) or Pexels (optional fallback). Falls back to animated gradients."""
import os
import random
import subprocess
from pathlib import Path

import requests

CACHE = Path(__file__).parent / "cache"
GRADIENTS = [("0x0b0b0f", "0x3a0d0d"), ("0x050510", "0x10305a"), ("0x120808", "0x5a3a05"), ("0x0a0a0a", "0x2a2a2a")]


def _pexels_search(term, key):
    r = requests.get(
        "https://api.pexels.com/videos/search",
        headers={"Authorization": key},
        params={"query": term, "orientation": "portrait", "size": "medium", "per_page": 20},
        timeout=30)
    r.raise_for_status()
    return r.json().get("videos", [])


def _pixabay_search(term, key):
    r = requests.get(
        "https://pixabay.com/api/videos/",
        params={"key": key, "q": term, "per_page": 30, "safesearch": "true"},
        timeout=30)
    r.raise_for_status()
    return r.json().get("hits", [])


def _pixabay_file(hit):
    """Prefer portrait files; otherwise a landscape one (render.py center-crops to 9:16)."""
    vids = hit.get("videos", {})
    for size in ("large", "medium"):
        v = vids.get(size) or {}
        if v.get("url") and v.get("height", 0) >= 720:
            return v["url"]
    return None


def _best_file(video):
    files = [f for f in video.get("video_files", [])
             if f.get("file_type") == "video/mp4" and f.get("height", 0) >= 1280 and f.get("width", 0) >= 720]
    if not files:
        return None
    files.sort(key=lambda f: abs(f["width"] - 1080))
    return files[0]["link"]


def _download(url, dest):
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)


def _gradient(dest, seed):
    c0, c1 = GRADIENTS[seed % len(GRADIENTS)]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"gradients=s=1080x1920:d=8:c0={c0}:c1={c1}:speed=0.04:rate=30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)], check=True)


def get_clips(terms, n, used_ids=None):
    """Return n clip paths. Picks different clips per cut; never repeats within one video."""
    CACHE.mkdir(exist_ok=True)
    key = os.environ.get("PEXELS_API_KEY")
    pix = os.environ.get("PIXABAY_API_KEY")
    used_ids = used_ids if used_ids is not None else set()
    clips = []
    own = sorted((Path(__file__).parent / "clips").glob("*.mp4")) + sorted((Path(__file__).parent / "clips").glob("*.mov"))
    for i in range(n):
        term = terms[i % len(terms)]
        path = None
        if own and i % 2 == 0:  # your own phone footage (folder: clips/) is mixed in every other cut
            path = random.choice(own)
        if path is None and pix and not (own and i % 2 == 0):
            try:
                hits = _pixabay_search(term, pix)
                random.shuffle(hits)
                for h in hits:
                    hid = f"pix{h['id']}"
                    if hid in used_ids:
                        continue
                    link = _pixabay_file(h)
                    if not link:
                        continue
                    p = CACHE / f"pixabay_{h['id']}.mp4"
                    if not p.exists():
                        _download(link, p)
                    used_ids.add(hid)
                    path = p
                    break
            except Exception as e:
                print(f"[footage] Pixabay failed for '{term}': {e}")
        if path is None and key and not (own and i % 2 == 0):
            try:
                vids = _pexels_search(term, key)
                random.shuffle(vids)
                for v in vids:
                    if v["id"] in used_ids:
                        continue
                    link = _best_file(v)
                    if not link:
                        continue
                    p = CACHE / f"pexels_{v['id']}.mp4"
                    if not p.exists():
                        _download(link, p)
                    used_ids.add(v["id"])
                    path = p
                    break
            except Exception as e:  # network/API problems should not kill the run
                print(f"[footage] Pexels failed for '{term}': {e}")
        if path is None:
            path = CACHE / f"gradient_{i % len(GRADIENTS)}.mp4"
            if not path.exists():
                _gradient(path, i)
        clips.append(path)
    return clips

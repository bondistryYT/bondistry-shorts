"""Text-to-speech with word-level timings (free: Microsoft Edge voices via edge-tts)."""
import asyncio
import subprocess
from pathlib import Path


def probe_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)], text=True)
    return float(out.strip())


def _align_to_tokens(tokens, events):
    """Map TTS timing events onto the original script tokens (keeps punctuation)."""
    if not events:
        raise RuntimeError("TTS returned no timing events")
    if len(events) == len(tokens):
        return [(t, e[1], e[2]) for t, e in zip(tokens, events)]
    out = []
    for i, t in enumerate(tokens):
        j = min(len(events) - 1, round(i * len(events) / len(tokens)))
        out.append((t, events[j][1], events[j][2]))
    return out


def _spread_sentences(sentences):
    """Fallback when only sentence boundaries arrive: spread words by char length."""
    events = []
    for text, start, end in sentences:
        ws = text.split()
        total = sum(len(w) + 1 for w in ws) or 1
        t = start
        for w in ws:
            d = (end - start) * (len(w) + 1) / total
            events.append((w, t, t + d))
            t += d
    return events


def _fake(text, out_path):
    """Silent audio + evenly spaced timings. Only for offline testing."""
    tokens = text.split()
    weights = [len(t) + 2 for t in tokens]
    scale = 0.07
    t, words = 0.3, []
    for tok, w in zip(tokens, weights):
        words.append((tok, t, t + w * scale))
        t += w * scale
    dur = t + 0.4
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-t", f"{dur:.2f}", "-q:a", "9", str(out_path)],
                   check=True)
    return words, dur


def synth(text, out_path, voice, rate="+0%", pitch="+0Hz", fake=False):
    """Returns (words, duration). words = [(token, start_s, end_s)]."""
    out_path = Path(out_path)
    if fake:
        return _fake(text, out_path)
    import edge_tts

    words, sentences = [], []

    async def go():
        com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
        with open(out_path, "wb") as f:
            async for ch in com.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    words.append((ch["text"], ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7))
                elif ch["type"] == "SentenceBoundary":
                    sentences.append((ch["text"], ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7))

    try:
        asyncio.run(go())
    except Exception as e:  # unknown/retired voice name: fall back to a known-good one
        if voice == "en-US-GuyNeural":
            raise
        print(f"[tts] voice {voice} failed ({e}); falling back to en-US-GuyNeural")
        words.clear()
        sentences.clear()
        voice = "en-US-GuyNeural"
        asyncio.run(go())
    events = words or _spread_sentences(sentences)
    return _align_to_tokens(text.split(), events), probe_duration(out_path)

"""Renders a 1080x1920 Short: stock-footage cuts + karaoke-style animated captions + hook card."""
import math
import random
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
HERE = Path(__file__).parent
FONT_CANDIDATES = [HERE / "assets" / "font.ttf",
                   Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                   Path("C:/Windows/Fonts/arialbd.ttf"),
                   Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")]


def _font(size):
    for p in FONT_CANDIDATES:
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", str(path)], text=True)
    return float(out.strip())


def build_background(clips, total, seconds_per_cut, out_path, work):
    """Normalise clips to 1080x1920@30, darken slightly for caption legibility, concat."""
    n = max(1, math.ceil(total / seconds_per_cut))
    seg = total / n + 0.05
    parts = []
    for i in range(n):
        clip = clips[i % len(clips)]
        try:
            dur = _probe(clip)
        except Exception:
            dur = 0
        ss = random.uniform(0, max(0, dur - seg - 0.5)) if dur > seg + 1 else 0
        p = work / f"seg_{i:02d}.mp4"
        vf = ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,"
              "eq=brightness=-0.14:contrast=1.06:saturation=1.1")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{ss:.2f}",
                        "-i", str(clip), "-t", f"{seg:.2f}", "-vf", vf, "-an",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(p)],
                       check=True)
        parts.append(p)
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(out_path)], check=True)


def mix_audio(voice, music_dir, volume, out_path):
    tracks = sorted(p for p in Path(music_dir).glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"))
    if not tracks:
        return voice
    music = random.choice(tracks)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-stream_loop", "-1", "-i", str(music),
                    "-filter_complex", f"[1:a]volume={volume}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0",
                    str(out_path)], check=True)
    return out_path


def make_chunks(words):
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 3 or w[0][-1] in ".,!?;:" or sum(len(x[0]) for x in cur) >= 16:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _render_caption(chunk, active, cfg):
    """RGBA numpy array of one caption chunk with word `active` highlighted."""
    texts = [w[0].upper() for w in chunk]
    size = 104
    while True:
        f = _font(size)
        space = f.getlength(" ")
        width = sum(f.getlength(t) for t in texts) + space * (len(texts) - 1)
        if width <= 940 or size <= 56:
            break
        size -= 4
    pad = 24
    img = Image.new("RGBA", (int(width) + pad * 2, int(size * 1.5) + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = pad
    for i, t in enumerate(texts):
        fill = _hex(cfg["highlight_color"]) if i == active else _hex(cfg["caption_color"])
        d.text((x, pad), t, font=f, fill=fill + (255,), stroke_width=9, stroke_fill=(0, 0, 0, 255))
        x += f.getlength(t) + space
    return img


def _panel(title, rows, n_shown, cfg):
    """Follow-along checklist: rows revealed one by one, latest highlighted, earlier ones ticked."""
    hl = _hex(cfg["highlight_color"])
    tf, rf = _font(46), _font(58)
    row_h, pad_top = 104, 120
    w, h = 960, pad_top + row_h * len(rows) + 30
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=36, fill=(0, 0, 0, 175), outline=hl + (255,), width=5)
    d.text((44, 32), title.upper(), font=tf, fill=hl + (255,))
    for i in range(n_shown):
        y = pad_top + i * row_h
        active = i == n_shown - 1
        cx, cy = 74, y + 40
        if active:
            d.ellipse((cx - 28, cy - 28, cx + 28, cy + 28), fill=hl + (255,))
            d.text((cx - 12, cy - 33), str(i + 1), font=_font(46), fill=(0, 0, 0, 255))
        else:
            d.ellipse((cx - 28, cy - 28, cx + 28, cy + 28), outline=(255, 255, 255, 200), width=4)
            d.line((cx - 13, cy + 1, cx - 3, cy + 12, cx + 15, cy - 11), fill=(255, 255, 255, 220), width=7)
        col = (255, 255, 255, 255) if active else (255, 255, 255, 150)
        d.text((130, y + 6), rows[i], font=rf, fill=col)
    return img


def _hook_card(text, cfg, label=""):
    f = _font(76)
    words, lines, cur = text.upper().split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if f.getlength(trial) > 860 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    lines.append(cur)
    lh = 96
    top = 35 + (70 if label else 0)
    card_w, card_h = 940, lh * len(lines) + 70 + (70 if label else 0)
    img = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    hl = _hex(cfg["highlight_color"])
    d.rounded_rectangle((0, 0, card_w - 1, card_h - 1), radius=36, fill=(0, 0, 0, 165), outline=hl + (255,), width=6)
    if label:
        lf = _font(38)
        d.text(((card_w - lf.getlength(label.upper())) / 2, 28), label.upper(), font=lf, fill=hl + (255,))
    for i, ln in enumerate(lines):
        tw = f.getlength(ln)
        d.text(((card_w - tw) / 2, top + i * lh), ln, font=f, fill=(255, 255, 255, 255))
    return img


def _tag(cfg):
    f = _font(40)
    t = cfg["channel_tag"]
    img = Image.new("RGBA", (int(f.getlength(t)) + 40, 70), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((20, 8), t, font=f, fill=(255, 255, 255, 150), stroke_width=3, stroke_fill=(0, 0, 0, 120))
    return img


def _blend(frame, rgba_img, cx, cy, opacity=1.0):
    arr = np.asarray(rgba_img)
    h, w = arr.shape[:2]
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    fx0, fy0, fx1, fy1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    sub = arr[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0]
    a = (sub[..., 3:4].astype(np.float32) / 255.0) * opacity
    region = frame[fy0:fy1, fx0:fx1].astype(np.float32)
    frame[fy0:fy1, fx0:fx1] = (sub[..., :3] * a + region * (1 - a)).astype(np.uint8)


def render(bg_path, audio_path, words, hook, duration, out_path, cfg, label="", panel_title="", cards=None):
    """cards = [(start_seconds, text), ...] shown as a follow-along checklist."""
    cards = cards or []
    panel_cache = {}
    chunks = make_chunks(words)
    # chunk display window: from its first word to the next chunk's first word
    starts = [c[0][1] for c in chunks]
    ends = starts[1:] + [words[-1][2] + 0.35]
    total = duration + 0.4
    n_frames = math.ceil(total * FPS)
    hook_img, tag_img = _hook_card(hook, cfg, label), _tag(cfg)
    card_rows = [c[1] for c in cards]
    cache = {}

    reader = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", str(bg_path), "-f", "rawvideo",
                               "-pix_fmt", "rgb24", "-r", str(FPS), "-frames:v", str(n_frames), "-"],
                              stdout=subprocess.PIPE)
    writer = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(audio_path),
                               "-af", "apad", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                               "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                               "-movflags", "+faststart", str(out_path)], stdin=subprocess.PIPE)
    fsize = W * H * 3
    ci = 0
    for fi in range(n_frames):
        buf = reader.stdout.read(fsize)
        if len(buf) < fsize:  # background ended early: hold last frame
            buf = last
        last = buf
        frame = np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 3).copy()
        t = fi / FPS

        # hook card: first 3s, fades out
        if t < 3.0:
            op = 1.0 if t < 2.6 else max(0.0, (3.0 - t) / 0.4)
            _blend(frame, hook_img, W // 2, 300, op)

        # follow-along workout checklist (appears after the hook card)
        if cards:
            shown = sum(1 for c in cards if t >= c[0])
            if shown and t >= 3.0:
                if shown not in panel_cache:
                    panel_cache.clear()
                    panel_cache[shown] = _panel(panel_title, card_rows[:len(card_rows)], shown, cfg)
                _blend(frame, panel_cache[shown], W // 2, 300 + panel_cache[shown].height // 2 + 20)

        # captions
        while ci < len(chunks) - 1 and t >= starts[ci + 1]:
            ci += 1
        if starts[0] - 0.05 <= t < ends[ci]:
            chunk = chunks[ci]
            active = max((i for i, w in enumerate(chunk) if t >= w[1]), default=0)
            age = t - chunk[active][1]
            pop = 0 if age > 0.12 else (1 if age > 0.06 else 2)
            key = (ci, active, pop)
            if key not in cache:
                cache.clear()
                img = _render_caption(chunk, active, cfg)
                if pop:
                    s = 0.88 if pop == 2 else 0.95
                    img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
                cache[key] = img
            _blend(frame, cache[key], W // 2, 1100)

        _blend(frame, tag_img, W // 2, 1560)
        writer.stdin.write(frame.tobytes())

    reader.stdout.close()
    reader.wait()
    writer.stdin.close()
    writer.wait()
    if writer.returncode != 0:
        raise RuntimeError("ffmpeg encode failed")

"""Audio (podcast) and video (slides + narration) generation."""
import asyncio
import concurrent.futures
import io
import os
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

VOICES = {"Host A": "en-US-AriaNeural", "Host B": "en-US-GuyNeural"}
GTTS_TLD = {"Host A": "com", "Host B": "co.uk"}


# ---------------- TTS ----------------
def _run_async(coro):
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        return ex.submit(asyncio.run, coro).result()


async def _edge(text, voice):
    import edge_tts
    buf = bytearray()
    async for ch in edge_tts.Communicate(text, voice).stream():
        if ch["type"] == "audio":
            buf += ch["data"]
    if not buf:
        raise RuntimeError("edge-tts returned no audio")
    return bytes(buf)


def tts(text: str, speaker: str = "Host A") -> bytes:
    """Return MP3 bytes. Tries edge-tts (natural voices), falls back to gTTS."""
    text = text.strip()
    try:
        return _run_async(_edge(text, VOICES.get(speaker, VOICES["Host A"])))
    except Exception:
        from gtts import gTTS
        buf = io.BytesIO()
        gTTS(text, lang="en", tld=GTTS_TLD.get(speaker, "com")).write_to_fp(buf)
        return buf.getvalue()


def build_audio(script, tts_fn=None, progress=None) -> bytes:
    tts_fn = tts_fn or tts
    out = bytearray()
    for i, turn in enumerate(script):
        out += tts_fn(turn["text"], turn.get("speaker", "Host A"))
        if progress:
            progress((i + 1) / len(script))
    return bytes(out)


# ---------------- Slides ----------------
def _font(size, bold=False):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
              else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_slide(title, bullets, idx, total, size=(1280, 720)) -> Image.Image:
    W, H = size
    img = Image.new("RGB", size, "#0F172A")
    d = ImageDraw.Draw(img)
    for y in range(H):  # simple vertical gradient
        c = int(15 + 25 * y / H)
        d.line([(0, y), (W, y)], fill=(c, c + 8, c + 40))
    d.rectangle([0, 0, 14, H], fill="#6366F1")
    tf, bf = _font(54, True), _font(34)
    y = 70
    for line in _wrap(d, title, tf, W - 160):
        d.text((80, y), line, font=tf, fill="white")
        y += 66
    y += 30
    for b in bullets:
        lines = _wrap(d, b, bf, W - 220)
        d.ellipse([84, y + 14, 98, y + 28], fill="#818CF8")
        for ln in lines:
            d.text((120, y), ln, font=bf, fill="#E2E8F0")
            y += 46
        y += 18
    d.text((W - 140, H - 50), f"{idx}/{total}", font=_font(24), fill="#94A3B8")
    return img


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def build_video(slides, tts_fn=None, progress=None) -> bytes:
    """Render each slide to PNG, narrate it, encode a segment, concat to MP4."""
    tts_fn = tts_fn or tts
    ff = _ffmpeg()
    with tempfile.TemporaryDirectory() as tmp:
        segs = []
        for i, s in enumerate(slides, 1):
            png, mp3, seg = (os.path.join(tmp, f"{i}{e}") for e in (".png", ".mp3", ".mp4"))
            render_slide(s.get("title", ""), s.get("bullets", []), i, len(slides)).save(png)
            with open(mp3, "wb") as f:
                f.write(tts_fn(s.get("narration") or s.get("title", ""), "Host A"))
            subprocess.run(
                [ff, "-y", "-loop", "1", "-framerate", "2", "-i", png, "-i", mp3,
                 "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-ar", "44100", "-ac", "2", "-shortest", seg],
                check=True, capture_output=True)
            segs.append(seg)
            if progress:
                progress(i / len(slides))
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as f:
            f.write("\n".join(f"file '{p}'" for p in segs))
        out = os.path.join(tmp, "out.mp4")
        subprocess.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", lst,
                        "-c", "copy", "-movflags", "+faststart", out],
                       check=True, capture_output=True)
        with open(out, "rb") as f:
            return f.read()

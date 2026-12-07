"""Cut a vertical 1080x1920 short (Instagram Reels, YouTube Shorts) from a landscape tour recording.

Keeps only the narrated beats of one cut, drops the recording's own audio for the clean narration
clips, stacks the picture between a title band and big word-by-word captions, and writes an .srt
and a still of the picture (for the cover).

Works with any project that follows the tour convention from ~/Switchboard:
  <tour>/tour.json            {"title", "beats": [{"id", "say", "cuts": [...]}, ...]}
  <tour>/audio/<id>.mp3       one clean narration clip per beat
  <tour>/audio/manifest.json  {"<id>": {"seconds": 4.1, "w": [word start times]}}
  align.json                  [{"id", "start"}]  where each clip starts in the recording
                              (align.py for a hand-made recording; make_video.py writes one too)

Run:
  uv run --with pillow python make_short.py <recording> --tour <dir> --align <align.json> \
      [--cut short] [--title "..."] [--title2 "..."] [--kicker "LIVE AGENT"] \
      [--crop x,y,w,h] [--out <file.mp4>]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "assets" / "fonts"
W, H, FPS = 1080, 1920, 30
BG = "0xF4F6F4"
INK = (11, 31, 28, 255)
TEAL = (10, 164, 142, 255)
MINT = (25, 230, 200, 255)
MUTED = (93, 110, 106, 255)
# Reels and Shorts draw their buttons down the right edge and the account name and caption over
# the bottom fifth; everything that matters stays inside this box.
SAFE_L, SAFE_R, SAFE_TOP, SAFE_BOT = 64, W - 150, 200, H - 380
CAP_MAX_W = 860
CAP_MAX_WORDS = 3
SITE_SPOKEN, SITE_WRITTEN = ["gauravlahoti", "dot", "dev"], "gauravlahoti.dev"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def probe(path: Path) -> tuple[int, int, float]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    return j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])


def wrap(text: str, f, maxw: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and f.getlength(trial) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur] if cur else lines


def spaced(d, x, y, text, f, fill, gap):
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill, anchor="lm")
        x += f.getlength(ch) + gap
    return x


def words_and_times(say: str, clip: dict) -> tuple[list[str], list[float]]:
    """Split the narration into words with their start times. The voice says "gauravlahoti dot
    dev"; the caption writes the site the way it is spelled, keeping the first word's timing."""
    toks = say.split()
    w = clip["w"] if len(clip["w"]) == len(toks) else [clip["seconds"] * i / len(toks) for i in range(len(toks))]
    words, times, i = [], [], 0
    while i < len(toks):
        if [t.lower().strip(".,!?:;") for t in toks[i:i + 3]] == SITE_SPOKEN:
            tail = toks[i + 2][len("dev"):]
            words.append(SITE_WRITTEN + tail)
            times.append(w[i])
            i += 3
            continue
        words.append(toks[i])
        times.append(w[i])
        i += 1
    return words, times


def pages_of(words: list[str], f) -> list[list[int]]:
    """Two to three words at a time, broken at punctuation, never wider than the safe box."""
    pages, cur = [], []
    for i, word in enumerate(words):
        if cur and (len(cur) >= CAP_MAX_WORDS or f.getlength(" ".join(words[j] for j in cur + [i])) > CAP_MAX_W):
            pages.append(cur)
            cur = []
        cur.append(i)
        if word.endswith((".", "?", "!", ",", ":", ";")):
            pages.append(cur)
            cur = []
    return pages + [cur] if cur else pages


def frame_png(path: Path, kicker: str, title: str, title2: str) -> int:
    """The static layer: kicker pill, title, site name. Returns where the title band ends."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = SAFE_TOP - 30
    if kicker:
        f, gap, h, dot, pad = font("Inter-Bold.ttf", 30), 4, 66, 18, 28
        text = kicker.upper()
        tw = sum(f.getlength(c) for c in text) + gap * (len(text) - 1)
        d.rounded_rectangle((SAFE_L, y, SAFE_L + pad + dot + 18 + tw + pad, y + h), radius=h // 2, fill=INK)
        cy = y + h / 2
        d.ellipse((SAFE_L + pad, cy - dot / 2, SAFE_L + pad + dot, cy + dot / 2), fill=(255, 92, 92, 255))
        spaced(d, SAFE_L + pad + dot + 18, cy, text, f, MINT, gap)
        y += h + 30
    ft = font("Inter-Bold.ttf", 78)
    for text, colour in ((title, INK), (title2, TEAL)):
        for line in wrap(text or "", ft, SAFE_R - SAFE_L):
            d.text((SAFE_L - 4, y), line, font=ft, fill=colour)
            y += 90
    fb = font("JetBrainsMono-Regular.ttf", 34)
    bx = W / 2 - fb.getlength(SITE_WRITTEN) / 2
    by = SAFE_BOT - 20
    d.text((bx, by), "gauravlahoti", font=fb, fill=MUTED, anchor="lm")
    d.text((bx + fb.getlength("gauravlahoti"), by), ".dev", font=fb, fill=TEAL, anchor="lm")
    img.save(path)
    return y


def caption_png(path: Path, words, idx, active, cy, f) -> None:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    space = f.getlength(" ")
    total = sum(f.getlength(words[i]) for i in idx) + space * (len(idx) - 1)
    x = W / 2 - total / 2
    for i in idx:
        d.text((x, cy), words[i], font=f, fill=TEAL if i == active else INK, anchor="lm")
        x += f.getlength(words[i]) + space
    img.save(path)


def srt_time(x: float) -> str:
    ms = int(round(x * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recording", type=Path)
    ap.add_argument("--tour", type=Path, required=True, help="folder holding tour.json and audio/")
    ap.add_argument("--align", type=Path, required=True)
    ap.add_argument("--cut", default="short")
    ap.add_argument("--title", help="first title line (ink); default: tour.json title")
    ap.add_argument("--title2", default="", help="second title line (teal)")
    ap.add_argument("--kicker", default="", help="small pill above the title, e.g. LIVE AGENT")
    ap.add_argument("--crop", help="x,y,w,h in recording pixels, to zoom in on the part that matters")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    # ffmpeg resolves paths in the caption list against the list's own folder: keep all absolute
    a.recording, a.tour, a.align = a.recording.resolve(), a.tour.resolve(), a.align.resolve()
    if a.out:
        a.out = a.out.resolve()

    tour = json.loads((a.tour / "tour.json").read_text())
    manifest = json.loads((a.tour / "audio" / "manifest.json").read_text())
    starts = {x["id"]: x["start"] for x in json.loads(a.align.read_text())}
    order = sorted(starts.values())
    beats = [b for b in tour["beats"] if a.cut in b["cuts"] and b["id"] in starts]
    missing = [b["id"] for b in tour["beats"] if a.cut in b["cuts"] and b["id"] not in starts]
    if missing:
        print("not in the recording, skipped:", ", ".join(missing), file=sys.stderr)
    if not beats:
        sys.exit(f"no beats of cut '{a.cut}' found in {a.align}")

    slug = "-".join((tour.get("title") or "tour").lower().split()[:2])
    out = a.out or a.align.parent / f"{slug}-{a.cut}-vertical.mp4"
    work = out.parent / f".{out.stem}-work"
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("*.png"):
        old.unlink()

    # picture geometry
    sw, sh, src_len = probe(a.recording)
    cx, cy0, cw, ch = (int(v) for v in a.crop.split(",")) if a.crop else (0, 0, sw, sh)
    title_end = frame_png(work / "frame.png", a.kicker, a.title or tour.get("title", ""), a.title2)
    vid_top = title_end + 30
    max_h = SAFE_BOT - 230 - vid_top  # leave room for the caption line and the site name
    if max_h < 400:
        sys.exit("the title takes too much height; shorten it")
    vid_w, vid_h = W, round(W * ch / cw / 2) * 2
    if vid_h > max_h:  # a tall crop: fit the height, centre it
        vid_h = max_h - max_h % 2
        vid_w = round(vid_h * cw / ch / 2) * 2
    vid_x = (W - vid_w) // 2
    cap_y = vid_top + vid_h + 100

    # segments: each beat from just before its clip to just after it (or the next beat's start)
    segs, t_out = [], 0.0
    for b in beats:
        s = starts[b["id"]]
        later = [x for x in order if x > s]
        e = min(s + manifest[b["id"]]["seconds"] + 0.6, later[0] - 0.05 if later else src_len, src_len)
        s0 = max(0.0, s - 0.3)
        segs.append({"id": b["id"], "say": b["say"], "src": (s0, e), "out": t_out, "voice": t_out + (s - s0)})
        t_out += e - s0
    total = t_out

    # captions: one image per highlighted word
    fc = font("Inter-Bold.ttf", 72)
    states, srt, n = [], [], 0
    for seg in segs:
        clip = manifest[seg["id"]]
        words, w = words_and_times(seg["say"], clip)
        t0 = seg["voice"]
        pages = pages_of(words, fc)
        for pi, idx in enumerate(pages):
            p_end = t0 + (w[pages[pi + 1][0]] if pi + 1 < len(pages) else clip["seconds"] + 0.25)
            srt.append((t0 + (w[idx[0]] if pi else 0.0), p_end, " ".join(words[i] for i in idx)))
            for k, i in enumerate(idx):
                s = t0 + (w[i] if (pi or k) else 0.0)
                e = t0 + w[idx[k + 1]] if k + 1 < len(idx) else p_end
                png = work / f"c{n:05d}.png"
                caption_png(png, words, idx, i, cap_y, fc)
                states.append((png, s, e))
                n += 1
    blank = work / "blank.png"
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(blank)
    seq, t = [], 0.0
    for png, s, e in sorted(states, key=lambda x: x[1]):
        s = max(s, t)
        if s > t:
            seq.append((blank, s - t))
        if e > s:
            seq.append((png, e - s))
            t = e
    if t < total:
        seq.append((blank, total - t))
    listing = work / "captions.txt"
    listing.write_text("".join(f"file '{p}'\nduration {d:.4f}\n" for p, d in seq) + f"file '{seq[-1][0]}'\n")
    out.with_suffix(".srt").write_text(
        "\n".join(f"{i + 1}\n{srt_time(s)} --> {srt_time(e)}\n{txt}\n" for i, (s, e, txt) in enumerate(srt)))

    # one ffmpeg pass: cut and join the beats, stack the layers, lay in the clean narration
    n_seg = len(segs)
    filt = [f"[0:v]split={n_seg}" + "".join(f"[s{i}]" for i in range(n_seg))]
    for i, seg in enumerate(segs):
        s0, e = seg["src"]
        filt.append(f"[s{i}]trim=start={s0:.3f}:end={e:.3f},setpts=PTS-STARTPTS,fps={FPS},"
                    f"crop={cw}:{ch}:{cx}:{cy0},scale={vid_w}:{vid_h},setsar=1[v{i}]")
    filt.append("".join(f"[v{i}]" for i in range(n_seg)) + f"concat=n={n_seg}:v=1:a=0[vid]")
    filt.append(f"color=c={BG}:s={W}x{H}:r={FPS}:d={total:.3f}[bg]")
    filt.append(f"[bg][vid]overlay={vid_x}:{vid_top}:eof_action=pass[b1]")
    filt.append("[b1][1:v]overlay=0:0[b2]")
    filt.append(f"[2:v]fps={FPS},format=rgba[cap]")
    filt.append("[b2][cap]overlay=0:0:format=auto,format=yuv420p[vout]")
    ins, mix = [], []
    for i, seg in enumerate(segs):
        ins += ["-i", str(a.tour / "audio" / f"{seg['id']}.mp3")]
        ms = int(seg["voice"] * 1000)
        filt.append(f"[{i + 3}:a]adelay={ms}|{ms}[a{i}]")
        mix.append(f"[a{i}]")
    filt.append("".join(mix) + f"amix=inputs={n_seg}:normalize=0,apad[aout]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(a.recording),
           "-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(work / "frame.png"),
           "-f", "concat", "-safe", "0", "-i", str(listing), *ins,
           "-filter_complex", ";".join(filt), "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}",
           "-c:v", "libx264", "-crf", "19", "-preset", "medium", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)

    # a still of the picture for the cover, from the middle of the first beat
    mid = starts[segs[0]["id"]] + manifest[segs[0]["id"]]["seconds"] / 2
    still = out.with_name(out.stem + "-still.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.2f}", "-i", str(a.recording), "-frames:v", "1",
                    "-vf", f"crop={cw}:{ch}:{cx}:{cy0}", str(still)], check=False)
    print(json.dumps({"video": str(out), "srt": str(out.with_suffix('.srt')), "still": str(still),
                      "seconds": round(total, 1), "beats": [s["id"] for s in segs]}, indent=1))
    if total > 90:
        print(f"note: {total:.0f}s is long for a short; 30 to 60 s works best", file=sys.stderr)


if __name__ == "__main__":
    main()

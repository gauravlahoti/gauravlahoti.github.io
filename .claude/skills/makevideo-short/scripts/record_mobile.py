"""Record a tour's own mobile layout as a vertical 1080x1920 short, with the clean narration.

The page plays the tour at phone width exactly as visitors see it: its own word-by-word subtitles
and player bar. It is recorded a little shorter than the frame, so the subtitles sit above the
bottom strip where YouTube Shorts and Reels draw the channel name and title. That strip becomes a
dark footer ("Try the live tour", the site), which also gives the platform's white title text
something to sit on. Frames come from Chrome's screencast as high-quality JPEGs (sharper text than
Playwright's own video), and the narration clips are laid in at the moments the page starts each
beat.

Expects the tour engine used by Switchboard: #g-title / #g-say change per beat, #guide.g-done at
the end, ?tour&cut=<cut> in the URL, clips in <tour>/audio/<id>.mp3 with manifest.json. Put the
intro beat in the cut: it plays over the landing hero and sets the context.

Run (app serving the tour, e.g. Switchboard on :5191):
  uv run --with playwright python -u record_mobile.py --url http://localhost:5191/ --tour static/tour \
      --cut short --out social/<name>/out/<name>-short.mp4 [--hide-buttons] [--no-footer]
"""
import argparse
import asyncio
import base64
import html
import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "assets" / "fonts"
W, H, FPS = 1080, 1920, 30
VIEW_W, DPR = 412, 3  # a common phone width, captured at 3x then scaled to 1080 wide
# a slim one-line footer; the page keeps the rest so its panels show in full (his call, 2026-12-05:
# a big band under a shortened page looked out of proportion and cut the middle off)
BOTTOM_CLEAR = 110
LOGO = ('<svg width="64" height="64" viewBox="0 0 64 64"><path d="M18 12 V48 H48" fill="none" stroke="#e9f2ef" '
        'stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="18" cy="12" r="5.5" '
        'fill="#0b1f1c" stroke="#e9f2ef" stroke-width="4"/><circle cx="48" cy="48" r="5.5" fill="#0b1f1c" '
        'stroke="#e9f2ef" stroke-width="4"/><circle cx="18" cy="48" r="12" fill="#19e6c8" opacity=".3"/>'
        '<circle cx="18" cy="48" r="7" fill="#19e6c8"/></svg>')


def link_html(link: str) -> str:
    """switchboard.gauravlahoti.dev with the top-level domain in teal, like the site's wordmark."""
    head, _, tld = link.rpartition(".")
    return f"{html.escape(head)}<b>.{html.escape(tld)}</b>" if head else html.escape(link)


# Recording-only CSS. The graph sheet normally covers the bottom 54% of the screen, subtitles
# included; for the video it fills the space between the header and the subtitle sheet instead, so
# the subtitles stay readable. Its zoom control and the dimming backdrop are left out.
REC_CSS = """
@media (max-width: 900px) {
  .tour-only .graph-pane { top: 58px !important; bottom: var(--rec-dock, 150px) !important; height: auto !important;
    border-radius: 16px !important; left: 8px !important; right: 8px !important; }
  .tour-only .zoom { display: none !important; }
  body.m-graph .m-backdrop { display: none !important; }
  body.tour-only:not(.m-graph) .graph-pane { transform: translateY(160vh) !important; }
}
"""
# Zoom the open graph out until its whole width fits the pane, then centre it.
FIT_JS = """async () => {
  const sc = document.querySelector('.graph-scroll'), out = document.getElementById('z-out');
  for (let i = 0; i < 6 && sc && out && sc.scrollWidth > sc.clientWidth + 2 && !out.disabled; i++) {
    out.click(); await new Promise(r => setTimeout(r, 180));
  }
  if (sc) sc.scrollTo({ left: Math.max(0, (sc.scrollWidth - sc.clientWidth) / 2), top: 0, behavior: 'smooth' });
}"""
# Keep what the narration talks about in view: the tour does not scroll the chat to a new approval
# card on a phone, so the viewer never saw "Switch to John" or "Approved".
FOLLOW_JS = """
(() => {
  const seen = new WeakSet();
  setInterval(() => {
    const dock = document.querySelector('.dock');
    if (dock) document.documentElement.style.setProperty('--rec-dock', dock.getBoundingClientRect().height + 'px');
    const row = [...document.querySelectorAll('.apv-row')].pop();
    if (!row) return;
    const key = row.textContent.trim().slice(0, 40);
    if (seen.has(row) && row.dataset.recKey === key) return;
    seen.add(row); row.dataset.recKey = key;
    // centre it: the chat runs on under the subtitle sheet, so 'end' would hide it there
    row.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, 250);
})();
"""


def footer_html(line: str, link: str) -> str:
    f = FONTS.as_uri()
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:Inter;font-weight:600;src:url({f}/Inter-SemiBold.ttf)}}
@font-face{{font-family:Mono;src:url({f}/JetBrainsMono-Regular.ttf)}}
html,body{{margin:0;width:{W}px;height:{BOTTOM_CLEAR}px;background:#0b1f1c;overflow:hidden}}
.top{{height:3px;background:linear-gradient(90deg,transparent,#19e6c8 30%,#19e6c8 70%,transparent)}}
.row{{display:flex;align-items:center;justify-content:center;gap:18px;height:{BOTTOM_CLEAR - 3}px}}
.row svg{{width:46px;height:46px}}
.t{{font:600 32px Inter,sans-serif;color:#e9f2ef;letter-spacing:-.3px}}
.dot{{color:#5d6e6a;font:600 32px Inter,sans-serif}}
.s{{font:31px Mono,monospace;color:#e9f2ef}} .s b{{color:#19e6c8;font-weight:400}}
</style></head><body><div class="top"></div><div class="row">{LOGO}
<span class="t">{html.escape(line)}</span><span class="dot">·</span><span class="s">{link_html(link)}</span>
</div></body></html>"""


async def record(a, beats, work: Path):
    view_h = round((H - BOTTOM_CLEAR) * VIEW_W / W)
    frames, starts = [], []
    hide = REC_CSS + (".g-btns { display: none !important; }" if a.hide_buttons else "") + (a.css or "")
    # graph moments: beat id -> (open after s, keep open for s)
    graph = {}
    for item in filter(None, (a.graph or "").split(",")):
        bid, delay, dur = item.split(":")
        graph[bid.strip()] = (float(delay), float(dur))
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True,
                                          args=["--autoplay-policy=no-user-gesture-required", "--hide-scrollbars"])
        if not a.no_footer:
            fp = await browser.new_page(viewport={"width": W, "height": BOTTOM_CLEAR})
            await fp.set_content(footer_html(a.footer, a.link))
            await fp.evaluate("document.fonts.ready")
            await fp.wait_for_timeout(200)
            await fp.screenshot(path=str(work / "footer.png"))
            await fp.close()
        ctx = await browser.new_context(viewport={"width": VIEW_W, "height": view_h}, device_scale_factor=DPR,
                                        is_mobile=True, has_touch=True)
        await ctx.add_init_script(
            "try { localStorage.setItem('sbTourMuted', '0'); } catch (e) {}\n"
            "window.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style');"
            f" s.textContent = {json.dumps(hide)}; document.head.appendChild(s); }});")
        await ctx.add_init_script(FOLLOW_JS)
        page = await ctx.new_page()
        cdp = await ctx.new_cdp_session(page)

        async def on_frame(params):
            path = work / f"f{len(frames):05d}.jpg"
            path.write_bytes(base64.b64decode(params["data"]))
            frames.append((params["metadata"]["timestamp"], path))
            try:
                await cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
            except Exception:
                pass

        cdp.on("Page.screencastFrame", lambda params: asyncio.ensure_future(on_frame(params)))
        # start capturing only once the page exists: before that, frames come at a smaller size
        await page.goto(f"{a.url.rstrip('/')}/?tour&cut={a.cut}", wait_until="domcontentloaded")
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": VIEW_W * DPR,
                                                "maxHeight": view_h * DPR, "everyNthFrame": 1})
        budget = sum(b["seconds"] for b in beats) + 60
        last, deadline = None, time.time() + budget
        toggles = []  # (when, open?) for the graph sheet
        held = False
        toggle_js = "on => { if (document.body.classList.contains('m-graph') !== on) document.getElementById('g-graph')?.click(); }"
        while time.time() < deadline:
            s = await page.evaluate("""() => ({t: document.getElementById('g-title')?.textContent || '',
                say: (document.getElementById('g-say')?.textContent || '').slice(0, 24),
                done: !!document.querySelector('#guide.g-done')})""")
            key = (s["t"], s["say"])
            if s["t"] and key != last:
                starts.append(time.time())
                last = key
                k = len(starts) - 1
                print(f"beat {len(starts)}: {s['t']}", flush=True)
                if k < len(beats) and beats[k]["id"] in graph:
                    delay, dur = graph[beats[k]["id"]]
                    toggles += [(starts[-1] + delay, True), (starts[-1] + delay + dur, False)]
            now = time.time()
            for i, (when, on) in enumerate(toggles):
                if when is not None and now >= when:
                    await page.evaluate(toggle_js, on)
                    if on:
                        await page.wait_for_timeout(700)  # the page fits the graph first
                        await page.evaluate(FIT_JS)
                    print(f"  graph {'open' if on else 'closed'}", flush=True)
                    toggles[i] = (None, on)
            # The approval is clicked right after the narration says so, and the next beat starts at
            # once: pause on "Approved" so the viewer sees it, then show the whole run on the graph.
            if a.approval_hold and not held and await page.evaluate(
                    "() => [...document.querySelectorAll('.apv-row')].some(r => /Approved|Declined by/.test(r.textContent))"):
                held = True
                print("  approval: hold", flush=True)
                await page.evaluate("document.getElementById('g-play')?.click()")
                await page.wait_for_timeout(1800)
                if a.approval_graph:
                    await page.evaluate(toggle_js, True)
                    await page.wait_for_timeout(700)
                    await page.evaluate(FIT_JS)
                    await page.wait_for_timeout(a.approval_graph * 1000)
                    await page.evaluate(toggle_js, False)
                    await page.wait_for_timeout(max(0, a.approval_hold - a.approval_graph - 1.8) * 1000 + 500)
                await page.evaluate("document.getElementById('g-play')?.click()")
            if s["done"]:
                await page.evaluate(toggle_js, False)
                await page.wait_for_timeout(a.end_hold * 1000)
                break
            await page.wait_for_timeout(40)
        end = time.time()
        await cdp.send("Page.stopScreencast")
        await page.wait_for_timeout(200)
        await browser.close()
    if len(starts) < len(beats):
        sys.exit(f"saw {len(starts)} beat starts for {len(beats)} beats; not building")
    return frames, starts[: len(beats)], end


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:5191/")
    ap.add_argument("--tour", type=Path, required=True, help="folder holding tour.json and audio/")
    ap.add_argument("--cut", default="short")
    ap.add_argument("--footer", default="Try the live tour", help="call to action in the footer")
    ap.add_argument("--link", default="gauravlahoti.dev", help="where the live tour is, shown in the footer")
    ap.add_argument("--graph", default="",
                    help="open the tour's Graph view: 'beat-id:after-s:for-s,...', e.g. 18-outro:2.5:6")
    ap.add_argument("--approval-hold", type=float, default=6.0,
                    help="pause this long on an approved (or declined) approval card; 0 to skip")
    ap.add_argument("--approval-graph", type=float, default=3.5,
                    help="seconds of that pause spent on the graph, showing the whole run")
    ap.add_argument("--end-hold", type=float, default=2.5, help="seconds to keep recording after the tour ends")
    ap.add_argument("--no-footer", action="store_true", help="plain strip in the page colour instead")
    ap.add_argument("--hide-buttons", action="store_true", help="hide the tour's player bar")
    ap.add_argument("--css", default="", help="extra CSS to inject while recording")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.tour, a.out = a.tour.resolve(), a.out.resolve()

    tour = json.loads((a.tour / "tour.json").read_text())
    manifest = json.loads((a.tour / "audio" / "manifest.json").read_text())
    beats = [dict(b, seconds=manifest[b["id"]]["seconds"]) for b in tour["beats"] if a.cut in b["cuts"]]
    work = a.out.parent / f".{a.out.stem}-frames"
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("f*.jpg"):
        old.unlink()

    frames, starts, end = asyncio.run(record(a, beats, work))
    frames.sort(key=lambda f: f[0])
    t0 = frames[0][0]
    total = end - t0
    listing = work / "frames.txt"
    with listing.open("w") as f:
        for (ts, path), nxt in zip(frames, frames[1:] + [(end, None)]):
            f.write(f"file '{path}'\nduration {max(nxt[0] - ts, 0.001):.4f}\n")
        f.write(f"file '{frames[-1][1]}'\n")
    offsets = [max(0.0, s - t0) for s in starts]
    (a.out.parent / f"starts-{a.cut}-mobile.json").write_text(
        json.dumps([{"id": b["id"], "start": round(o, 2)} for b, o in zip(beats, offsets)], indent=1))

    # pass 1: the picture (page on top, footer or a plain strip below)
    page_h = H - BOTTOM_CLEAR
    silent = work / "picture.mp4"
    if a.no_footer:
        v_in, vf = [], (f"[0:v]fps={FPS},scale={W}:{page_h}:flags=lanczos,pad={W}:{H}:0:0:color=white,"
                        "setsar=1,format=yuv420p[v]")
    else:
        v_in = ["-loop", "1", "-i", str(work / "footer.png")]
        vf = (f"[0:v]fps={FPS},scale={W}:{page_h}:flags=lanczos,pad={W}:{H}:0:0:color=0x0B1F1C,setsar=1[pg];"
              f"[pg][1:v]overlay=0:{page_h}:shortest=1,format=yuv420p[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), *v_in,
                    "-filter_complex", vf, "-map", "[v]", "-t", f"{total:.3f}", "-r", str(FPS),
                    "-c:v", "libx264", "-crf", "18", "-preset", "medium", str(silent)], check=True)

    # pass 2: lay the narration clips in at each beat's start
    ins, filt, mix = [], [], []
    for i, (b, o) in enumerate(zip(beats, offsets)):
        ins += ["-i", str(a.tour / "audio" / f"{b['id']}.mp3")]
        ms = int(o * 1000)
        filt.append(f"[{i + 1}:a]adelay={ms}|{ms}[a{i}]")
        mix.append(f"[a{i}]")
    filt.append("".join(mix) + f"amix=inputs={len(beats)}:normalize=0,apad[aout]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), *ins, "-filter_complex", ";".join(filt),
                    "-map", "0:v", "-map", "[aout]", "-t", f"{total:.3f}", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(a.out)], check=True)
    print(json.dumps({"video": str(a.out), "seconds": round(total, 1), "frames": len(frames),
                      "beats": [b["id"] for b in beats]}, indent=1))
    if total > 180:
        print(f"note: {total:.0f}s is over the 3-minute Shorts limit", file=sys.stderr)


if __name__ == "__main__":
    main()

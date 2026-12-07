"""Render a 1080x1920 cover for a Reel or Short, in the style of Gaurav's post thumbnails.

Run:
  uv run --with playwright python cover.py --title "One IT agent," --title2 "two kinds of AI" \
      [--kicker "LIVE AGENT"] [--sub "Fast decisions. Deep reasoning."] [--image still.png] --out cover.png
"""
import argparse
import html
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--title2", default="")
    ap.add_argument("--kicker", default="")
    ap.add_argument("--sub", default="")
    ap.add_argument("--image", type=Path, help="a still of the video, shown in a card")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    e = html.escape
    # title lines are about 135px each; push the sub line and the picture down to match
    lines = 1 + (1 if a.title2 else 0) + (len(a.title) > 15) + (len(a.title2) > 15)
    sub_top = 420 + lines * 135 + 40
    shot_top = sub_top + (150 if a.sub else 20)
    page = (HERE / "cover.html").read_text()
    for key, val in {
        "{{FONTS}}": (HERE.parent / "assets" / "fonts").as_uri(),
        "{{PILL}}": f'<div class="pill"><span class="dot"></span>{e(a.kicker.upper())}</div>' if a.kicker else "",
        "{{TITLE}}": e(a.title),
        "{{TITLE2}}": e(a.title2),
        "{{SUB_TOP}}": str(sub_top),
        "{{SUB}}": f'<div class="sub">{e(a.sub)}</div>' if a.sub else "",
        "{{SHOT_TOP}}": str(shot_top),
        "{{SHOT_H}}": str(max(0, 1540 - shot_top)),
        "{{SHOT}}": f'<div class="shot"><img src="{a.image.resolve().as_uri()}"></div>'
                    if a.image and 1540 - shot_top > 240 else "",
    }.items():
        page = page.replace(key, val)
    a.out = a.out.resolve()
    tmp = a.out.with_suffix(".cover.html")
    tmp.write_text(page)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            pg = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            pg.goto(tmp.as_uri())
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(a.out))
            browser.close()
    finally:
        tmp.unlink(missing_ok=True)
    print(a.out)


if __name__ == "__main__":
    main()

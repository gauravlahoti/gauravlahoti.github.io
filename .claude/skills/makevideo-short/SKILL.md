---
name: makevideo-short
description: Make a vertical 9:16 short (Instagram Reels, YouTube Shorts) with his ElevenLabs voice, big word-by-word captions and a 1080x1920 cover, for one of Gaurav's labs or agents (Switchboard, Agentic Harness, Decision Models, a new lab). Cuts it from an automatic tour recording or from his own screen recording. For 16:9 YouTube and LinkedIn videos use /makevideo-long. Examples - "make a reel of the switchboard tour", "cut a 45 second short from my recording", "make a reels cover for the agentic harness".
argument-hint: "<what to record, or the path of his recording>"
---

# Make a short (9:16, Reels and Shorts)

One idea, taught in 60 to 90 seconds, watched on a phone with the sound off, with the platform's buttons
over the right edge and its caption over the bottom fifth. The picture has to read at phone size.

## Input

One argument, either:
- **what to record** ("switchboard tour", "agentic harness"): automatic recording, or
- **the path of his own screen recording** (landscape is fine; the short is cut from it).

## What Gaurav wants in every short (his feedback, 2026-12-06)

- **A short that teaches, not a trailer.** Up to about 90 s is fine. Give each concept its own
  sentence or two and time to land (the 46 s Agentic Harness cut felt rushed). Open on the hook,
  explain, show it working, end on the takeaway.
- **A new script for the short**, never a trimmed long-tour voice ("Welcome, in the next five
  minutes..." does not work). Show it, get a yes, then voice it (ElevenLabs costs credits).
- **No app chrome on screen.** Hide the site header (company name such as CloudCo, "View the
  Code", the light/dark toggle) and the tour's own player bar (step title, Pause, next, mute,
  close, progress dots). A viewer of a video cannot press them; they read as clutter.
- **YouTube-style captions, burned in by the recorder** from the voice's word timings (ElevenLabs
  returns them): natural phrases of a few words floating with the voice, medium size (Inter
  Medium about 46 px on 1080 wide), white on a soft translucent dark box, one or two short lines,
  above the platforms' bottom UI. Not tiny, not big karaoke words, not the page's subtitle panel.
- **Light theme** when the app has one; phone layout; slim footer with the live tour's link.
- **Portrait first.** Anything landscape (the Decision Models animation) is redone for 9:16, not
  shrunk into the frame.

## Two ways to make it

1. **Record the tour's own mobile layout (preferred, when the tour has one).** Record it at
   iPhone width with its chrome and player bar hidden (above), and burn in captions from the
   narration's word timings. `record_mobile.py` does Switchboard (made before the 2026-12-06
   feedback: it still keeps the page's subtitles and player bar; update it before the next
   Switchboard short). The Agentic Harness recorder lives in `~/agentic-harness/social/harness-short/`.
2. **Cut it from a landscape recording** (his own screen recording, or a tour with no mobile
   layout): `make_short.py` adds a title band, a cropped picture and its own big captions.

**Always open with the context.** The short's cut must start with the intro beat ("Meet
Switchboard"): it plays over the landing hero and tells the viewer what they are looking at.
Never start mid-story, and end on the outro beat (Switchboard's `short` cut: intro, guardrails,
decline, safety gate, approval, outro). **Show what the narration says**: the recorder centres
the approval card ("Switch to John to approve"), pauses about 6 s on "Approved by John Reyes",
and opens the Graph view during that pause and during the decline beat (`--graph`), fitted to the
full width, above the subtitles. **Footer link** is the live tour, not the portfolio:
`--link switchboard.gauravlahoti.dev`. Switchboard's full command:
`record_mobile.py --url http://localhost:5191/ --tour static/tour --cut short --link switchboard.gauravlahoti.dev --graph "03-recipe-declined:2.0:4.5" --out social/switchboard-short/out/switchboard-short-mobile.mp4`
(about 90 s of video, 3 min to record). **Proportions**: the page gets nearly the whole frame so its panels are not
cut off; the footer is a slim one-line strip, never a big band, and there are no blank areas.

## Tools

Scripts live in this skill's folder: `.claude/skills/makevideo-short/scripts/`
(absolute: `/Users/gauravlahoti/portfolio/.claude/skills/makevideo-short/scripts/`). They work in any
project that follows the tour convention from `~/Switchboard` (`tour.json` beats with `say` and
`cuts`, `audio/<id>.mp3`, `audio/manifest.json` with word timings; see `/makevideo-long`).

| Step | How |
|------|-----|
| Narration and voice | Same as `/makevideo-long`: `tour.json` + `~/Switchboard/scripts/tour_audio.py`. A short uses its own cut (Switchboard has `short`: 4 beats, about 49 s) |
| Where each beat starts in the recording | His recording: `align.py <rec.wav> <cut>` → `align.json`. Automatic: Switchboard's `make_video.py <cut>` → `out/starts-<cut>.json` and the raw `.webm` it prints |
| Record the mobile tour (way 1) | App serving the tour (Switchboard: `uvicorn server:server --port 5191` in `~/Switchboard`). `uv run --with playwright python -u <scripts>/record_mobile.py --url http://localhost:5191/ --tour static/tour --cut short --out social/<name>/out/<name>-short.mp4`. Plays in real time (the 69 s Switchboard short takes about 2.5 min). Records the page as visitors see it (subtitles and player bar) at 412×690, 3x, so each panel shows in full, over a slim 110px dark footer: logo, "Try the live tour" (`--footer` to change), `gauravlahoti.dev`. Also writes `starts-<cut>-mobile.json` |
| Cut the short (way 2) | `uv run --with pillow python <scripts>/make_short.py <recording> --tour <tour dir> --align <json> --cut <cut> --kicker "..." --title "..." --title2 "..." --crop x,y,w,h --out social/<name>/out/<name>-short.mp4` → `.mp4`, `.srt`, `-still.png` |
| Cover | `uv run --with playwright python <scripts>/cover.py --kicker "..." --title "..." --title2 "..." --sub "..." --image <name>-short-still.png --out social/<name>/out/<name>-short-cover.png` |

`make_short.py` keeps only the cut's beats from the recording, joins them, drops the recording's
audio for the clean clips, and stacks: kicker pill and two-line title on top, the picture, one
caption line, the site name. Takes about 30 s for a 50 s short.

## Steps

1. **Agree the plan first**: which cut (or which beats), the title lines, the crop, the output
   paths. Wait for a yes.
2. **Script.** A short needs fewer, shorter lines than the long video. If lines change, show them
   and get approval **before** generating voice (ElevenLabs costs credits). Open on the hook: the
   first sentence says what is surprising, not "This is…".
3. **Pick the crop.** Grab a still (`ffmpeg -ss <t> -i <rec> -frames:v 1 still.png`), lay a grid
   on it, and crop to the part that tells the story (for Switchboard, the graph: `0,45,1470,1320`
   on his 2940×1452 recording). Leave out zoom badges, browser chrome and the page's own caption
   dock (an automatic recording carries a 150px caption bar at the bottom: crop it off).
4. **Render**, then look at frames at 3 or 4 timestamps before reporting. Check: the picture is
   readable at 540px wide, the captions sit under the picture, nothing important is in the bottom
   380px or the right 150px.
5. **Cover**, then report.

## Rules he has set

- **Captions:** YouTube style (see "What Gaurav wants" above): medium Inter about 46px, white on a
  translucent dark box, short phrases timed to the voice's words, one or two lines, above the
  platforms' bottom UI. In way 1 hide the page's own subtitle panel and burn these in instead.
  (`make_short.py`'s older 72px karaoke captions predate this; prefer the YouTube style.)
- **Never use a screen recording's own audio**; always the clean ElevenLabs clips.
- **Readable at phone size.** Crop in rather than shrink a whole desktop frame. Too small to read
  is a bug.
- **Safe area:** keep everything that matters above the bottom 380px and left of the right 150px
  (the platforms' buttons and caption). The cover keeps its title and picture inside the middle
  1080×1440, because the profile grid crops the rest.
- **Site name:** spoken "gauravlahoti dot dev", written `gauravlahoti.dev` (the script merges it).
- **Style:** the light palette of his post thumbnails (`#f4f6f4` background, ink `#0b1f1c`, teal
  `#0aa48e`), Inter and JetBrains Mono, same as `/makevideo-long`.
- **Length:** 60 to 90 s, so the viewer learns something (his call, 2026-12-06); the script warns past 90 s.
- **Output:** `social/<name>/out/` in the project. H.264/AAC, 1080×1920, 30 fps.

## Report

```
Short:      /abs/path/out/<name>-short.mp4   (0:49, 1080x1920)
Captions:   /abs/path/out/<name>-short.srt
Cover:      /abs/path/out/<name>-short-cover.png
```

Reveal the video with `open -R <path>`. Then offer a caption for the post (hook line, two or three
plain sentences, the site, 3 to 5 hashtags) in his voice.

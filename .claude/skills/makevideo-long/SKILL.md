---
name: makevideo-long
description: Make a landscape (16:9) narrated, captioned tour video and thumbnail for one of Gaurav's labs or agents (Switchboard, Agentic Harness, Decision Models, a new lab), for YouTube, LinkedIn and the site. Records the tour automatically or finishes his own screen recording with clean narration in his ElevenLabs voice and YouTube-style captions. For vertical Reels or Shorts use /makevideo-short. Examples - "record a video of the switchboard tour", "add subtitles and my voice to this recording", "make a thumbnail like the decision models post".
argument-hint: "<what to record, or the path of his recording>"
---

# Make a long tour video (16:9)

Gaurav shares tours on LinkedIn and YouTube, and most people watch on a phone with the sound off.
So the captions carry the video and the narration has to sound clean. For a vertical 9:16 cut of
the same tour, use `/makevideo-short` after this (it reuses the same narration and timings).

## Input

One argument, either:
- **what to record** ("switchboard tour", "agentic harness, highlight cut"): automatic recording, or
- **the path of his own screen recording**: finish it (his audio is replaced, captions added).

## Reference implementation

Switchboard has the full pipeline. Reuse it; copy a script into the target repo when making a
video for something else, and give that project the same tour convention (`tour.json` beats with
`say` and `cuts`, one clip per beat in `audio/`, `audio/manifest.json` with word timings).

| Step | File (in `~/Switchboard`) |
|------|---------------------------|
| Narration script, one beat per step | `static/tour/tour.json` (`beats[].say`, `cuts`) |
| Voice clips + word timings | `scripts/tour_audio.py` (`elevenlabs`, `align`, `status`) → `static/tour/audio/` + `manifest.json` |
| Automatic recording (Playwright, page's own captions hidden) | `social/switchboard-video/make_video.py [cut]`; also writes `out/starts-<cut>.json` |
| Finish his own recording (drop its audio, align clean clips, add captions, write `.srt`) | `social/switchboard-video/align.py <rec.wav>`, then `finish_recording.py <recording>` |
| Thumbnail templates (HTML → 1920×1080 PNG) | `social/decision-models/thumbnail*.html` |

## Steps

1. **Agree the plan first.** Say which mode (automatic recording, or finishing his recording), which
   cut, and the output paths. Wait for a yes.
2. **Script.** If narration lines change, show him the new lines and get approval **before**
   generating any voice; ElevenLabs costs credits per generation.
3. **Voice.** His ElevenLabs voice clone. `tour_audio.py` resolves it (`ELEVENLABS_VOICE_ID`, else
   the default in that file). Never use the recording's own audio; it comes out muffled.
4. **Record or finish**, then **thumbnail**, then **YouTube extras**, then report.

## Rules he has set

- **Captions look like YouTube captions.** One line, bottom centre of the whole frame, phrase by
  phrase, timed from the narration's word timings. Modest size: Inter Medium about 26px on a
  1920-wide frame. No white or solid strip behind them. They sit over the video's empty bottom
  edge.
- **Never burn the UI's own subtitles or transcript panel into the video.** Hide them while
  recording.
- **Remove screen artifacts**: browser zoom badges ("120%"), the QuickTime pill, cursor parking spots.
- **Keep the frame readable.** Don't zoom so far out that the content shrinks, and don't crop away
  the parts that explain the step.
- **Site name:** spoken "gauravlahoti dot dev", written `gauravlahoti.dev` in captions and on screen.
- **Thumbnail** matches the style of his recent post images (same templates, same type and
  palette), 1920×1080, saved next to the video.
- **Output:** everything final (`.mp4`, `.srt`, thumbnail `.png`) goes in the project's
  `social/<name>/out/`. Give the absolute paths and reveal the video with `open -R <path>`.
- **Format:** H.264 MP4 with AAC audio, 1920 wide, so LinkedIn and YouTube take it without
  re-encoding.

## YouTube extras

Write `social/<name>/out/<name>-youtube.txt` next to the video:
- a title (under 70 characters, plain, no clickbait) and a 2 to 3 sentence description in his
  voice (root `CLAUDE.md` "Voice" and "Claims and positioning"), ending with the site link;
- **chapters**: one `m:ss Title` line per beat, from the beat starts (`starts-<cut>.json` or
  `align.json`) and each beat's `title`. The first must be `0:00`, and YouTube needs at least three,
  each 10 s or longer: merge short beats into their neighbour;
- 3 to 5 plain tags.

The `.srt` uploads as the caption track; the 1920×1080 thumbnail is the custom thumbnail.

## Report

```
Video:      /abs/path/out/<name>.mp4   (m:ss)
Captions:   /abs/path/out/<name>.srt
Thumbnail:  /abs/path/out/<name>-thumbnail.png
YouTube:    /abs/path/out/<name>-youtube.txt
```

Then offer a vertical cut (`/makevideo-short`) and the LinkedIn post (`/linkedin-post-writer`) if
he hasn't written it yet.

---
name: make-video
description: Make a narrated, captioned tour video and a matching thumbnail for one of Gaurav's labs or agents (Switchboard, Agentic Harness, a new lab), for LinkedIn and the site. Records the tour automatically or finishes his own screen recording with clean narration in his ElevenLabs voice and YouTube-style captions. Examples - "record a video of the switchboard tour", "add subtitles and my voice to this recording", "make a thumbnail like the decision models post".
argument-hint: "<what to record, or the path of his recording>"
---

# Make a tour video

Gaurav shares tours on LinkedIn, and most people watch on a phone with the sound off. So the
captions carry the video and the narration has to sound clean.

## Reference implementation

Switchboard has the full pipeline. Reuse it; copy a script into the target repo when making a
video for something else.

| Step | File (in `~/Switchboard`) |
|------|---------------------------|
| Narration script, one beat per step | `static/tour/tour.json` (`beats[].say`, `cuts`) |
| Voice clips + word timings | `scripts/tour_audio.py` (`elevenlabs`, `align`, `status`) → `static/tour/audio/` + `manifest.json` |
| Automatic recording (Playwright, page's own captions hidden) | `social/switchboard-video/make_video.py [cut]` |
| Finish his own recording (drop its audio, align clean clips, add captions, write `.srt`) | `social/switchboard-video/align.py <rec.wav>`, then `finish_recording.py <recording>` |
| Thumbnail templates (HTML → 1920×1080 PNG) | `social/decision-models/thumbnail*.html` |

## Steps

1. **Agree the plan first.** Say which mode (automatic recording, or finishing his recording), which
   cut, and the output paths. Wait for a yes.
2. **Script.** If narration lines change, show him the new lines and get approval **before**
   generating any voice; ElevenLabs costs credits per generation.
3. **Voice.** His ElevenLabs voice clone. `tour_audio.py` resolves it (`ELEVENLABS_VOICE_ID`, else
   the default in that file). Never use the recording's own audio; it comes out muffled.
4. **Record or finish**, then **thumbnail**, then report.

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
- **Format:** H.264 MP4 with AAC audio, 1920 wide, so LinkedIn takes it without re-encoding.

## Report

```
Video:      /abs/path/out/<name>.mp4   (m:ss)
Captions:   /abs/path/out/<name>.srt
Thumbnail:  /abs/path/out/<name>-thumbnail.png
```

Then offer the LinkedIn post (`/linkedin-post-writer`) if he hasn't written it yet.

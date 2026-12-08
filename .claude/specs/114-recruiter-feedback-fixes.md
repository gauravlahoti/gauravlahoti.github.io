# Spec: Recruiter Feedback Fixes

## Overview

Outside feedback on the site (2026-12-09) flagged five things. Gaurav chose to act on four now and do the fifth, a custom-domain email address, last as a separate piece of work.

1. **Work before career.** The home page showed the career timeline (7 role cards) before Selected Work. Selected Work now comes straight after the hero, and the timeline is shorter: one card per firm (the latest role), with the earlier roles named on one line under it. "Show all 7 roles" opens the full timeline.
2. **Atlas opens in Text.** Voice was the default (spec 49), so a recruiter in an open office could have answers read aloud. Text is now the default on every device. A visitor who picked Voice keeps it.
3. **Like counts only where they help.** Insights rows show engagement chips only when a post has at least 50 reactions. Live counts on 2026-12-09 ran from 9 to 166; at 50 the chips appear on the top 5 posts and read as a signal, not a shortfall.
4. **Readable labels and touch-sized targets.** Hex skill labels go from 0.52rem (about 8px) to `--text-xs`. Footer links and the nav and drawer channel icons get a 44px tap area. Phones and small tablets (≤900px) lose the full-screen honeycomb. Gaurav first chose a slim one-line strip of 6 skills in the phone hero (option A), saw it on local and dropped it: phones show no skills block. "What I bring" still carries the full toolkit. Desktop (≥901px) keeps the honeycomb in the hero.

Deferred: gaurav@gauravlahoti.dev (mail routing first, then the site).

## Depends on

- Spec 22 (mobile overhaul: the trajectory `<details>` collapse this spec replaces)
- Spec 49 (spoken replies, `SPEAK_DEFAULT_ON`)
- Spec 100 (Selected Work teaser), spec 108 (Insights home list)
- Spec 112 (mobile hero quick links: the phone hero must still fit the first screen)

## Routes

No backend.

## Database changes

No database.

## Changes

- `index.html`: `#work` moves above `#career`; `.mobile-skills` block removed; `?v=` bumps.
- `assets/js/trajectory.js`: compact mode. Earlier roles get `.is-earlier`, each firm gets a one-line `.trail-earlier` summary, and a toggle button after the list switches `#career[data-compact]`.
- `assets/js/main.js`: honeycomb mounts only at ≥901px; the spec 22 mobile `<details>` collapse is removed (compact mode replaces it).
- `assets/js/agent-widget.js`: `SPEAK_DEFAULT_ON = false`. No extra hint: the labelled Text / Voice / Avatar switch already sits at the top of the panel.
- `assets/js/posts-list.js`: `METRICS_MIN_REACTIONS = 50`; below it, no chips.
- `assets/css/components.css`, `assets/css/layout.css`: compact-trail rules, hex label size, 44px targets.
- `tests/`: a test for the metrics threshold.

## New dependencies

No new dependencies.

## Rules for implementation

- All identity content lives in `content/profile.json`.
- CSS variables only. Never hardcode hex.
- No npm, no bundler, no Node toolchain.
- Respect `prefers-reduced-motion`.
- Copy follows the CLAUDE.md voice rules (no em-dashes).

## Definition of done

- [x] Home order at every width: hero → Selected Work → career → What I bring → Insights.
- [x] Career shows 3 role cards by default; "Show all 7 roles" reveals the other 4 and the rail re-measures; "Show fewer" collapses them.
- [x] Opening Atlas for the first time (clean localStorage) lands in Text; switching to Voice is remembered.
- [x] Insights: no engagement chips on posts under 50 reactions, chips on posts at 50 or more.
- [x] Hex labels are at least 12px on desktop.
- [x] Footer links and channel icons measure at least 44px tall as tap targets.
- [x] At 390×844, 344×882 and 375×667 there is no honeycomb and no skills block, and the spec 112 first-screen fit still holds.
- [x] No horizontal scroll at 344, 390 or 1440.
- [x] `node --test 'tests/**/*.test.mjs'` passes.

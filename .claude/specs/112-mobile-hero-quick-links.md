# Spec: Mobile Hero Quick Links

## Overview

On a phone, LinkedIn, GitHub, Instagram and email sat behind the ☰ menu, and most visitors from LinkedIn and Instagram never open it. This spec adds one row of the four channel icons under the title in the phone hero, so visitors can see them without opening the menu.

Gaurav chose these options (2026-12-07):
- Icons only. A Resume button in the row and a 2×2 grid of page buttons (Live Agents, AI Labs, Selected Work, Insights) were built, reviewed on local and dropped.
- A one-time "wave" to draw the eye: about a second after load, the icons light up left to right in their brand colours (LinkedIn blue, GitHub white, Instagram pink, email cyan), then settle. It plays on every page load and never loops.
- The bio keeps "10+ years". It matches "Spent a decade" and is true; revisit at 12+.

## Depends on

- Spec 99: resume link and mobile nav
- The brand channel tokens in `base.css` (`--brand-linkedin`, `--brand-github`, `--brand-instagram` and their `-soft` / `-glow`)

## Changes

- `index.html`: `<ul class="hero-quick">` after `.hero-identity`, four `.hero-quick-icon` links bound to `profile.links.*`. `components.css?v=473`.
- `assets/css/components.css`: `.hero-quick` hidden by default and shown at ≤767px. 40px boxes (34px on phones under 680px tall), brand colour on tap, `hero-quick-wave` keyframes, off under `prefers-reduced-motion`.
- Desktop is unchanged: the nav bar already shows the channels.

## Definition of done

- [x] At 390×844, 344×882 and 375×667 the icon row, bio, both hero links and the cert rail fit on the first screen, and the rail stays clear of the bottom bar.
- [x] No horizontal scroll at any of those widths.
- [x] Desktop (1440px): `.hero-quick` is `display: none`.
- [x] The wave runs once per load on all four icons; with reduced motion it doesn't run.
- [x] `node --test 'tests/**/*.test.mjs'` passes.

# Spec: Nav fit, Atlas bubble, Live Agents overflow, phone resume

## Overview

A second round of outside feedback (2026-12-09), after spec 114 shipped.

1. **Nav wrapped at 1024px.** "Selected Work", "Live Agents" and "AI Lab" broke onto two lines on small laptops and tablets held sideways, and between 721px and 1023px the nav overflowed even without its icons. Now: links never wrap; the channel icons hide below 1100px; below 1024px the ☰ drawer takes over (was ≤720px).
2. **The phone "Try asking Atlas" bubble covered content** as the visitor scrolled (it floats above the bottom bar, over the badges and the first work card). Now it shows on the first screen only: it doesn't start once the visitor has scrolled past a quarter screen, and the first such scroll removes it. Desktop is unchanged (it hangs off the hero button and scrolls away with it).
3. **Live Agents overflowed on phones.** The card grid used `1fr`, which can't shrink below a card's widest content, so cards ran to 398px on a 375px screen. Now `minmax(0, 1fr)`.
4. **"Not demos. Not prototypes."** is gone from the Live Agents intro. Gaurav chose to drop the first two sentences and keep the rest.
5. **Resume on the phone hero.** Gaurav wanted it alongside both existing hero links. A bottom-bar button was tried on local and dropped (it looked out of place next to the Atlas button). Phones now show "See agents in production →" on one line and "Book a 1:1 session → · View resume →" on the next; the hero is no taller. Desktop keeps its "View resume" button. Short phones (≤680px tall) still hide all three links, as in spec 112.

## Depends on

- Spec 98 (hero-ask bubble), spec 107 (hero link row), spec 112 (phone hero fit), spec 114

## Routes

No backend.

## Database changes

No database.

## Changes

- `assets/css/layout.css`: `.nav-links a` no-wrap; `.nav-channels` hidden ≤1100px; drawer breakpoint 720 → 1023px.
- `assets/js/nav-drawer.js`: auto-close media query matches 1024px.
- `assets/js/hero-ask.js`: phone bubble first-screen only.
- `assets/css/agents.css`: grid columns `minmax(0, 1fr)`.
- `live-agents/index.html`: intro copy; `agents.css?v=` bump.
- `index.html`, `assets/css/components.css`: phone-only `.hero-resume-link`.
- `?v=` bumps for `layout.css`, `components.css`, `main.js`; insight pages regenerated.

## New dependencies

No new dependencies.

## Definition of done

- [x] 1024, 1100, 1101, 1280: nav on one line, no overflow; icons only above 1100.
- [x] 721, 820, 1023: ☰ drawer shown and opens; no horizontal scroll.
- [x] Live Agents at 375: cards 343px, page width 375.
- [x] Live Agents intro starts "Every agent here is live".
- [x] Phones 344, 390, 430: three hero links in two lines, cert rail where it was.
- [ ] Phone bubble leaves on the first scroll (check on a real phone; the bubble is off inside iframes).
- [x] `node --test 'tests/**/*.test.mjs'` passes.

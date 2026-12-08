# Spec: Phone Hero Links, Short Labels

## Overview

Spec 115 put "View resume →" beside "Book a 1:1 session →" in the phone hero. It fit in Chrome at default text size, but on Gaurav's Android phone (larger system text) the two links no longer fit one line, so the hero showed three stacked links and looked crowded.

On phones (≤767px) the links are now "See agents in production →" on its own line, then "Book a 1:1 →" and "Resume →" together. The second line is shorter than the first, so whenever the first line fits, the second does too, at any text size. Desktop keeps "Book a 1:1 session →". Screen readers get the full names through `aria-label`.

## Depends on

- Spec 107 (hero link row), spec 115 (phone resume link)

## Routes

No backend.

## Database changes

No database.

## Changes

- `index.html`: " session" wrapped in `.hero-link-long`; resume link reads "Resume →"; `aria-label`s; `components.css?v=` bump.
- `assets/css/components.css`: ≤767px hides `.hero-link-long` and gives the first hero link the full row.

## New dependencies

No new dependencies.

## Definition of done

- [x] 390 and 344 at 100%, 115% and 130% root text size: exactly two link lines, no horizontal scroll.
- [x] Desktop still reads "Book a 1:1 session →" and shows no resume link in the row.
- [ ] Checked on Gaurav's Android phone after publish.

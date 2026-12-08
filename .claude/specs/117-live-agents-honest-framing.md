# Spec: Live Agents, Honest Framing

## Overview

Feedback (2026-12-09): Live Agents still over-claimed after spec 115 removed "Not demos. Not prototypes." The heading "Agents in production." and "handling real workloads" hold for Atlas and Pulse, which run the site, but a CTO could push back on them for Switchboard and ErrorLens, which are deployed and usable without real business traffic.

Gaurav chose the "live, try it" framing. Everything claimed is true for all six agents: deployed, running, open to use. Atlas and Pulse are named as the two that run the site.

## Depends on

- Spec 115 (intro without "Not demos")

## Routes

No backend.

## Database changes

No database.

## Changes

- `live-agents/index.html`: heading "Live agents."; intro "Every agent here is deployed and running, so you can use it, not just read about it. Atlas and Pulse run this site day to day. The others apply the same architecture to enterprise problems such as IT service desks, error triage and retrieval."; meta and Open Graph description "Deployed AI agents by Gaurav Lahoti, built with Google ADK, Gemini, Cloud Run and MCP. Each one is live and open to try."
- `index.html`: hero link "See agents in production →" becomes "Try the live agents →".
- `llms.txt`: Live Agents line matches.

## New dependencies

No new dependencies.

## Definition of done

- [x] No "Agents in production", "real workloads" or "Production agents" left on Live Agents, the home hero or `llms.txt`.
- [x] Phone hero still two link lines (390, 344).
- [x] `node --test 'tests/**/*.test.mjs'` passes.

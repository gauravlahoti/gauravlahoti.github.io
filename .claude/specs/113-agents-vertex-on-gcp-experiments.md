# Spec: Agents on a ₹1,000 Budget (project split)

## Overview

On 2026-12-07, billing went off on `adk-deploy-trail`, the project every agent's Gemini calls used. Its pre-November trial credit had run out. Atlas (chat, voice, avatar) and the Monday Pulse digest went down.

Gaurav set a hard ceiling of **₹1,000 a month** for all Google Cloud spend. At list price, last month's real usage would have cost about ₹5,700 in models plus ₹950 for Atlas's always-on instance. This spec moves each cost to the cheapest place that still works.

Two facts shape the design:
- Free trials started on or after 2026-11-16 can't spend their $300 credit on Gemini/Vertex, and Google returns `403 Access requires an eligible paid billing account` for nearly every model. **Live API sessions are not blocked.**
- Vertex charges the same per-token price in every project.

## Decisions (Gaurav, 2026-12-07)

| Cost | Where it runs now | Why |
|------|-------------------|-----|
| Atlas hosting (min 1) | Free-trial project `agents-prototype-deploy` | Trial credit pays. Only Atlas had a hosting cost; the other services already scale to zero inside the Cloud Run free tier, and three have custom domains |
| Avatar and voice conversation (Live API) | `agents-prototype-deploy` | Live sessions work on the trial. About half of last month's model spend |
| Chat, speech, transcription, note briefs | Vertex on paid `gcp-experiments-490306` | The trial blocks them |
| Chat model | `gemini-3.5-flash-lite` (was `gemini-3.6-flash`) | First text 0.9 s against 17.1 s (spike) on the old primary. About a third of the price, with no 2027 increase. 3.6-flash stays as the capacity fallback |
| Eval judge | AI Studio free tier, `gemini-3.5-flash-lite` (was Vertex `gemini-3.1-pro-preview`) | About ₹1,300/month saved. On the day, it was the only free-tier model that wasn't returning 503 |
| Spike protection | Site-wide cap of 30 chat questions per UTC day (`ATLAS_DAILY_CHAT_TURNS`), plus the existing 10 per visitor | Bounds a bad day at about ₹30 |
| Pulse, Switchboard | Hosting unchanged; models on `gcp-experiments-490306` | Already free to host |

Estimated main-account spend at last month's volume: about ₹850 a month.

## Changes

- `agents/atlas/app/fallback_model.py`, `agents/pulse/app/agent.py`, `agents/pulse/app/app_utils/ambient_send.py` (`MODEL_PROJECT`): `gcp-experiments-490306`. Pulse runs with `PULSE_MODELS_BILLED=1`.
- `agents/atlas/app/app_utils/avatar_speak.py`: `AVATAR_VERTEX_PROJECT` (env `ATLAS_AVATAR_PROJECT`, default `agents-prototype-deploy`). If the trial stops serving Live, the turn falls back to text (existing path).
- `agents/atlas/app/agent.py`: cascade `3.5-flash-lite → 3.6-flash → 3.7-flash`.
- `agents/atlas/app/rate_limit.py`: optional `site` layer on the `chat` bucket. `app/api.py` shows a separate message when the site cap is reached.
- `agents/atlas/tests/eval/{eval_config.yaml,scorecard.py}`: judge on the free-tier key.
- `agents/atlas/Makefile`: `HOST_PROJECT`, `ATLAS_URL`, and its own service account. It now also passes the four env vars the live service had but the Makefile didn't.
- Site: `content/profile.json` (`agentApi`, `agentWarm`), plus the CSP `https://` and `wss://` entries in `index.html` and `live-agents/index.html`. Insight pages regenerated.
- Switchboard: Cloud Run env `GOOGLE_CLOUD_PROJECT=gcp-experiments-490306` (no code change).
- IAM:
  - `atlas-runtime@agents-prototype-deploy`: `aiplatform.user` on both projects, plus log, trace and metric writer.
  - `atlas-runtime@gcp-experiments` and `switchboard-runtime@gcp-experiments`: `aiplatform.user` on gcp-experiments.
  - Trial project's default compute SA: `cloudbuild.builds.builder`, needed for `--source` deploys.
- Pulse Cost watch: three groups, each with a subtotal. **You pay** (the actual bill, by service), **Free trial covers** (avatar and Atlas hosting, estimated, until 2027-03-07) and **Free tiers**. The headline reads "You pay ₹X". Budget default ₹1,000.
- Contact-link clicks (Gaurav, 2026-12-07): `assets/js/link-clicks.js`, started from `nav-drawer.js` on every page, sends `{event: "link", source: "<link>.<place>"}` to `/api/widget-event`. Links: linkedin, github, instagram, email, resume, topmate. Places: nav, hero, drawer, footer, page. Same caps, bot filter and owner exclusion as the widget funnel, and no new table. `digestExtras` returns `clicks` (by link with last week's count, by place). Pulse adds a "Contact link clicks" section. The Worker host was added to the CSP `connect-src` of `ai-labs/`, `live-agents/`, `selected-work/`, `ai-labs/engineering-loops/` and `ai-labs/mcp-lab/`.

## Open items

- The trial ends about **2027-03-07**. Before then, move Atlas back to `gcp-experiments-490306` at min 0 (min 1 there is about ₹950 and doesn't fit the budget), or upgrade the trial.
- After a day of avatar use, check Billing → Reports on the trial account to see whether Live usage consumes credit or builds up a balance.
- Old `atlas` on `gcp-experiments-490306` is still at min 1. Scale it to 0 once the site points at the new URL.
- Pulse start-up logs: ADK can't import `resourcemanager_v3`, and the metrics export returns 403.
- Budget alert at ₹1,000 (50/90/100%) via `/cost-optimizer --setup`.

## Definition of done

- [x] Chat, voice reply, voice input and a full avatar turn work on `atlas-759590629307` (tested live).
- [x] Chat answers with `gemini-3.5-flash-lite` (Cloud Run log).
- [x] Pulse digest delivered from `gcp-experiments-490306`.
- [x] Full eval: answer quality 0.99, tool use 0.95. The one tool-use miss was a free-judge 503, not an agent failure.
- [x] Unit tests: Atlas 483, Pulse 71. Frontend: 74.
- [ ] Site published, and the live widget talks to the new Atlas.
- [x] Old Atlas scaled to 0.
- [ ] Worker and Pulse deployed; the first digest shows Cost watch in three groups and a Contact link clicks section.
- [x] Tests: backend 14, frontend 76, Pulse 73.

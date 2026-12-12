# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Static, single-page portfolio for Gaurav Lahoti (Cloud & AI Architect), live at gauravlahoti.dev. Dark "AI terminal" aesthetic. No framework, no bundler, no build step: `git clone` → `python3 -m http.server 5173` → running site. Every feature ships through a spec in `.claude/specs/`.

## Working with Gaurav

He has asked for each of these more than once. Do them without being asked.

**What his words mean**

| He says | Do this |
|---------|---------|
| "ship" | `/ship-pr`: commit the branch, open a PR, squash-merge to main |
| "publish", "make it live" | `/publish`: push main and watch the Pages deploy go green |
| "ship and publish" | Both, in that order, then confirm the live URL shows the change |
| "deploy" | Ambiguous. Name the target before running it: site (Pages), Atlas, Pulse, Worker, or an off-repo service (Switchboard, Agentic Harness, RAG Lab). If the change touched several, list them all |

End every ship, publish or deploy with one status block: what is live (URL or Cloud Run revision), what is committed but not live, and what is still pending (uncommitted files, open PRs, services on old code). He should never have to ask "is everything committed, shipped and published?"

**Show it, then ship it.** After any visible change, make sure the local server is running on :5173 and give him the exact URL of the changed page and which widths to check. Don't ship UI he hasn't seen, unless he already said "ship" for that change.

**Propose first** for redesigns, copy rewrites, new sections, resume or profile text, and anything on an outside account: give the options with a recommendation, then wait for a yes. When he says "don't make code changes" or "suggest first", don't touch files until he says go. Bugs he reports and small fixes: just fix them.

**Long jobs.** When you start a deploy, eval, video render or other background job, say what it is, where its output goes and roughly how long it takes. When it ends, report the result and the absolute path of every file it produced. To show him a file, reveal it in Finder with `open -R <path>`.

## Run locally

```bash
python3 -m http.server 5173
```

## Frontend tests

```bash
node --test 'tests/**/*.test.mjs'   # no npm, no install: Node's built-in runner
```

The glob is required (`node --test tests/` tries to load the directory as a module and fails). `tests/` covers behaviour that can't be eyeballed: the spoken-reply chunker against a virtual clock (spec 62), the announcement bar and its head hint, Selected Work numbers against their sources, nav resume links, tenure text and a few more. Zero dependencies. Excluded from the Pages deploy.

## Slash commands and skills

| Command | Purpose |
|---------|---------|
| `/run-site` | Boot the static dev server and print the URL |
| `/create-spec <step> <slug>` | Scaffold a spec file + feature branch |
| `/implement-spec <step>` | Read spec, plan, implement |
| `/add-post <linkedin-url>` | Fetch post title, confirm, prepend to `posts.json`, build its insight page |
| `/announce <post or lab>` | Put a post or lab on the top announcement bar |
| `/linkedin-post-writer` | Draft or polish a LinkedIn post in Gaurav's voice |
| `/video` | Animated concept-explainer reel end to end (script → silent draft → voice → final, cover, post copy). All video work lives in the git-ignored `.private/videos/`; read its `STYLE.md` first |
| `/video-publish` | Post a finished video: Instagram Reel, YouTube Short (Private), Loop auto-DM, pinned comment |
| `/makevideo-long` | 16:9 narrated, captioned tour video + thumbnail (YouTube, LinkedIn), with YouTube chapters |
| `/makevideo-short` | 9:16 short for Reels and Shorts: voice, word-by-word captions, 1080×1920 cover |
| `/diagram-agent` | Architecture SVG for an agent, in the Live Agents card style |
| `/portfolio-content-update` | Bio, roles, resume PDF, links, projects (`graph.json`) |
| `/refresh-post-metrics` | Trigger Pulse to scrape LinkedIn engagement → D1 (Insights chips; no email) |
| `/run-ambient-digest` | Run the full Pulse cycle ad-hoc (visitor stats + one dashboard email) |
| `/cost-optimizer` | Scan GCP billing for cost leaks; `--setup` installs the budget and alert (spec 83). Monthly, and after any new or test deployment |
| `/update-tech` | Update agents-cli, uv tools and google-adk in Atlas + Pulse |
| `/portfolio-deploy-troubleshoot` | Pages deploy red, 404s, domain, HTTPS, OG preview problems |
| `/ship-pr` | Commit branch → PR → squash-merge to main |
| `/publish` | Commit + push → trigger Pages deploy |

**After a new LinkedIn post goes up:** `/add-post` → `/announce` → ship and publish. Offer the next step at each stage; he usually wants all three.

## Architecture

| Layer | Location | Notes |
|-------|----------|-------|
| HTML | `index.html` | Home page; semantic anchors |
| Standalone pages | `live-agents/`, `selected-work/`, `insights/`, `ai-labs/` | Each shares the nav but boots its own module |
| CSS | `assets/css/` | `base.css` holds all variables; one file per page or lab |
| JS | `assets/js/` | One module per surface, named after it (`agent-widget`, `agent-avatar`, `agent-voice`, `hero-ask`, `nav-drawer`, `announcement`, `capabilities`, …). `main.js` boots the home page; standalone pages boot `<page>-page.js`. Bump `?v=` (and `ASSET_VERSION` in `main.js`) after editing |
| Agent-portfolio JS | `assets/js/{agents-page,page-transition}.js` | `agents-page` renders agent cards from `agents.json`; `page-transition` is the "Neural Slash" transition between pages |
| Content data | `content/*.json` | Source of truth for all identity and project data. `content/README.md` maps every file. Live post metrics come from `/api/post-metrics`, not a static file. `build-story.json` is corpus-only (Atlas's `get_build_story`) and carries **no counts, dates or cost figures** (spec 61; a unit test enforces it). `graph.json` is not drawn any more; it feeds Atlas, the widget and WebMCP |
| Selected Work | `selected-work/index.html`, home teaser `#work`, `assets/js/{selected-work,work-viz,fx}.js`, `content/selected-work.json` | Spec 100. Each card's efficiency box: a headline number plus four tiles (Cost, Speed, Scale, Productivity), each a metric and one line, no graphics or sources (sources live in the use-case text). `tests/selected-work.test.mjs` pins the numbers |
| Insights | home `#insights`, `insights/` (generated by `scripts/gen-post-pages.mjs`), `assets/js/{posts-list,insights-page}.js`, `content/posts.json` | Spec 108. Home shows only posts with `"featured": true` (5, newest first) plus "View all N insights →". Move the `featured` flags to change the picks |
| Static media | `assets/img/`, `assets/fonts/`, `diagram-icons/`, `agent-portfolio/diagrams/` | Resume PDF (published at `/resume.pdf` by the deploy workflow), OG image, badges (pages use the 256px `.webp`), self-hosted Inter + JetBrains Mono (spec 91), vendor logos, per-agent architecture SVGs (`agents.json` → `diagramSvg`) |
| Backend | `backend/` | Cloudflare Worker + D1. See below |
| MCP server | `resend_mcp_server/` | Cloud Run MCP server wrapping the Resend API |
| AI Labs | `ai-labs/` | Hub page from `content/ai-concepts.json`. In-repo labs: MCP Lab, Engineering Loops, Agent-Ready Web. Redirect stubs to off-repo tours: RAG Lab, Agentic Harness, Switchboard. **Each lab has its own `CLAUDE.md`; read it before editing that lab.** `ai-labs/CLAUDE.md` has the checklists for adding a lab or an agent that lives in another repo |
| WebMCP | `assets/js/webmcp.js` | Registers 5 agent-callable tools (`search_site`, `get_profile`, `list_work`, `go_to`, `draft_note_to_gaurav`, which only pre-fills and never sends). No write tools. Why 5 and the per-page scope table: spec 45. Demo page: `ai-labs/agent-ready/` |

## Backend, analytics & MCP → `.claude/docs/backend.md`

`backend/` is the site's general-purpose backend: Cloudflare Worker + D1 in prod (`backend/src/index.js`), Node + SQLite locally (`backend/local-server.js` → `:8787`). It holds the agent audit log, resume and note send endpoints with rate limits, self-hosted page-view analytics, post metrics and GCP cost alerts. The Worker is still named `resume-gate` from its first job (gating the resume behind Google Sign-In, retired 2026-06-10); `resume_downloads` is read-only history.

→ **Endpoints, migrations, audit-log schema, scripts, analytics beacon, MCP commands: `.claude/docs/backend.md`.**

## Agents (`agents/`) → `.claude/docs/agents.md`

Google ADK projects: **Atlas** (chat widget + avatar, service `atlas`), **Pulse** (ambient weekly digest, service `pulse`), **RAG Lab** (`agents/rag-lab/`, served at agentic-rag.gauravlahoti.dev). Switchboard and Agentic Harness live in their own repos (`~/Switchboard`, `~/agentic-harness`), each with its own `CLAUDE.md`.

⚠️ **Footgun:** never hand-edit `pyproject.toml [tool.agents-cli]` or `App(name="app")`; the CLI owns them. `[project].name` stays `portfolio-agent` in both (so `uv.lock --frozen` matches); identity is the `agents-cli-manifest.yaml` `name`.

⚠️ **Never take a Google model ID from docs, a blog, or memory.** The callable Vertex publisher ID often carries a `-preview` suffix the docs never mention. Resolve it first, and check the **second** column says `Yes` (`CAN_PREDICT`):

```bash
gcloud ai model-garden models list --project=gcp-experiments-490306 | grep -i <family>
```

A 404 here is a naming problem, not the location problem `agents/atlas/CLAUDE.md` describes.

**Atlas reads content live.** `app/corpus_live.py` fetches `content/*.json` from gauravlahoti.dev with a 60 s cache, so a content change reaches Atlas about a minute after `/publish`. No Atlas deploy is needed for content. `make corpus` only refreshes the bundled offline fallback; run it before every Atlas deploy. Atlas needs a deploy when its **code** changes, for example a new `go_to` target for a new agent or lab. After any new agent, lab or big content change, ask Atlas one question about it on the live site to confirm it knows.

If Atlas's Cloud Run URL changes, update `profile.json` agent links + the `index.html` CSP. After a Pulse deploy, repoint the two Cloud Scheduler jobs.

**Cloud Run cost rule.** Every new service (tours, tests, demos) deploys with `--min-instances 0`, a low `--max-instances`, and request-based billing (`--cpu-throttling`). Always-on CPU on the Agentic Harness tour cost about ₹40 a day before it was caught. Atlas runs at min 1 on purpose. Run `/cost-optimizer` after any new or test deployment.

**Budget and project split (spec 113).** Total GCP spend is capped at **₹1,000 a month**. Every model call goes to Vertex on the paid `gcp-experiments-490306`, except the avatar's Live sessions, which run on the free-trial project `agents-prototype-deploy`. Atlas is also *hosted* there (URL `atlas-759590629307.us-central1.run.app`). The trial blocks every non-Live Gemini call and ends about 2027-03-07; move Atlas back before then. The eval judge runs on the AI Studio free tier. `adk-deploy-trail` is retired (its trial credit ran out 2026-12-07).

→ **Tools, routes, env vars, deploy commands, eval gate, and the `[[META]]` protocol: `.claude/docs/agents.md`.**

## Standalone scripts (`scripts/`)

`scripts/gen-post-pages.mjs` builds `insights/<slug>/index.html` for every post in `posts.json`, then runs `scripts/gen-sitemap.mjs` to write `sitemap.xml` (specs 103–104). The deploy workflow runs it on every push, and `/add-post` runs it locally. Asset `?v=` values are read from `index.html` or hashed from the file, never hardcoded; a re-run on unchanged inputs is byte-identical. `robots.txt` and `llms.txt` at the root are hand-written; refresh `llms.txt` when a big piece of work ships.

`scripts/add-post.mjs` fetches Open Graph metadata from a LinkedIn URL and prepends a post entry to `posts.json`. `/add-post` wraps it. `--print` previews without writing.

## Design system

All design tokens live in `assets/css/base.css :root`. **Never hardcode hex or px values**; always reference a token.

### Typography

| Token | Value | Use for |
|-------|-------|---------|
| `--font-sans` | Inter, -apple-system, system-ui | Body text, UI labels, buttons, headings |
| `--font-mono` | JetBrains Mono, SF Mono, Consolas | Code, technical labels, eyebrows (`// tag`), captions, counters, nav pill |

**Rule**: interactive UI elements (buttons, CTAs, body copy, headings) use `--font-sans`. Technical / terminal-aesthetic labels (`// 01 · act`, formula counters, code snippets) use `--font-mono`. When in doubt, use `--font-sans`.

### Colour tokens

| Token | Value | Use for |
|-------|-------|---------|
| `--bg` | `#000000` | Page background |
| `--bg-card` | `#111111` | Cards, panels |
| `--ink` | `#E5E5E5` | Primary body text |
| `--ink-muted` | `#888888` | Secondary / supporting text |
| `--ink-subtle` | `#555555` | Placeholder, disabled labels |
| `--accent` | `#00FFD1` | Cyan: primary accent, active states, links |
| `--accent-soft` | `rgba(0,255,209,0.12)` | Tinted backgrounds on accent elements |
| `--accent-glow` | `rgba(0,255,209,0.35)` | Box-shadow glows on accent elements |
| `--border` | `rgba(255,255,255,0.08)` | Subtle dividers |
| `--border-strong` | `rgba(255,255,255,0.16)` | Visible borders (cards, inputs) |
| `--danger` | `#FF5C5C` | Error / destructive / broken-wire states only |

Axis colours (`--axis-ai` = cyan, `--axis-cloud` = blue, `--axis-biz` = purple) are for the skills/trajectory visualisations. Don't use them for generic UI.

### Type scale

`--text-xs` (0.75rem) · `--text-sm` (0.875rem) · `--text-base` (1rem) · `--text-lg` (1.125rem) · `--text-xl` (1.5rem) · `--text-2xl` (2.25rem) · `--text-3xl` (3.5rem)

### Spacing scale

`--space-1` (0.25rem) through `--space-24` (6rem). Always use these, never raw px/em.

### Mobile first

Most visitors arrive from LinkedIn on a phone. Check every visible change at a 390px phone (iPhone) and on a narrow, tall foldable (Galaxy Fold 5 cover screen, about 344px wide), then on desktop, before showing it as done.

- Bars, strips and caption areas on phones stay slim, one line where possible, so the content keeps the screen.
- Diagrams and animations must still be readable at phone size. Too small to see is a bug.
- Tap targets and controls (mute, restart, next) must work on touch, in every state.

### Proportions and use of space

He flags sizing more than anything else. Before calling a UI change done, look at it at 100% zoom:

- Nothing oversized (hero text, headings, bars, panels) and nothing too small to read (diagram labels, captions, low-contrast tool lines). Sizes should sit in proportion with their neighbours.
- Use the width. On desktop, lists and cards fill the content width (2-up rows, side-by-side layouts), never a single narrow centred column with empty space either side.
- Headings in a row of cards line up with each other.
- Less text, more outcome. If a block looks dense, fix the layout (columns, spacing, grouping) before cutting content he wants kept.

### Layout: page intros span the content

A page or section intro (the one or two sentences under a page title, e.g. `.agents-sub` on `/live-agents/`, `.concepts-sub` on `/ai-labs/`) spans the **same width as the grid, cards or console below it**. Don't cap it with a narrow `max-width` (`640px`, `60ch`). The readable-measure cap (~65–75ch) is for long-form prose only, like insight post bodies and agent panel descriptions.

### Voice & copy

All user-facing text (headings, body, captions, button labels, JSON content in `content/`) reads like **a senior AI architect talking to a CTO or a hiring manager**: polished, precise vocabulary, confident, and natural. Not marketing, and not how an LLM writes.

- **No em-dashes (`—`) in copy.** They read as machine-generated. Use a comma, a period, or rephrase. (Hyphens in compound words like `purpose-built` are fine.)
- Plain sentence structure, strong word choice. Precise technical terms are welcome ("context window", "human-in-the-loop", "p95 latency"); filler isn't.
- Avoid stock LLM phrasing ("delve", "leverage", "in the realm of", "it's worth noting", "seamlessly").
- Read it back: if it sounds like marketing or a model talking, rewrite it.

### Claims and positioning

- **Numbers an interviewer would believe.** Use measured results. Label any projection as one ("projected", "up to"). Prefer percentages, "N× faster" and dollar amounts. No inflated multipliers or claims nobody could check.
- **Deloitte reads this site.** No client names, no figures that identify a client, and keep hiring calls to action low-key.
- **Lead with AI architecture.** His integration background is context, not the headline.
- Don't call his work "prototypes", and don't start every line with "Gaurav built". Talk about the use case, the solution, and the efficiency it brings to a business (cost, speed, scale, productivity).
- Avoid defensive words like "proof".
- **Readable by HR and recruiters.** Plain labels first ("specialized knowledge", not "procedural skills in markdown"). Don't invent persona names visitors won't know.
- Don't put model or vendor names in the experience where they add nothing (e.g. "powered by Gemini" in a visitor email). Name the model only when the model is the point.
- Respectful wording about people: no "ordinary employee".

## Conventions

- **Content in JSON, not HTML.** `content/` is the source of truth for all identity and project data.
- **CSS variables only. Never hardcode hex.** All tokens are defined in `:root` in `base.css`.
- **One JS module per visualization.** Each lazy-loads on IntersectionObserver entry. Honour `prefers-reduced-motion`.
- **No npm, no bundler, no build step.** CDN deps only (`defer`). If a feature needs a build step, find a simpler approach. Exception: fonts are self-hosted (spec 91). Don't add CDN font stylesheets back; a cross-origin render-blocking stylesheet costs ~1 s of first paint on phones.
- **This repo is public and its root is served by Pages.** Client material goes in the git-ignored `.private/`, never in the repo.

## Spec workflow

1. `/create-spec <step> <slug>` → `.claude/specs/<NN>-<slug>.md`
2. `/implement-spec <step>` → plan + implement
3. Verify against spec's "Definition of done"

Specs are append-only. Never rewrite an old spec; write a new one. Zero-padded numbering (`00`, `01`, …). Specs for removed features live in `.claude/specs/archive/` (see its README); don't implement from them.

**Parked follow-ups:** `.claude/specs/openitemstoaddress.md` lists what was deliberately left open after spec 98 (tracking backend deploy, Atlas quality, mobile checks). Read it before picking up that work.

## Performance budget

- FCP < 1.5s on 4G
- Total JS < 400 KB gzipped
- Lighthouse Performance ≥ 90 desktop

## Deploy

GitHub Pages from `main`. `.nojekyll` at repo root prevents Jekyll from dropping `_`-prefixed paths. `.github/workflows/deploy.yml` auto-deploys on push to `main`. It rsyncs the repo minus `.claude`, `backend`, `agents`, `resend_mcp_server`, `scripts`, `tests`, `node_modules` and every `*.md` file, then publishes `assets/img/resume.pdf` at `/resume.pdf`.

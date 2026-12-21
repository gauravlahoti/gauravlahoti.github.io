# Agents (`agents/`)

Detailed reference for the ADK agents. Linked from `CLAUDE.md`. Read this when building, evaluating, or deploying Atlas, Pulse, or RAG Lab.

Three **independent** Google ADK (agents-cli) projects. Atlas and Pulse each deploy their own Cloud Run service and keep `App(name="app")` + `agent_directory: app`; the Cloud Run service name comes from the `gcloud run deploy <name>` arg in each Makefile. Pulse stays at `min-instances=0` (its only callers are two Cloud Scheduler jobs, so a cold start on those is invisible); Atlas is `min-instances=1` — see its own entry below for why. RAG Lab is a standalone teaching agent served off-repo.

- **`agents/atlas/`** — **Atlas**, the chat-widget agent (service `atlas`). Seven live retrieval tools (`get_profile`, `get_work_history`, `get_projects`, `get_recent_posts`, `get_certifications`, `get_live_agents`, `get_site_stats`) plus two async action tools (`send_resume`, `send_note_to_gaurav`), all registered at agent level. Retrieval tools read content **live** via `app/corpus_live.py` (fetches `gauravlahoti.dev/content/*.json` with a short TTL; `app/corpus/*.json` is the offline fallback), so content edits — profile, work, projects, posts, certs, agents — reflect with NO redeploy. `get_site_stats` fetches the live question count from the resume-gate Worker. (Spec 37's frozen ADK Skills were retired in favor of live tools.) Routes: `POST /api/agent-chat` (SSE), `POST /api/agent-transcribe` (speech-to-text for the mic button, spec 48), `POST /api/agent-speak` (text-to-speech for spoken replies, spec 49), `GET /api/agent-chat/warm`, `GET /healthz`. Each has its own rate-limit bucket in `app/rate_limit.py` — `chat` 10/24h, `voice` 12/24h, `speak` 60/24h, per session and per IP-hash — so transcribing or speaking never spends a chat question. Voice models are pinned to Vertex on `gcp-experiments-490306` via `ATLAS_VERTEX_PROJECT` (not the ambient `GEMINI_API_KEY`; moved from the retired `adk-deploy-trail` 2026-12-07, spec 113): `gemini-3.5-transcribe-preview` → `gemini-3.7-flash` for STT, `gemini-3.1-flash-tts-preview` → `gemini-2.5-flash-tts` for TTS. Frontend: `assets/js/agent-widget.js`, lazy-loaded via `requestIdleCallback`, which in turn lazy-loads `agent-voice.js` (mic) and `agent-speech.js` (playback) on first use. Deployed at `--memory 512Mi --min-instances 1 --max-instances 5`. Spec 51 originally shipped `min-instances=0` plus a `portfolio-atlas-keepwarm` Cloud Scheduler job (pings `/api/agent-chat/warm` every 5 min) to dodge the ~18s cold start at effectively no cost — but named `min-instances=1` at 512Mi (~$8.70/month) as the explicit fallback if keep-warm proved unreliable. Cold starts kept recurring in practice, so Atlas now runs that fallback; a real instance is always up, so cold start is structurally impossible rather than merely unlikely. The keep-warm scheduler job was deleted 2026-10-01 (nothing left for it to warm); recreate it (GET `/api/agent-chat/warm` every 5 min) if Atlas ever goes back to `min-instances=0`. Always-on also means the in-process rate-limit buckets effectively never reset from scale-to-zero.
- **`agents/pulse/`** — **Pulse**, the ambient weekly-digest agent (service `pulse`). Routes: `POST /api/ambient/run` and `POST /api/ambient/metrics` (gated by `AMBIENT_TRIGGER_TOKEN` via the `x-internal-token` header), plus `GET /healthz`, triggered by two Cloud Scheduler jobs (`portfolio-ambient-agent` Mon/Thu 08:00, `portfolio-ambient-metrics` every 2 days). Sends one digest email via Resend MCP (Pulse v2, spec 84): visitors, chats split by mode (text / voice / avatar / live call, from `agent_interactions.reply_mode`), avatar minutes, pages and sources, LinkedIn reach, health, and a **Cost watch** read from the Worker's `GET /api/gcp-cost?view=digest` (Pulse secret `COST_MONITOR_TOKEN` = Secret Manager `cost-monitor-token`) plus Cloud Run services left at min-instances > 0 (read with Pulse's own identity). All numbers and charts are rendered deterministically in `ambient_send.py` (charts are inline CID PNGs from `charts.py`: visitor map with an India inset on India-POV boundaries, trend, donuts, spend pace). The agent (`gemini-3.8-flash`, HIGH thinking) writes only a headline, its read on the conversations, and 2 to 4 typed recommendations (problem, action, tangible and intangible benefit, effort, confidence), grounded by `get_site_performance` (PageSpeed API, needs `pagespeedonline.googleapis.com` enabled) and `get_recent_changes` (commits on `main`, so it skips what already shipped). Its Makefile has no `corpus`/`eval` targets (atlas-only). Lead-follow-up drafting (`get_pending_leads`/`mark_leads_done`) was removed 2026-08-09 — it depended on the resume-download gate, retired 2026-06-10, and had been a silent no-op tool call twice a week for two months by the time it was caught.
- **`agents/rag-lab/`** — **RAG Lab**, a standalone FastAPI agent for teaching agentic RAG with a 3D vector-space visualization (Spec 38). Deployed off-repo and reached via the `ai-labs/rag-lab/index.html` redirect to `https://agentic-rag.gauravlahoti.dev/`; not part of the Pages build.
- **Agentic Harness** (spec 94): **not in this repo.** A from-scratch Python agent harness in its own repo (`github.com/gauravlahoti/agentic-harness`, local clone `~/agentic-harness`), not ADK. It's hosted as Cloud Run service `agentic-harness` (min 0, max 1, no secrets) in **public tour mode**: read-only, keyless, a voiced replay of a recorded run. Reached via the `ai-labs/agentic-harness/index.html` redirect to `https://agentic-harness.gauravlahoti.dev/`. Deploy with `make deploy-tour` from the local clone (the voice clips are git-ignored), never `agents-cli deploy`, which would upload its `.env` key.
- **Switchboard**: **not in this repo.** An IT service desk agent in its own repo (`github.com/gauravlahoti/Switchboard`, local clone `~/Switchboard`), built on Google ADK 2.x. TypeSafe Jev (System 1) makes the typed judgments and Gemini (System 2, three tiers) reasons only where needed. Hosted as Cloud Run service `switchboard` in public tour mode: read-only, a voiced replay of recorded runs. Reached via the `ai-labs/switchboard/index.html` redirect to `https://switchboard.gauravlahoti.dev/`. Deploy from the local clone with `gcloud run deploy switchboard --source . --region us-central1 --project gcp-experiments-490306` (bump `?v=` on `static/tour/tour.js` and `tour.css` first). Its card is in `content/agents.json` (diagram `agent-portfolio/diagrams/switchboard-v1.svg`) and `content/ai-concepts.json`.

Shared helpers (`app_utils/{resume_send,telemetry,typing}.py`) are duplicated into each project (no shared package). The two copies of `resume_send.py` have drifted: pulse's is older and its `send_resume_email` is vestigial (pulse only imports `_env`, `_send_via_mcp`, `warm_mcp_server`, `record_send_failure`). **Keep `_send_via_mcp`, `warm_mcp_server`, and `record_send_failure` identical across both copies** — that is the shared send path. Pulse's `ambient_send.py::_send_to_gaurav` calls `record_send_failure("note", ...)` on failure (no `session_id` — an ambient run has no visitor to attribute it to); this covers the digest's own send failures, which had no durable record at all before 2026-08-09.

### Injecting session context into a tool without exposing it to the model

**Note emails (spec 111).** A confirmed `send_note_to_gaurav` sends two emails, nobody CC'd: a private briefing to Gaurav (Reply-To the visitor) with the message, "Atlas's read" (one `gemini-3.6-flash` JSON call in `app_utils/note_brief.py`, 6s cap: suggested next step + what they asked) and the visit facts from the Worker's `GET /api/note-context`; then a confirmation to the visitor with 2-3 "while you wait" pages picked by id from an allowlist built from the live corpus (`build_allowlist`), so the model can never write a URL. Either AI part failing just drops that section. Templates: `app_utils/note_emails.py`; preview: `uv run python app/dev_scripts/preview_note_emails.py <dir>`. Voice and avatar notes get the chat through `note_send.set_history_provider` (registered in `api.py`), since `live_brain.ToolDispatcher` has no ToolContext.

`send_resume`/`send_note_to_gaurav` (`agents/atlas/app/tools.py`) take a `tool_context:
ToolContext` parameter (from `google.adk.tools.tool_context`) alongside the LLM-visible args,
and read `tool_context.session.id` to get the real session id — never something the model
supplies. Verified live (both via schema introspection and an actual tool call): ADK detects
the `ToolContext` type annotation and excludes it entirely from the generated function-call
schema, regardless of its position among the other parameters — the model never sees it exists,
can't set it, and doesn't need to. This is the pattern to reach for any time a tool needs
caller-side context (session id, request metadata) that must not be model-controlled; don't
invent a side-channel (contextvars, module globals) when this exists.

**Avatar answers (spec 70).** With `ATLAS_LIVE_BRAIN=1` on the Cloud Run service, an Avatar-mode question is answered by one `gemini-3.8-live` session (`app/live_brain.py`) instead of 3.6-flash writing a script for the avatar: same eleven tools, a speech-specific instruction, same SSE events. `POST /api/agent-live/warm` (bucket `live_warm`) opens a visitor's session while they type, which makes the first word ~1.5s sooner. Switch it with `gcloud run services update atlas --region us-central1 --project gcp-experiments-490306 --update-env-vars ATLAS_LIVE_BRAIN=1` (or `=0` to roll back); `make deploy` uses `--update-env-vars`, so a redeploy keeps whatever is set. Each turn logs one `live-avatar:` line (warm, first word ms, tools, spoken seconds, cost).

**Avatar conversation (spec 71).** With `ATLAS_LIVE_CONVO=1`, Avatar mode shows **Start conversation**: `WS /api/agent-live` holds one `gemini-3.8-live` session for a hands-free conversation (mic in as 16 kHz PCM16 frames, the model's own voice activity detection takes turns, talking over the avatar interrupts it). Each turn is charged to the `avatar` bucket only (spec 72: avatar turns, typed or spoken, never spend a `chat` question, so a visitor out of avatar is handed to Voice with every chat question left) and logged as a `live-convo:` line; conversations end after 5 min or 60 s of silence (`--timeout 900` on the service covers them). Switch with `--update-env-vars ATLAS_LIVE_CONVO=1` (`=0` hides nothing but refuses new conversations; push-to-send avatar is unaffected).

## Outbound email: retries, warming, and failure signals

The `resend-mcp-server` runs at `min-instances=0`, so a send can land while it is cold. See the readiness contract in `.claude/docs/backend.md` for the server side. On the agent side:

- **`_send_via_mcp` retries transport failures** — 3 attempts, ~1s/4s backoff, bounded by a hard `_MCP_TOTAL_BUDGET_S` (32s) because this runs inside a streaming chat turn with a visitor waiting.
- **It does NOT retry a tool-level rejection** (`result.isError`). That is Resend refusing the message; re-sending could deliver the same email twice.
- `_MCP_TIMEOUT_S` is now actually applied (passed to `streamablehttp_client(timeout=…)` and `ClientSession(read_timeout_seconds=…)`). It used to be declared and never referenced, leaving the MCP call with no timeout at all.
- **`warm_mcp_server()`** wakes the MCP service ahead of need: Atlas from `/api/agent-chat/warm`, Pulse before its ambient cycle.
- **Intermediate retries log at WARNING; only the final give-up logs `EMAIL_SEND_FAILED` at ERROR.** That marker is what the Cloud Monitoring alert policy matches, so a transient that recovers must not emit it.
- Failures are recorded to D1 via `POST /api/send-fail` (`record_send_failure`).

### A failed turn must not be logged as `ok`

`agents/atlas/app/api.py` reads `function_response` parts and collects any action tool that returned `ok=false` into `tool_failures`, then sets the audit-log `status` to `"error"` with the tool's code in `errorMessage`.

This matters more than it looks: the audit row previously recorded only tool *names and args*, never results, so a failed send was stored as `status = "ok"`. Pulse's digest counts errors with `WHERE status != 'ok'`, so it printed "✓ No errors this window" while sends were failing. The status is applied **after** the `[[META]]` block is parsed and emitted, so a failed send still gets its citations, chips, and CTA.

Pulse's `/api/ambient/run` likewise returns **500** when the digest email failed, so the Cloud Scheduler job goes red instead of reporting a successful run that delivered nothing.

## ⚠️ Critical — do not hand-edit

Do NOT hand-edit `pyproject.toml [tool.agents-cli]` or `App(name="app")` — the CLI owns those. `pyproject.toml [project].name` stays `portfolio-agent` in both so `uv.lock --frozen` (and the Docker build) match; project identity is the `agents-cli-manifest.yaml` `name` (`atlas`/`pulse`).

## Commands (from `agents/atlas/` or `agents/pulse/`)

| Task | Command |
|------|---------|
| Local dev (FastAPI) | `make dev` (atlas `:8000`, pulse `:8001`) |
| One-shot smoke test | `agents-cli run "your prompt"` |
| Lint | `make lint` |
| Eval gate (atlas only, before deploy) | `make eval` — agent under test on Vertex (gcp-experiments-490306), grading judge on the AI Studio free tier (spec 113); `make eval-quick` for a cheap 2-case check |
| Refresh corpus (atlas only) | `make corpus` — **before every atlas deploy**; syncs `../../content/*.json` → `app/corpus/` |
| Deploy | `make deploy` (atlas → `atlas`; pulse → `pulse`). Sets the full env/secret set inline. |

## Post-deploy steps

- After deploying **atlas**: update `content/profile.json` (`links.agentApi`, `links.agentWarm`) and `index.html` CSP `connect-src` with the new Cloud Run URL.
- After deploying **pulse**: repoint the two Cloud Scheduler jobs (`gcloud scheduler jobs update http … --uri=…`).

## Pulse Cloud Scheduler jobs (region `us-central1`)

| Job | Schedule | Route | Effect |
|-----|----------|-------|--------|
| `portfolio-ambient-agent` | Mon/Thu 08:00 IST | `POST /api/ambient/run` | Full LLM cycle: visitor stats + insights + one dashboard email |
| `portfolio-ambient-metrics` | every 2 days 08:00 IST | `POST /api/ambient/metrics` | Scrape LinkedIn engagement → D1 `post_metrics` (no LLM, no email) |

Both jobs send `AMBIENT_TRIGGER_TOKEN` in the `x-internal-token` header. Pulse URL: `https://pulse-593919045544.us-central1.run.app`.

**Run ad-hoc:** force the job (reuses its URI + token, no secret handling) — `gcloud scheduler jobs run <job> --location=us-central1`. The `/refresh-post-metrics` and `/run-ambient-digest` slash commands wrap this. Pulse has `min-instances=0`, so the first call cold-starts (uv build); verify completion via Cloud Run logs filtered on the request URL. Post-metrics are read by the site from the Worker (`profile.links.metricsApi`), **not** the Pages domain.

## Environment variables

See each `.env.example`. Common to both: `AGENT_LOG_URL`, `AGENT_LOG_TOKEN`, `RESEND_MCP_URL`, `MCP_CALLER_TOKEN`, `RESEND_FROM_ADDRESS`, `NOTE_FROM_ADDRESS`, `GAURAV_CONTACT_EMAIL`. Atlas-only: `ALLOW_ORIGINS`, `RESUME_PDF_URL`, `CORPUS_LIVE_*`, plus a vestigial `GEMINI_API_KEY` secret its model code no longer reads. Pulse-only: `AMBIENT_TRIGGER_TOKEN`. All secrets come from Secret Manager.

**Both agents call Vertex AI on `gcp-experiments-490306` via ADC, not an AI Studio key** (moved from `adk-deploy-trail` 2026-12-07, spec 113; Atlas's avatar Live sessions use `agents-prototype-deploy`, `AVATAR_VERTEX_PROJECT`). Atlas forces it in `FallbackGemini.api_client` (`ATLAS_VERTEX_PROJECT`); Pulse sets it at import in `app/agent.py` (`PULSE_VERTEX_PROJECT`). Pulse used to prefer `GEMINI_API_KEY` when present and was cut over 2026-09-21, because the shared AI Studio spend cap throttled the digest. The Cloud Run runtime service account (`593919045544-compute@developer.gserviceaccount.com`, in the hosting project `gcp-experiments-490306`) used to hold `roles/aiplatform.user` **on `adk-deploy-trail`**; that cross-project grant is no longer used. Whichever service account runs an agent now needs `roles/aiplatform.user` on `gcp-experiments-490306` (Atlas's on `agents-prototype-deploy` too, for the avatar); without it every model call fails with a `403`.

## Ingress: route allowlists (Atlas spec 85, Pulse spec 101)

`get_fast_api_app()` registers ADK's whole developer surface (`/run_sse`, `/builder/save`, session CRUD, evals, `/docs`, dev UI, the `/run_live` websocket), and Atlas is `--allow-unauthenticated`. So `app/route_allowlist.py` is outermost ASGI middleware that 404s every `(method, path)` not in `ALLOWED_ROUTES` (the `/api/*` routes, their `OPTIONS` preflight, and `GET /healthz`) and refuses every websocket not in `ALLOWED_WEBSOCKETS`. **A new route in `api.py` must be added there, or it 404s in prod.** `tests/unit/test_route_allowlist.py` fails if you forget. `ATLAS_DEV_ROUTES=1` opens everything for local dev, evals and the integration suite only; `make deploy` removes it from the service.

Pulse has the same middleware (`agents/pulse/app/route_allowlist.py`) with a shorter list: `POST /api/ambient/run`, `POST /api/ambient/metrics` (the two Cloud Scheduler jobs) and `GET /healthz`. No browser calls Pulse, so there's no preflight entry, and every websocket is refused. The flag is `PULSE_DEV_ROUTES=1`.

Atlas live-corpus (`app/corpus_live.py`): `CORPUS_LIVE_BASE` (default `https://gauravlahoti.dev`), `CORPUS_LIVE_TTL` (default `60`s), `CORPUS_LIVE_OFF` (`"1"` = bundled corpus only, no live fetch).

## `[[META]]` block

Every agent reply ends with `[[META]]…[[/META]]` carrying `citations`, `suggestions`, and optional `cta`. `_stream_agent` strips it from the stream, validates citation URLs against `_ALLOWED_CITE_HOSTS`, and re-emits as SSE events (`citations`, `suggestions`, `cta`) before `done`. Widget renders `[N]` superscripts post-stream, a chip row, and a CTA button. `[[META]]`/`[[/META]]` are stripped from user input in `before_model_callback` as injection defense. CTA copy lives in `profile.agentCopy`; transparency modal copy in `profile.agentExplainer`.

## Atlas guardrails (`agents/atlas/app/guardrails.py`)

Three ADK callbacks, all deterministic. No LLM-as-judge — at portfolio traffic
levels, regex is the honest choice. Gemini's own safety filters are `OFF`
(`agent.py`), so these are the only filters in the path.

| Callback | Does |
|---|---|
| `before_model_callback` | 1000-char cap on the user message, prompt-injection short-circuit, `[[META]]` sentinel strip, stashes `contact_intent` |
| `after_model_callback` | Strips non-allowlisted URLs, redacts Gaurav's email without contact-intent, rewrites hallucinated `/resume.pdf`-style paths |
| `before_tool_callback` | Content check on `send_note_to_gaurav`'s `message` (spec 46) |

### `before_tool_callback` — note content (spec 46)

Atlas talks about Gaurav's work; it does not do work for visitors. A visitor
once talked it into writing a Python function and mailing it to Gaurav, which
is what this exists to stop. `instruction.py`'s `# Hard limit` section makes
the model refuse; this callback is the layer that holds when the prompt is
talked around.

It guards `send_note_to_gaurav` only. Returning a dict from a
`before_tool_callback` **skips the tool entirely** and uses the dict as the
tool result, so a blocked note never reaches Resend and never writes a row to
the note rate-limit ledger. The dict uses the same `{ok, code, message}` shape
`note_send.py` returns, so `api.py` needs no special case.

Two block conditions, both returning `code="unsupported_content"`:
`looks_like_code(message)` and `len(message) > 2000`.

`_CODE_SHAPE_PATTERNS` is **structural, never lexical** — a note that merely
mentions Python, Terraform, SQL or Java is the normal case for a recruiter and
must pass through. Only code *shape* (a `def`, a fence, `SELECT … FROM`, an
arrow function, `return a + b`) trips it. `tests/unit/test_note_guardrail.py`
holds both halves; the false-positive half is the one that matters most.

### Audit statuses

`agent_interactions.status` values set outside the normal `ok`/`error` path:

| Status | Set when |
|---|---|
| `injection_blocked` | `before_model_callback` matched `_INJECTION_RE` |
| `too_long` | user message over 1000 chars |
| `scope_blocked` | every failed tool result carried `unsupported_content` |

All three are non-`ok`, so `daily_stats` counts them like errors. `api.py`
keeps `scope_blocked` distinct from `error` so a working guardrail doesn't read
as a broken send in Pulse's digest.

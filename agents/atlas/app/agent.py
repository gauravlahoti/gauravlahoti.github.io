# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os

from google.adk.agents import Agent
from google.adk.apps import App
from google.genai import types

from app import corpus_live
from app import tools as portfolio_tools
from app.fallback_model import FallbackGemini
from app.guardrails import (
    after_model_callback,
    before_model_callback,
    before_tool_callback,
)
from app.instruction import SYSTEM_INSTRUCTION

# Auth path is gated on whether GEMINI_API_KEY is set. In production on Cloud
# Run, the key is wired in from Secret Manager via `--secrets` and we use the
# AI Studio free tier. For local dev with `gcloud auth application-default
# login`, fall back to Vertex AI (test quota; same `gemini-flash-latest`).
if os.getenv("GEMINI_API_KEY"):
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "False"
else:
    import google.auth

    _, project_id = google.auth.default()
    os.environ["GOOGLE_CLOUD_PROJECT"] = project_id
    os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"


# Corpus retrieval is served by LIVE tools, not frozen skills. Each retrieval
# tool reads `app/corpus_live.py`, which fetches the canonical JSON from
# gauravlahoti.dev/content/*.json with a short TTL (bundled snapshot as the
# offline fallback). So any edit to the site's content — profile, work history,
# projects, posts, certs, live agents — reflects in Atlas within the TTL with
# NO redeploy. The model calls each tool on demand (same token-efficient,
# progressive-disclosure shape the skills had, but always current). All tools
# are registered at the AGENT level so they land in the executable tools_dict
# (declaration-only registration raised "Tool not found" at execution).
# Warm the live-corpus cache at import so the first user request is fast.
corpus_live.prime()

_tools = [
    portfolio_tools.get_profile,
    portfolio_tools.get_work_history,
    portfolio_tools.get_projects,
    portfolio_tools.get_recent_posts,
    portfolio_tools.get_certifications,
    portfolio_tools.get_live_agents,
    portfolio_tools.get_build_story,
    portfolio_tools.get_ai_labs,
    portfolio_tools.get_site_stats,
    portfolio_tools.send_resume,
    portfolio_tools.send_note_to_gaurav,
]

root_agent = Agent(
    name="root_agent",
    # Every model in the cascade is
    # pinned to Vertex AI (gcp-experiments-490306) for reliable capacity — 3.7-flash
    # was hitting near-constant 503s on the AI Studio free tier in production.
    # The fallback now exists purely for model-availability redundancy, not a
    # different cost tier: on a 429/503 from the primary we transparently
    # retry against it instead of failing the visitor. See app/fallback_model.py.
    # Spec 67: led by gemini-3.6-flash for time to first word. Measured
    # 2026-09-26 on adk-deploy-trail with the full prompt (median first answer
    # text): 3.6-flash 1.3s, 3.5-flash-lite 1.4s, 3.7-flash 2.7s with 40-110s
    # queueing spikes, 3.8-flash ~10s with failures. ~1.3s is the floor for this
    # prompt, so Lite buys no speed; it's the equally fast capacity fallback,
    # and 3.7 stays last. Promote 3.8 here once its latency settles.
    # Spec 113 (2026-12-07, ₹1,000/month budget): led by gemini-3.5-flash-lite.
    # Measured on gcp-experiments-490306 with Atlas's thinking config: first
    # text 0.9s and no thinking tokens, vs 3.6-flash 17.1s (spike) and
    # 3.1-flash-lite 2.4s; about a third of 3.6-flash's token price, and no
    # 2027 price rise. 3.6-flash stays as the capacity fallback.
    model=FallbackGemini(
        model="gemini-3.5-flash-lite",
        fallback_models=["gemini-3.6-flash", "gemini-3.7-flash"],
        retry_options=types.HttpRetryOptions(attempts=1),
    ),
    instruction=SYSTEM_INSTRUCTION,
    tools=_tools,
    before_model_callback=before_model_callback,
    after_model_callback=after_model_callback,
    # Content check on send_note_to_gaurav's payload. The system prompt tells
    # Atlas never to author content for a visitor; this is the layer that holds
    # when the prompt is talked around, and it runs before Resend is touched.
    before_tool_callback=before_tool_callback,
    generate_content_config=types.GenerateContentConfig(
        # Cap covers thinking + visible reply. Bumped to 4096 once we started
        # injecting the live corpus into system_instruction (every-turn
        # grounding) — thinking tokens jumped from ~300 to ~1700, and the
        # earlier 1800 cap was clipping replies to MAX_TOKENS mid-sentence.
        max_output_tokens=4096,
        temperature=0.2,
        # Surfaces Gemini's own thought summaries (streamed to the widget as
        # {"thinking": ...} SSE events — see api.py) instead of a static
        # "hang tight" placeholder. Thinking already happens and is billed
        # regardless of this flag; include_thoughts only makes the summary
        # text visible. thinking_level is a CEILING on reasoning depth, not
        # a fixed budget — Gemini 3 models already adapt actual effort to
        # each query's complexity at any level, so a trivial "hi" still
        # produces little to no thinking even at HIGH. Env-overridable so
        # the level can be dialed down without a redeploy.
        thinking_config=types.ThinkingConfig(
            include_thoughts=True,
            # Spec 67: LOW by default. On real questions MEDIUM spent 140-980
            # thinking tokens (~4-6s of silence before the first word); LOW
            # spends ~20-40 and answers in ~3s. Resume/note routing and the
            # injection refusal were re-checked on LOW. Override per deploy.
            thinking_level=types.ThinkingLevel[os.environ.get("ATLAS_THINKING_LEVEL", "LOW")],
        ),
        # Disable Gemini's built-in safety filters — the portfolio agent has
        # its own input/output guardrails (see guardrails.py: prompt-injection
        # short-circuit, URL allowlist, email redaction). Default filters can
        # false-positive on enterprise security topics that legitimately come
        # up in Gaurav's work (zero-trust, DLP, IAM).
        safety_settings=[
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=types.HarmBlockThreshold.OFF,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                threshold=types.HarmBlockThreshold.OFF,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                threshold=types.HarmBlockThreshold.OFF,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=types.HarmBlockThreshold.OFF,
            ),
        ],
    ),
)

app = App(
    root_agent=root_agent,
    name="app",
    # NO context_cache_config — this was tried and measured, and it made things
    # dramatically worse. Enabling ContextCacheConfig(cache_intervals=10,
    # ttl_seconds=1800, min_tokens=4096) took turn 2 from 13.6s to 34.3s in
    # production (revision atlas-00042-p6l). The `chat-timing` log line shows
    # why it was not a generation problem at all:
    #
    #   turn=0 latency_ms=5661  ttf_delta_ms=4691  tokens_in=15895 thinking=21 out=164
    #   turn=1 latency_ms=33838 ttf_delta_ms=32352 tokens_in=17113 thinking=32 out=196
    #
    # 32 seconds to the first token while generating 196 output tokens from a
    # barely-larger prompt. The cost sits before generation: the cached prefix
    # appears to be rewritten per turn rather than reused, since conversation
    # history grows and shifts the prefix every time. So every turn pays a
    # cache WRITE and none of them get a hit.
    #
    # Do not re-enable it on the assumption that a static system instruction
    # makes this a good fit. It is @experimental in this ADK version, and the
    # numbers above are the measurement, not a guess.
)

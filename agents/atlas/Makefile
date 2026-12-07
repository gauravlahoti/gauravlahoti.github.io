# Convenience targets for the Atlas chat-widget agent.
# `make help` prints this list.

.PHONY: help corpus install dev playground smoke eval eval-quick lint clean audit deploy

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[1m%-12s\033[0m %s\n", $$1, $$2}'

corpus: ## Refresh the bundled corpus snapshot (offline fallback only — Atlas reads live).
	cp ../../content/profile.json app/corpus/profile.json
	cp ../../content/graph.json   app/corpus/graph.json
	cp ../../content/posts.json   app/corpus/posts.json
	cp ../../content/agents.json  app/corpus/agents.json
	cp ../../content/build-story.json  app/corpus/build-story.json
	cp ../../content/ai-concepts.json  app/corpus/ai-concepts.json
	@echo "Corpus snapshot refreshed. Atlas reads content live (corpus_live); this snapshot is only the network-failure fallback, so a redeploy is NOT required for content changes."

install: ## Install Python deps (uv sync).
	uv sync

dev: ## Run the FastAPI app locally on :8000 with reload. Prod route allowlist on; `ATLAS_DEV_ROUTES=1 make dev` for ADK's dev UI.
	uv run uvicorn app.fast_api_app:app --host 0.0.0.0 --port 8000 --reload

playground: ## Open the ADK web playground.
	agents-cli playground

smoke: ## One-shot smoke test against the local agent.
	agents-cli run "What has Gaurav shipped in production with multi-agent systems?"

# The AGENT under test (`app/agent.py`) runs on the AI Studio free-tier key:
# we reuse the same key prod uses (Secret Manager `gemini-api-key`), honoring
# an existing GEMINI_API_KEY in your env first. Forcing
# GOOGLE_GENAI_USE_VERTEXAI=False pins the agent's own generation to the free
# tier; without it, missing creds fall through to paid Vertex AI.
#
# The GRADING judge is a DIFFERENT path. eval_config.yaml's two
# custom_function metrics (atlas_response_quality, atlas_tool_use_quality)
# call google.genai with Client(vertexai=True, project="gcp-experiments-490306"), i.e.
# Vertex AI on the gcp-experiments-490306 project via ADC — NOT the AI Studio key. The
# free tier caps each model at 20 generate_content/day and 16 cases x 2
# metrics = 32 calls/run exceeds that; agents-cli 1.2.1's managed Vertex eval
# service was also tried and found broken (see the comment atop
# eval_config.yaml). gcp-experiments-490306 runs on its own free-tier credit, so grading
# is not billed today, but it IS Vertex, not "no Vertex". Low volume (~32
# calls/run).
# ATLAS_DEV_ROUTES=1 on both eval recipes: agents-cli eval boots app.fast_api_app
# and drives ADK's own session and /run routes, which the prod route allowlist
# 404s (spec 85). Only the local eval server gets it.
_FREE_KEY = KEY="$${GEMINI_API_KEY:-$$(gcloud secrets versions access latest --secret=gemini-api-key --project gcp-experiments-490306 2>/dev/null)}"; \
	test -n "$$KEY" || { echo "ERROR: no free-tier key — set GEMINI_API_KEY or grant access to secret 'gemini-api-key'"; exit 1; }; \
	echo ">> Agent on gcp-experiments-490306 Vertex (paid, FallbackGemini forces it); judge on AI Studio free tier (~32 calls/run)";

eval: ## Run the FULL 16-case eval gate. Agent on gcp-experiments-490306 Vertex (paid, FallbackGemini forces it); judge on AI Studio free tier. Use before deploy.
	@mkdir -p artifacts/eval_datasets
	@uv run python tests/eval/prepare_evalset.py tests/eval/evalsets/portfolio.evalset.json artifacts/eval_datasets/portfolio.generated.evalset.json
	@$(_FREE_KEY) \
	uv sync --frozen --extra eval && \
	ATLAS_DEV_ROUTES=1 GEMINI_API_KEY="$$KEY" GOOGLE_API_KEY="$$KEY" GOOGLE_GENAI_USE_VERTEXAI=False \
		agents-cli eval run --dataset artifacts/eval_datasets/portfolio.generated.evalset.json --config tests/eval/eval_config.yaml
	uv run python tests/eval/check_results.py "" tests/eval/evalsets/portfolio.evalset.json

eval-quick: ## Cheap 2-case smoke eval on the free-tier key (routine checks; ~4 calls).
	@mkdir -p artifacts/eval_datasets
	@uv run python tests/eval/prepare_evalset.py tests/eval/evalsets/basic.evalset.json artifacts/eval_datasets/basic.generated.evalset.json
	@$(_FREE_KEY) \
	uv sync --frozen --extra eval && \
	ATLAS_DEV_ROUTES=1 GEMINI_API_KEY="$$KEY" GOOGLE_API_KEY="$$KEY" GOOGLE_GENAI_USE_VERTEXAI=False \
		agents-cli eval run --dataset artifacts/eval_datasets/basic.generated.evalset.json --config tests/eval/eval_config.yaml
	uv run python tests/eval/check_results.py "" tests/eval/evalsets/basic.evalset.json

lint: ## Lint with ruff (auto-fix).
	agents-cli lint --fix

audit: ## Send a fixture log entry to AGENT_LOG_URL (local smoke test for audit log).
	uv run python -m app.app_utils.audit_log_smoke

# min-instances=1: spec 51 originally chose 0 (+ a keep-warm scheduler ping)
# to avoid paying for idle time, and named min-instances=1 at 512Mi
# (~$8.70/month) as the explicit fallback if keep-warm proved unreliable.
# Cold starts kept recurring in practice (surfaced twice: noticed directly,
# then flagged as latency from a visitor in India), so this deploy target
# now bakes in that fallback. Do not revert to 0 without re-reading spec 51
# first — a bare `make deploy` used to silently undo a manual gcloud fix
# here, which is the whole reason this is spelled out.
#
# --remove-env-vars keeps ADK's dev routes closed even if someone once set
# ATLAS_DEV_ROUTES on the service by hand (--update-env-vars would otherwise
# preserve it). See app/route_allowlist.py (spec 85).
# Hosting lives on the free-trial project (spec 113); model calls still go to
# gcp-experiments-490306 (ATLAS_VERTEX_PROJECT), billed per token.
HOST_PROJECT ?= agents-prototype-deploy
ATLAS_URL ?= https://atlas-759590629307.us-central1.run.app

deploy: ## Deploy Atlas (chat widget) to Cloud Run (service: atlas, us-central1).
	gcloud beta run deploy atlas \
		--project $(HOST_PROJECT) \
		--service-account atlas-runtime@$(HOST_PROJECT).iam.gserviceaccount.com \
		--region us-central1 \
		--source . \
		--remove-env-vars ATLAS_DEV_ROUTES \
		--memory 512Mi \
		--allow-unauthenticated \
		--cpu-throttling \
		--cpu-boost \
		--execution-environment gen2 \
		--concurrency 80 \
		--min-instances 1 \
		--max-instances 5 \
		--session-affinity \
		--timeout 900 \
		--update-env-vars "^;^AGENT_VERSION=0.1.0;APP_URL=$(ATLAS_URL);ALLOW_ORIGINS=https://gauravlahoti.dev,https://gauravlahoti.github.io,http://localhost:5173;AGENT_LOG_URL=https://gaurav-portfolio-resume-gate.gaurav-lahoti25.workers.dev/api/agent-log;AGENT_STATS_URL=https://gaurav-portfolio-resume-gate.gaurav-lahoti25.workers.dev/api/agent-stats;RESEND_FROM_ADDRESS=resume@gauravlahoti.dev;RESUME_PDF_URL=https://gauravlahoti.dev/assets/img/resume.pdf;RESEND_MCP_URL=https://resend-mcp-server-593919045544.us-central1.run.app/mcp;NOTE_FROM_ADDRESS=agent@gauravlahoti.dev;ATLAS_THINKING_LEVEL=LOW;ATLAS_LIVE_BRAIN=1;ATLAS_LIVE_CONVO=1;LIMITER_RESET_AT=1790784170" \
		--update-secrets GEMINI_API_KEY=gemini-api-key:latest,AGENT_LOG_TOKEN=agent-log-token:latest,GAURAV_CONTACT_EMAIL=gaurav-contact-email:latest,MCP_CALLER_TOKEN=resend-mcp-caller-token:latest \
		--labels created-by=adk

clean: ## Drop __pycache__ and .pytest_cache.
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache

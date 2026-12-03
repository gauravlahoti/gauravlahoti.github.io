# CLAUDE.md: Switchboard Lab (redirect stub)

Guidance for the **Switchboard** entry under `ai-labs/`. This is a redirect stub, not a lab
implementation. The repo-wide rules in the root `CLAUDE.md` still apply.

## What it is

`ai-labs/switchboard/index.html` redirects to `https://switchboard.gauravlahoti.dev/`, a voiced
guided tour of an IT service desk agent that splits work between a fast System 1 model (TypeSafe
Jev) and a slow System 2 model (Gemini). The code lives in its **own repository**,
`github.com/gauravlahoti/Switchboard` (local clone `~/Switchboard`). Nothing here renders the lab.

## Hosting

| | |
|---|---|
| Service | Cloud Run `switchboard`, `gcp-experiments-490306`, us-central1 |
| Domain | `switchboard.gauravlahoti.dev` |
| Deploy | from `~/Switchboard`: `gcloud run deploy switchboard --source . --region us-central1 --project gcp-experiments-490306` |

- Deploy from the local clone. Bump the `?v=` on `static/tour/tour.js` and `tour.css` in
  `static/index.html` first, or browsers keep the old files.

## Where it shows up in this repo

- Card on `/ai-labs/`: `content/ai-concepts.json` (`id: switchboard`, `internal: false`).
- Row on `/live-agents/`: `content/agents.json` (`id: switchboard`), diagram
  `agent-portfolio/diagrams/switchboard-v1.svg`. Its step circles follow the seven `steps` there.
- New domain: update both URLs in `index.html` and the `links` in `agents.json`.

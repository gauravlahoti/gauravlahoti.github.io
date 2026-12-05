---
name: portfolio-content-update
description: Use when the user wants to update bio, add/remove a role, swap the resume PDF, change Topmate or social links, or add a new project to the portfolio site. Walks through editing the right JSON file (profile.json, graph.json) and the matching media in assets/img/ so spec implementations don't break. Examples - "update my bio", "add a new role at Anthropic", "the resume changed", "change my Topmate URL", "add a project I just shipped".
---

# Portfolio content update

The portfolio site is content-driven by JSON files under
`content/`. Updating the user's information should never
require touching HTML, CSS, or JS code. This skill is the
checklist for doing that cleanly.

## Where each thing lives

| What                          | File                             | Notes                              |
|-------------------------------|----------------------------------|------------------------------------|
| Name, title, tagline, bio     | `content/profile.json`    | Top-level fields                   |
| Topmate / LinkedIn / GitHub   | `content/profile.json`    | `links` object                     |
| Email                         | `content/profile.json`    | `links.email`                      |
| Stats (years, projects)       | `content/profile.json`    | `stats` object                     |
| Skills list (bento card)      | `content/profile.json`    | `skills` array                     |
| Education / certifications    | `content/profile.json`    | arrays                             |
| Career graph (companies, projects, skills, edges) | `content/graph.json` | nodes + edges                      |
| Cert badges (images)          | `assets/img/badges/<slug>.png`   | one per certification              |
| Resume PDF                    | `assets/img/resume.pdf`          | replace file in place              |
| OG image                      | `assets/img/og-image.jpg`        | 1200×630 PNG                       |
| Favicon                       | `assets/img/favicon.svg`         | SVG with project tokens            |

## Workflow

### Updating bio / links

1. Open `content/profile.json`.
2. Edit the relevant field.
3. Validate the JSON parses (`python3 -m json.tool < profile.json`).
4. Refresh the local site to confirm.

### Adding a project

`graph.json` is not drawn as a graph any more. It feeds Atlas, the chat
widget and WebMCP, so a project node is how Atlas learns about the work.
(This replaces the old `/add-project` command.)

1. Slug: lowercase kebab-case, max 40 chars. If a node with that `id`
   exists, ask whether to update it instead.
2. Ask once for: display name, year, one-line description, the company
   node it belongs to, and the stack (skills that already exist as nodes).
3. Append `{ id, type: "project", label, year, description }` to
   `nodes`, then edges project → company and project → each skill. A
   skill that isn't a node yet gets added first as `type: "skill"`.
4. Report `graph.json: +1 node, +<n> edges`. Don't commit.

A project that should also show as a case study goes in
`content/selected-work.json` (spec 100), and a live agent goes in
`content/agents.json` (see "Adding an agent or lab that lives in
another repo" in `ai-labs/CLAUDE.md`).

### Adding a new role at a new company

1. Add a `company` node to `graph.json` with `id` matching the
   slug.
2. Add edges from existing project nodes to the new company if
   relevant.
3. Update `profile.stats.yearsInAi` if applicable.

### Replacing the resume

1. Drop the new PDF at `assets/img/resume.pdf` (same path).
2. The deploy workflow publishes it at `/resume.pdf`, which every
   Resume link points to. No code change needed.
3. Keep the role names and dates the same as on LinkedIn. Before
   shipping, show Gaurav what changed on the resume.

### Replacing the OG image

1. Generate a 1200×630 PNG with the user's name + tagline +
   accent.
2. Save as `assets/img/og-image.jpg`.
3. Optionally, also bump the `og:image` query string in
   `index.html` (`?v=2`) to bust social-platform caches.

## Validation checklist

After any update:

- [ ] All edited JSON files parse (`python3 -m json.tool`).
- [ ] Local server (`python3 -m http.server 5173`) shows the
      change. Give Gaurav the exact URL, on desktop and a phone width.
- [ ] No console errors.
- [ ] Lighthouse Performance still ≥ 90.
- [ ] Copy follows "Claims and positioning" in the root `CLAUDE.md`.
- [ ] Atlas picks up content changes from the live site about a minute
      after `/publish`. No Atlas redeploy is needed.

## What NOT to do

- Don't put copy in HTML or JS strings. If a spec template
  references content directly, fix the spec first.
- Don't rename JSON fields without searching the JS modules
  that consume them.
- Don't commit and push at the same time as content updates
  unless `/publish` checks pass.

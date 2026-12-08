// trajectory.js — vertical career timeline. Three company blocks with
// nested role rows; left rail draws itself in cyan as the user scrolls.
//
// Contract: initTrajectory(root, profile) → { destroy, highlightSkill }

import { spanLabel, companyLabel } from "./tenure.js";

const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

export function initTrajectory(root, profile) {
    if (!root || !profile || !Array.isArray(profile.experience)) {
        return { destroy() {}, highlightSkill() {} };
    }

    const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isNarrow = matchMedia("(max-width: 767px)").matches;
    const gsap = window.gsap;
    const ScrollTrigger = window.ScrollTrigger;
    const triggers = [];
    let resizeObserver;

    /* ---------- render company tiles ---------- */

    root.replaceChildren();
    // Most-recent company first (LinkedIn-style). Source JSON stays chronological
    // so other consumers (agent corpus, etc.) aren't affected.
    const companies = [...profile.experience].reverse();
    const companyEls = companies.map(co => renderCompany(co));
    companyEls.forEach(({ li }) => root.appendChild(li));

    /* ---------- spec 114: compact by default ----------
       One card per firm (the latest role), earlier roles named on one line
       under it. The toggle after the list opens the full timeline. */

    const section = root.closest("#career");
    const earlierTiles = companyEls.flatMap(({ roleEls }) => roleEls.filter(r => r.classList.contains("is-earlier")));
    const totalRoles = companyEls.reduce((n, { roleEls }) => n + roleEls.length, 0);
    let toggleBtn = null;
    if (section && earlierTiles.length) {
        section.setAttribute("data-compact", "");
        toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "trail-toggle";
        toggleBtn.setAttribute("aria-controls", root.id || "");
        toggleBtn.setAttribute("aria-expanded", "false");
        toggleBtn.textContent = `Show all ${totalRoles} roles`;
        toggleBtn.addEventListener("click", () => setCompact(!section.hasAttribute("data-compact")));
        root.after(toggleBtn);
    }

    function setCompact(compact) {
        if (!section || !toggleBtn) return;
        section.toggleAttribute("data-compact", compact);
        toggleBtn.setAttribute("aria-expanded", String(!compact));
        toggleBtn.textContent = compact ? `Show all ${totalRoles} roles` : "Show fewer roles";
        if (!compact && gsap && !reduceMotion) {
            gsap.fromTo(earlierTiles, { opacity: 0, y: 16 }, {
                opacity: 1, y: 0, duration: 0.45, stagger: 0.05, ease: "power3.out",
                clearProps: "opacity,transform",
            });
        }
        window.dispatchEvent(new CustomEvent("portfolio:trajectory-remeasure"));
    }

    /* ---------- build station list (one per company) ---------- */

    const stationsRoot = document.querySelector("[data-trail-stations]");
    const stationEls = companies.map(co => {
        const li = document.createElement("li");
        li.className = "trail-station";
        li.dataset.era = co.logo;
        li.innerHTML = `
            <span class="trail-station-dot"></span>
            <span class="trail-station-year">${getStartYear(co)}</span>
        `;
        if (stationsRoot) stationsRoot.appendChild(li);
        return li;
    });

    /* ---------- rail SVG sizing + scrub ---------- */

    const railSvg = document.querySelector(".trail-rail-svg");
    const railLine = railSvg ? railSvg.querySelector(".trail-rail-line") : null;
    let lineLength = 1000;

    function measureRail() {
        if (!railSvg || !railLine || !stationsRoot) return;

        // Position each station at the y-center of its company header within the trail-rail (sticky context).
        // The rail is sticky to viewport; we map company header centers to station list positions
        // using the rail's own bounding box.
        const railRect = stationsRoot.getBoundingClientRect();
        if (railRect.height === 0) return;

        companyEls.forEach(({ li, header }, i) => {
            const headerRect = header.getBoundingClientRect();
            const midY = headerRect.top + headerRect.height / 2 - railRect.top;
            const pct = clamp(midY / railRect.height, 0, 1) * 100;
            const station = stationEls[i];
            station.style.top = `${pct}%`;
        });

        // Set the SVG line length so stroke-dashoffset animates cleanly.
        try {
            lineLength = railLine.getTotalLength
                ? railLine.getTotalLength()
                : railSvg.clientHeight || 1000;
        } catch (_) { lineLength = 1000; }
        railLine.setAttribute("stroke-dasharray", String(lineLength));
        railLine.style.strokeDashoffset = reduceMotion ? "0" : String(lineLength);
    }

    measureRail();
    requestAnimationFrame(measureRail); // re-measure once layout has settled

    /* ---------- ScrollTrigger: rail draw + station activation + tile reveal ---------- */

    if (gsap && ScrollTrigger && !reduceMotion && !isNarrow) {
        gsap.registerPlugin(ScrollTrigger);
        const section = document.getElementById("career");

        // Rail draw — scrub through the section's scroll range.
        const drawTrigger = ScrollTrigger.create({
            trigger: section,
            start: "top top+=64",
            end: "bottom bottom",
            scrub: 0.4,
            onUpdate(self) {
                if (!railLine) return;
                railLine.style.strokeDashoffset = String(lineLength * (1 - self.progress));
                // toggle station activation based on progress past each station
                stationEls.forEach((el) => {
                    const topPct = parseFloat(el.style.top || "0") / 100;
                    const dot = el.querySelector(".trail-station-dot");
                    if (!dot) return;
                    if (self.progress >= topPct) dot.classList.add("is-active");
                    else dot.classList.remove("is-active");
                });
            },
        });
        triggers.push(drawTrigger);

        // Tile reveal for company headers + role tiles.
        const revealTargets = [];
        companyEls.forEach(({ header, roleEls }) => {
            const shown = roleEls.filter(r => !r.classList.contains("is-earlier"));
            revealTargets.push(header, ...shown);
            // initial state
            gsap.set([header, ...shown], { opacity: 0, y: 16 });
        });
        const batch = ScrollTrigger.batch(revealTargets, {
            start: "top 85%",
            once: true,
            onEnter(els) {
                gsap.to(els, {
                    opacity: 1, y: 0, duration: 0.55, stagger: 0.05, ease: "power3.out",
                });
                staggerPillsIn(gsap, els);
            },
        });
        if (Array.isArray(batch)) triggers.push(...batch);

        // On macOS, Lenis init churn triggers ScrollTrigger.refresh() implicitly
        // and the rail's start/end positions land on correctly-laid-out content.
        // On Windows we skip Lenis (perf), so nothing forces a refresh after
        // fonts/images settle — ScrollTrigger latches onto stale geometry and
        // `progress` ends up clamped at 1, freezing the line fully drawn.
        // Refresh once layout has settled, and again on full window load.
        const refresh = () => { try { ScrollTrigger.refresh(); } catch (_) {} };
        requestAnimationFrame(() => requestAnimationFrame(refresh));
        if (document.readyState !== "complete") {
            window.addEventListener("load", refresh, { once: true });
        }
    }

    // Mobile: CSS ::before line scrubbed by scroll + per-company dot activation
    if (gsap && ScrollTrigger && !reduceMotion && isNarrow) {
        gsap.registerPlugin(ScrollTrigger);
        const section = document.getElementById("career");

        const drawTrigger = ScrollTrigger.create({
            trigger: root,
            start: "top 85%",
            end: "bottom 20%",
            scrub: 0.6,
            onUpdate(self) {
                root.style.setProperty("--trail-progress", String(self.progress));
            },
        });
        triggers.push(drawTrigger);

        // Dot glow as each company scrolls into view
        const dotObserver = new IntersectionObserver((entries) => {
            entries.forEach(e => {
                if (e.isIntersecting) e.target.classList.add("is-dot-active");
            });
        }, { threshold: 0.2 });
        companyEls.forEach(({ li }) => dotObserver.observe(li));

        // Tile reveal
        const revealTargets = [];
        companyEls.forEach(({ header, roleEls }) => {
            const shown = roleEls.filter(r => !r.classList.contains("is-earlier"));
            revealTargets.push(header, ...shown);
            gsap.set([header, ...shown], { opacity: 0, y: 16 });
        });
        const batch = ScrollTrigger.batch(revealTargets, {
            start: "top 85%",
            once: true,
            onEnter(els) {
                gsap.to(els, { opacity: 1, y: 0, duration: 0.55, stagger: 0.05, ease: "power3.out" });
                staggerPillsIn(gsap, els);
            },
        });
        if (Array.isArray(batch)) triggers.push(...batch);

        const refresh = () => { try { ScrollTrigger.refresh(); } catch (_) {} };
        requestAnimationFrame(() => requestAnimationFrame(refresh));
        if (document.readyState !== "complete") {
            window.addEventListener("load", refresh, { once: true });
        }
    }

    /* ---------- responsive re-measure ---------- */

    if (typeof ResizeObserver === "function") {
        let raf = 0;
        resizeObserver = new ResizeObserver(() => {
            cancelAnimationFrame(raf);
            raf = requestAnimationFrame(() => {
                measureRail();
                if (window.ScrollTrigger) window.ScrollTrigger.refresh();
            });
        });
        resizeObserver.observe(root);
    }

    /* ---------- spec 22: external remeasure trigger ----------
       Mobile <details>/<summary> toggles change the page layout under us,
       so we need to re-run the rail measurement and refresh ScrollTrigger
       once the toggle settles. Fired by main.js. */
    function onExternalRemeasure() {
        requestAnimationFrame(() => {
            measureRail();
            if (window.ScrollTrigger) window.ScrollTrigger.refresh();
        });
    }
    window.addEventListener("portfolio:trajectory-remeasure", onExternalRemeasure);

    /* ---------- skill highlight listener ---------- */

    function findRoleByLabel(label) {
        if (!label) return null;
        const needle = String(label).trim().toLowerCase();
        for (const co of companyEls) {
            for (const r of co.roleEls) {
                const skills = (r.dataset.skills || "").split("|");
                if (skills.some(s => s.toLowerCase() === needle)) return r;
            }
        }
        // fallback: substring match
        for (const co of companyEls) {
            for (const r of co.roleEls) {
                const skills = (r.dataset.skills || "").toLowerCase();
                if (skills.includes(needle)) return r;
            }
        }
        return null;
    }

    function highlightSkill(label) {
        const tile = findRoleByLabel(label);
        if (!tile) return;
        if (tile.classList.contains("is-earlier") && section?.hasAttribute("data-compact")) setCompact(false);
        const lenis = window.__lenis;
        if (lenis && typeof lenis.scrollTo === "function") {
            lenis.scrollTo(tile, { offset: -96, duration: 1.1 });
        } else {
            tile.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        pulseTile(tile);
    }

    function pulseTile(tile) {
        if (reduceMotion) {
            tile.classList.add("is-pulsing");
            setTimeout(() => tile.classList.remove("is-pulsing"), 1500);
            return;
        }
        tile.classList.add("is-pulsing");
        if (gsap) {
            gsap.fromTo(tile, { scale: 1 }, {
                scale: 1.015, duration: 0.35, yoyo: true, repeat: 1,
                ease: "power2.inOut",
                onComplete() { tile.classList.remove("is-pulsing"); }
            });
        } else {
            setTimeout(() => tile.classList.remove("is-pulsing"), 800);
        }
    }

    function onSkillHighlight(e) {
        const label = e.detail && e.detail.label;
        highlightSkill(label);
    }
    document.addEventListener("portfolio:highlight-skill", onSkillHighlight);

    /* ---------- public API ---------- */

    return {
        destroy() {
            triggers.forEach(t => { try { t.kill(); } catch (_) {} });
            try { resizeObserver && resizeObserver.disconnect(); } catch (_) {}
            document.removeEventListener("portfolio:highlight-skill", onSkillHighlight);
            window.removeEventListener("portfolio:trajectory-remeasure", onExternalRemeasure);
            if (stationsRoot) stationsRoot.replaceChildren();
            if (toggleBtn) toggleBtn.remove();
            if (section) section.removeAttribute("data-compact");
            root.replaceChildren();
        },
        highlightSkill,
    };
}

/* ---------- helpers ---------- */

// Slide in visible skill pills within role tiles after the tiles themselves
// have started revealing. Pills inherit their parent tile's opacity during
// the tile's own tween, so fromTo drives their independent enter sequence.
function staggerPillsIn(gsap, els) {
    els.forEach((el, i) => {
        if (!el.classList.contains("role-tile")) return;
        const pills = el.querySelectorAll(".skill-pill:not(.is-hidden)");
        if (!pills.length) return;
        gsap.fromTo(pills,
            { opacity: 0, x: -5 },
            {
                opacity: 1, x: 0,
                duration: 0.22,
                stagger: 0.035,
                delay: 0.28 + i * 0.04,
                ease: "power2.out",
                clearProps: "opacity,transform",
            }
        );
    });
}

function renderCompany(co) {
    const li = document.createElement("li");
    li.className = "trail-company";
    li.dataset.era = co.logo;

    const header = document.createElement("div");
    header.className = "company-header";
    header.innerHTML = `
        <div class="company-logo" aria-hidden="true">
            <svg viewBox="0 0 64 64"><use href="#logo-${escapeAttr(co.logo)}"/></svg>
        </div>
        <div class="company-meta">
            <p class="company-year-chip">${getStartYear(co)} →</p>
            <h3 class="company-name">${escapeHtml(co.company)}<span class="company-mode">${escapeHtml(co.workMode || "")}</span></h3>
            <p class="company-tenure">${escapeHtml(companyLabel(co) || co.tenure || "")}</p>
        </div>
    `;

    const roleListEl = document.createElement("ol");
    roleListEl.className = "role-list";
    // Most-recent role first within each company.
    const roles = [...(co.roles || [])].reverse();
    const roleEls = roles.map(r => renderRole(r));
    roleEls.forEach((el, i) => {
        if (i > 0) el.classList.add("is-earlier");
        roleListEl.appendChild(el);
    });
    // Spec 114: in compact mode the earlier roles collapse to this one line.
    if (roles.length > 1) {
        const earlier = document.createElement("li");
        earlier.className = "trail-earlier";
        earlier.textContent = "Earlier: " + roles.slice(1)
            .map(r => `${r.title} (${yearSpan(r.start, r.end)})`).join(" · ");
        roleListEl.appendChild(earlier);
    }

    li.appendChild(header);
    li.appendChild(roleListEl);
    return { li, header, roleEls };
}

function renderRole(r) {
    const tile = document.createElement("li");
    tile.className = "role-tile";
    tile.dataset.skills = (r.skills || []).join("|");

    const period = `${formatPeriod(r.start)} – ${r.end ? formatPeriod(r.end) : "Present"}`;
    const skills = r.skills || [];
    const VISIBLE = 2;
    const hidden = Math.max(0, skills.length - VISIBLE);

    tile.innerHTML = `
        <h4 class="role-title">${escapeHtml(r.title)}</h4>
        <p class="role-period">
            <span>${escapeHtml(period)}</span>
            <span class="sep">·</span>
            <span class="role-duration">${escapeHtml(spanLabel(r.start, r.end) || r.duration || "")}</span>
        </p>
        <p class="role-location">${escapeHtml(r.location || "")}</p>
        ${skills.length ? `
        <ul class="role-skills" aria-label="Key skills">
            ${skills.map((s, i) => `<li class="skill-pill${i >= VISIBLE ? " is-hidden" : ""}">${escapeHtml(s)}</li>`).join("")}
            ${hidden ? `<li><button type="button" class="skill-pill-extra" aria-expanded="false">+${hidden} more</button></li>` : ""}
        </ul>` : ""}
    `;

    if (hidden) {
        const btn = tile.querySelector(".skill-pill-extra");
        const hiddenPills = tile.querySelectorAll(".skill-pill.is-hidden");
        btn.addEventListener("click", () => {
            const expanded = btn.getAttribute("aria-expanded") === "true";
            const next = !expanded;
            btn.setAttribute("aria-expanded", String(next));
            hiddenPills.forEach(p => p.classList.toggle("is-hidden", !next));
            btn.textContent = next ? "show less" : `+${hidden} more`;
        });
    }
    return tile;
}

function yearSpan(start, end) {
    const a = (start || "").slice(0, 4);
    const b = end ? end.slice(0, 4) : "now";
    return a === b ? a : `${a}–${b}`;
}

function getStartYear(co) {
    if (!co.roles || co.roles.length === 0) return "";
    const oldest = co.roles[0].start || "";
    return oldest.slice(0, 4) || "";
}

function formatPeriod(yyyymm) {
    if (!yyyymm) return "";
    const [y, m] = yyyymm.split("-").map(Number);
    if (!y || !m) return yyyymm;
    return `${MONTHS[m - 1]} ${y}`;
}

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

function escapeHtml(s) {
    return String(s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

function escapeAttr(s) {
    return escapeHtml(s).replace(/'/g, "&#39;");
}

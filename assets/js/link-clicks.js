// link-clicks.js — counts taps on the contact links (spec 113).
//
// One delegated listener per page sends {event: "link", source: "<link>.<place>"}
// to the same cookieless beacon the chat widget uses (/api/widget-event): which
// link (LinkedIn, GitHub, Instagram, email, resume, Topmate) and where it sat
// (nav bar, phone hero icons, menu drawer, footer, or elsewhere on the page).
// Nothing else is sent: no URL, no text, no identifier beyond a per-page-load
// id the Worker uses only to cap rows. The owner's browser is tagged "owner-"
// and dropped server-side (owner.js). Do Not Track turns it off.
//
// Started from nav-drawer.js, which every page with the nav already runs.

import { tagSessionId } from "./owner.js";

const BEACON = "https://gaurav-portfolio-resume-gate.gaurav-lahoti25.workers.dev/api/widget-event";

/** href -> "linkedin" | "github" | "instagram" | "email" | "resume" | "topmate" | null */
export function classifyLink(href) {
    if (typeof href !== "string" || !href) return null;
    if (href.startsWith("mailto:")) return "email";
    let url;
    try {
        url = new URL(href, "https://gauravlahoti.dev/");
    } catch (_) {
        return null;
    }
    const host = url.hostname.replace(/^www\./, "");
    if (host === "linkedin.com" || host.endsWith(".linkedin.com")) return "linkedin";
    if (host === "github.com") return "github";
    if (host === "instagram.com") return "instagram";
    if (host === "topmate.io") return "topmate";
    if (/(^|\/)resume\.pdf$/i.test(url.pathname)) return "resume";
    return null;
}

/** Where the link sits: "hero" | "drawer" | "nav" | "footer" | "page". */
export function linkPlace(el) {
    if (!el || typeof el.closest !== "function") return "page";
    if (el.closest(".hero-quick")) return "hero";
    if (el.closest("[data-nav-drawer]")) return "drawer";
    if (el.closest("header.nav")) return "nav";
    if (el.closest("footer")) return "footer";
    return "page";
}

function newSessionId() {
    const raw = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
    return tagSessionId(raw);
}

export function initLinkClicks(win = globalThis) {
    const doc = win.document;
    if (!doc || doc.documentElement.dataset.linkClicksBound) return;
    doc.documentElement.dataset.linkClicksBound = "1";
    if (win.navigator?.doNotTrack === "1" || win.doNotTrack === "1") return;

    const sessionId = newSessionId();
    const onClick = (evt) => {
        const a = evt.target?.closest?.("a[href]");
        if (!a) return;
        const link = classifyLink(a.getAttribute("href"));
        if (!link) return;
        try {
            const body = JSON.stringify({ sessionId, event: "link", source: `${link}.${linkPlace(a)}` });
            if (win.navigator?.sendBeacon) {
                win.navigator.sendBeacon(BEACON, new Blob([body], { type: "text/plain" }));
            }
        } catch (_) {
            // Counting must never get in the way of the link.
        }
    };
    // auxclick: a middle-click opens the link too.
    doc.addEventListener("click", onClick, { capture: true });
    doc.addEventListener("auxclick", onClick, { capture: true });
}

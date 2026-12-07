// Spec 113: contact-link click counting.
import { test } from "node:test";
import assert from "node:assert/strict";
import { classifyLink, linkPlace } from "../assets/js/link-clicks.js";

test("classifyLink names only the contact links", () => {
    assert.equal(classifyLink("https://www.linkedin.com/in/glahoti/"), "linkedin");
    assert.equal(classifyLink("https://in.linkedin.com/posts/x"), "linkedin");
    assert.equal(classifyLink("https://github.com/gauravlahoti"), "github");
    assert.equal(classifyLink("https://www.instagram.com/agentsdecoded/"), "instagram");
    assert.equal(classifyLink("https://topmate.io/gaurav_lahoti25"), "topmate");
    assert.equal(classifyLink("mailto:someone@example.com"), "email");
    assert.equal(classifyLink("/resume.pdf"), "resume");
    assert.equal(classifyLink("https://gauravlahoti.dev/resume.pdf"), "resume");
    assert.equal(classifyLink("/insights/"), null);
    assert.equal(classifyLink("https://notlinkedin.com/"), null);
    assert.equal(classifyLink("#top"), null);
    assert.equal(classifyLink(""), null);
});

test("linkPlace reads the nearest known container", () => {
    const el = (match) => ({ closest: (sel) => (sel === match ? {} : null) });
    assert.equal(linkPlace(el(".hero-quick")), "hero");
    assert.equal(linkPlace(el("[data-nav-drawer]")), "drawer");
    assert.equal(linkPlace(el("header.nav")), "nav");
    assert.equal(linkPlace(el("footer")), "footer");
    assert.equal(linkPlace(el("nothing")), "page");
    assert.equal(linkPlace(null), "page");
});

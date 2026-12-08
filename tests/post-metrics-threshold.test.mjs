// Spec 114: Insights shows engagement chips only above a reaction threshold.
import { test } from "node:test";
import assert from "node:assert/strict";
import { METRICS_MIN_REACTIONS, showsMetrics } from "../assets/js/posts-list.js";

test("threshold is 50 reactions", () => {
    assert.equal(METRICS_MIN_REACTIONS, 50);
});

test("chips show at or above the threshold", () => {
    assert.equal(showsMetrics({ reactions: 50 }), true);
    assert.equal(showsMetrics({ reactions: 166, comments: 12 }), true);
});

test("chips stay hidden below the threshold or on bad data", () => {
    assert.equal(showsMetrics({ reactions: 49, comments: 30 }), false);
    assert.equal(showsMetrics({ reactions: 19 }), false);
    assert.equal(showsMetrics({ comments: 80 }), false);
    assert.equal(showsMetrics({ reactions: "120" }), false);
    assert.equal(showsMetrics({ reactions: NaN }), false);
    assert.equal(showsMetrics(null), false);
    assert.equal(showsMetrics(undefined), false);
});

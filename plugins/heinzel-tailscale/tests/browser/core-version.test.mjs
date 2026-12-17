import assert from "node:assert/strict";
import { test } from "node:test";
import { coreAtLeast } from "../../web/e2e/core-version.mjs";

test("a release candidate counts as its release segment", () => {
  // 0.9.99rc1 once parsed as patch NaN, so the e2e asserted the pre-0.9.33 copy.
  assert.equal(coreAtLeast("0.9.99rc1", 0, 9, 33), true);
  assert.equal(coreAtLeast("0.9.99rc1", 0, 9, 69), true);
  assert.equal(coreAtLeast("0.9.99.dev3", 0, 9, 99), true);
  assert.equal(coreAtLeast("0.9.99a2", 0, 9, 100), false);
});

test("final releases compare numerically", () => {
  assert.equal(coreAtLeast("0.9.33", 0, 9, 33), true);
  assert.equal(coreAtLeast("0.9.32", 0, 9, 33), false);
  assert.equal(coreAtLeast("0.10.0", 0, 9, 69), true);
  assert.equal(coreAtLeast("1.0", 0, 9, 69), true);
});

test("an unparseable version fails loudly instead of choosing old copy", () => {
  assert.throws(() => coreAtLeast("unknown", 0, 9, 33), /Core version/);
});

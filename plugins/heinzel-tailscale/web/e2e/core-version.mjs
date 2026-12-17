// Compare a Core version (PEP 440, e.g. 0.9.99rc1 or 0.9.99.dev3) by its release segment only.
export function coreAtLeast(core, major, minor, patch) {
  const match = /^(\d+)(?:\.(\d+))?(?:\.(\d+))?/.exec(String(core));
  if (!match) throw new Error(`Core version ${JSON.stringify(core)} has no release segment.`);
  const have = match.slice(1, 4).map((part) => Number(part ?? 0));
  const want = [major, minor, patch];
  for (let i = 0; i < 3; i++) if (have[i] !== want[i]) return have[i] > want[i];
  return true;
}

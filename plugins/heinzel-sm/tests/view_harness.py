"""Runs the page script in Node.js for the view tests; elements are plain objects."""

from pathlib import Path

from nodejs_wheel import node

VIEW = Path(__file__).resolve().parents[1] / "src" / "heinzel_sm" / "views" / "index.js"

TREE_HELPERS = """
const element = (type, props, ...children) => ({type, props: props || {}, children: children.flat()});
const all = (node, test, found = []) => {
  if (!node || typeof node !== "object") return found;
  if (test(node)) found.push(node);
  for (const child of node.children || []) all(child, test, found);
  return found;
};
"""


def machines_page(**parts: object) -> dict:
    """The Machines tab's data with quiet stand-ins for the parts a test does not look at."""
    verdict = {"tone": "ok", "sentence": "", "details": []}
    around = {
        "services": {"offers": [], "parts": [], "driver": "", "consequence": "", "sources": []},
        "performance": {"verdict": verdict, "sources": [], "metrics": [], "hosts": [], "releases": [], "until": ""},
        "events": [],
        "event_sources": [],
    }
    return {
        "macs": [], "jobs": [], "day": {"total": None, "failed": None, "waiting": None}, "flow": None, "problem": None,
        "is_stale": False, "age_minutes": 0, "read_at": "2026-01-15T10:05:00Z", "around": around | parts,
    }  # fmt: skip


def run_view_script(tmp_path: Path, source: str) -> str:
    script = tmp_path / "harness.mjs"
    script.write_text(source)
    # The Node.js that pyright[nodejs] brings into every test environment, so this never depends on the machine.
    done = node([str(script)], return_completed_process=True, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout

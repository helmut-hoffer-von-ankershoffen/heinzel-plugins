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


def run_view_script(tmp_path: Path, source: str) -> str:
    script = tmp_path / "harness.mjs"
    script.write_text(source)
    # The Node.js that pyright[nodejs] brings into every test environment, so this never depends on the machine.
    done = node([str(script)], return_completed_process=True, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout

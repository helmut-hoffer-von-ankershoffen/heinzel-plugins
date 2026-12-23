"""Name the failed tests of a plugin in one line that anybody may read.

GitHub shows a job's log only to people who are signed in, but its error annotations to every reader. The core's release
starts a failed composition again unless it knows that it failed for the same reason as the one before
(`scripts/release_chain.py` there), and the annotations are all it can read. So the line says the same for the same
failure, and nothing that belongs to one run or is nobody's business: no token, no path of the runner, no port.
"""

import os
import re
from pathlib import Path
from xml.etree import ElementTree

REPORT_OPTIONS = ("-o", "junit_family=xunit1")  # the older form names each test's file
TESTS, REASON = 5, 200
COLOUR = re.compile(r"(?:\x1b|#x1B)\[[0-9;]*m")
ADDRESS = re.compile(r"(\w+://[^\s?#\"'<>]+)[?#][^\s\"'<>]*")
PORT = re.compile(r"(127\.0\.0\.1|localhost|\[::1\]):\d+")
SECRET = re.compile(
    r"((?:token|secret|password|passwd|authorization|api[_-]?key|session|cookie)[\"']?\s*[=:]\s*)"
    r"(\"[^\"]*\"|'[^']*'|(?:bearer\s+|basic\s+)?[^\s\"',;}]+)|(bearer\s+)\S+",
    re.IGNORECASE,
)
OPAQUE = re.compile(r"(?=[\w+/=-]*\d)(?=[\w+/=-]*[A-Za-z])[\w+/=-]{20,}|(?=\w*[a-z])(?=\w*[A-Z])[\w-]{40,}")
"""What looks like a key: letters and digits in one long piece."""
PLACE = re.compile(r"(?<![\w:/.~-])(?:file://)?/(?:[\w.@+~-]+/)+([\w.@+~-]*)")
MEMORY = re.compile(r"\b0x[0-9a-fA-F]{4,}")


def plain(text: str) -> str:
    """The first line of a reason without what belongs to one run, to one machine or to nobody else."""
    text = next((line for line in COLOUR.sub("", text).splitlines() if line.strip()), "")
    text = PORT.sub(r"\1", ADDRESS.sub(r"\1", text))
    text = SECRET.sub(lambda found: (found[1] or found[3]) + "<hidden>", text)
    text = PLACE.sub(r"\1", text)
    text = " ".join(MEMORY.sub("0x", OPAQUE.sub("<hidden>", text)).split())
    return text if len(text) <= REASON else text[: REASON - 3] + "..."


def failed_tests(report: Path) -> list[str]:
    """Each failed test of a JUnit report as `file::test: reason`; none when there is no complete report."""
    try:
        cases = list(ElementTree.parse(report).iter("testcase"))  # noqa: S314 - pytest wrote it for this very run
    except (OSError, ElementTree.ParseError):
        return []
    found = []
    for case in cases:
        problem = next((part for part in case if part.tag in {"failure", "error"}), None)
        if problem is not None:
            name = "::".join(filter(None, (case.get("file"), case.get("name"))))
            found.append(f"{name}: {plain(problem.get('message') or problem.text or '') or problem.tag}")
    return found


def announce(plugin: str, report: Path) -> None:
    """Print the failed tests of a plugin in one line, in Actions as an error annotation."""
    if not (found := failed_tests(report)):
        return
    more = [f"and {len(found) - TESTS} more"] if len(found) > TESTS else []
    line = f"{plugin}: " + "; ".join([*found[:TESTS], *more])
    if os.environ.get("GITHUB_ACTIONS") == "true":
        line = "::error::" + line.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(line, flush=True)

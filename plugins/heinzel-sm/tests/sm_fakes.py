"""The fictional sm answers and a stand-in for subprocess.run, shared by the tests."""

import shlex
import subprocess
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
ANSWERS = {
    ("why",): "why.json",
    ("release",): "release.json",
    ("why", "1.4.3"): "why-1.4.3.json",
    ("why", "1.4.2"): "why-1.4.2.json",
    ("queue", "list"): "queue-list.json",
    ("why", "main"): "why-main.json",
    ("status", "--runners"): "runners.json",
    ("status", "--runners", "--host", "build-mac", "--host", "spare-mac"): "runners-host.json",
    ("status", "--activity"): "activity.json",
    ("work", "list", "all"): "work-list-all.json",
}
FAKE_SM = """#!{python}
import json, pathlib, sys
args = sys.argv[1:]
assert args[:2] == ["--format", "json"], args
answers = json.loads({answers!r})
name = answers.get(" ".join(args[2:]))
if args[2:3] == ["work"] and args[3:4] in (["add"], ["note"], ["set"], ["done"]):
    print(json.dumps({{"bead": "ex-9n", "message": "sm " + args[3] + " done (fake)"}}))
    sys.exit(0)
if name is None:
    print(json.dumps({{"error": "unexpected command", "code": 2}}))
    sys.exit(2)
print((pathlib.Path({fixtures!r}) / name).read_text())
"""


class FakeRun:
    """Stands in for subprocess.run: answers sm commands from fixtures and records every command."""

    def __init__(self, overrides=None, gh_signed_in=True):
        self.calls = []
        self.inputs = []
        self.overrides = overrides or {}
        self.gh_signed_in = gh_signed_in

    def __call__(self, command, **options):
        command = list(command)
        if "BatchMode=yes" in command:  # sm over ssh: the words after `exec sm` in the remote script
            words = shlex.split(command[-1].split("exec sm ", 1)[1].split(";", 1)[0])
            command = [*command[:-1], "sm", *words]
        self.calls.append(command)
        self.inputs.append(options.get("input"))
        if command[1:3] == ["auth", "status"]:
            return subprocess.CompletedProcess(command, 0 if self.gh_signed_in else 1, "", "")
        args = tuple(command[command.index("json") + 1 :])
        if args in self.overrides:
            answer = self.overrides[args]
            if isinstance(answer, BaseException):
                raise answer
            code, stdout, stderr = answer
            return subprocess.CompletedProcess(command, code, stdout, stderr)
        return subprocess.CompletedProcess(command, 0, (FIXTURES / ANSWERS[args]).read_text(), "")

    def sm_calls(self):
        return [call[call.index("json") + 1 :] for call in self.calls if "json" in call]

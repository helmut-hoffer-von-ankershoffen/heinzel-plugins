"""The whole road in a real hz of its own: a message in the web app, an answer, and hz ended while it gives one out.

It runs as a program with a home folder and a port of its own, updates off, and never touches another hz.
"""

import json
import os
import re
import socket
import subprocess
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import pytest
from heinzel.kernel import OperationLet, discover

pytestmark = pytest.mark.integration

SLOW = textwrap.dedent("""
    # hz gives an answer out slowly while the file is there, so the test can end hz in the middle of it.
    import asyncio, os
    real = asyncio.to_thread
    async def to_thread(func, /, *args, **kwargs):
        found = await real(func, *args, **kwargs)
        if func.__name__ == "_given_out" and os.path.exists(os.environ["LINE_SLOW"]):
            await asyncio.sleep(60)
        return found
    asyncio.to_thread = to_thread
""")


def takes_tasks():
    """Whether the installed hz takes a task from outside; the oldest one the plugin runs on does not."""
    return any(
        let.name.replace("_", "-") == "task-give"
        for record in discover(plugins=False)[0]
        if record.qualname == "heinzel"
        for let in record.module.lets
        if isinstance(let, OperationLet)
    )


class Hz:
    """One hz, and the only programs this test ends are those it began."""

    def __init__(self, home):
        self.home, self.child, self.reads, self.token = home, None, None, ""
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        (home / "slow").mkdir()
        (home / "slow" / "sitecustomize.py").write_text(SLOW)
        sm = home / "sm"
        sm.write_text('#!/bin/sh\necho "$@" >> "$LINE_ASKS"\n')
        sm.chmod(0o755)
        own = {key: value for key, value in os.environ.items() if not key.startswith(("HZ_", "CLAUDE", "ANTHROPIC"))}
        own |= {f"HZ_{name}_DIR": str(home / name.lower()) for name in ("DATA", "CACHE", "STATE", "LOG")}
        self.environment = own | {
            "HOME": str(home),
            "HZ_CONFIG_HOME": str(home / "config"),
            "HZ_CLAUDE_SWITCH_DIR": str(home / "switch"),
            "HZ_SYSTEM_DAEMON__UNIT_DIR": str(home / "units"),
            "HZ_SYSTEM_CREDENTIAL__BACKEND": "environment",
            "HZ_SYSTEM_PLUGIN__CATALOG_FEED": "",
            "HZ_PLUGINS_ENABLED": "true",
            "HZ_UI_PORT": str(self.port),
            "HZ_SM__EXECUTABLE": str(sm),
            "HZ_SM__READ_FROM": "sm",
            "HZ_SM__SNAPSHOT_DIR": str(home / "kept"),
            "LINE_ASKS": str(home / "asks"),
            "LINE_SLOW": str(home / "slowly"),
            "NO_COLOR": "1",
            "PYTHONPATH": str(home / "slow"),
        }

    def start(self):
        said = []
        self.token = ""
        self.child = subprocess.Popen(
            [sys.executable, "-m", "heinzel", "ui", "serve", "--no-browser", "--port", str(self.port)],
            env=self.environment,
            cwd=self.home,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        def read(lines):
            with lines:
                for line in lines:
                    if found := re.search(r"#token=(\S+)", line):
                        self.token = found[1]
                    else:
                        said.append(line)

        self.reads = threading.Thread(target=read, args=[self.child.stdout], daemon=True)
        self.reads.start()
        until = time.monotonic() + 60
        while time.monotonic() < until and self.child.poll() is None:
            if self.token:
                try:
                    self.get("sessions")
                except urllib.error.URLError:
                    pass
                else:
                    return
            time.sleep(0.2)
        self.end()
        if "isn't built into" in " ".join("".join(said).split()):
            pytest.skip("this hz is a checkout without its web app")
        pytest.fail("".join(said[-30:]))

    def end(self):
        """As an update does it; what does not end by itself is ended."""
        if self.child is not None and self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(20)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(20)
            self.reads.join(20)

    def _http(self, path, body=None):
        asked = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/heinzel/{path}",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(asked, timeout=60) as answer:  # noqa: S310 - the same
            return json.loads(answer.read())

    def get(self, path, **query):
        return self._http(f"{path}?{urllib.parse.urlencode(query)}" if query else path)

    def post(self, path, **body):
        return self._http(path, {"request_id": str(uuid.uuid4()), **body})

    def heinzel(self):
        made = self.post("new-chat", name="Birch")
        chosen = {"provider": "sm-line", "model": "coordinator", "expected_revision": made["profile_revision"]}
        self.post("set-level", session_id=made["session_id"], **chosen)
        return made["session_id"]

    def write(self, chat, text):
        """As the page does it: the message, then the answer to it."""
        message = str(uuid.uuid4())
        self.post("chat", session_id=chat, request_id=message, message=text)
        return self.post("answer-chat", session_id=chat, request_id=message)["message"]["text"]

    def replies(self, chat):
        messages = self.get("session", session_id=chat, limit=200)["messages"]
        return [each["text"] for each in messages if each["role"] == "assistant" and each["status"] == "completed"]

    def sm(self, *args):
        return subprocess.Popen(
            [sys.executable, "-m", "heinzel", "sm", *args, "--json"],
            env=self.environment,
            cwd=self.home,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def told(self, *args, code=0):
        return self.ended(self.sm(*args), code=code)

    @staticmethod
    def ended(program, *, code=0):
        out, err = program.communicate(timeout=120)
        assert program.returncode == code, (program.returncode, out, err)
        return json.loads(out)

    def has(self, kind):
        record = (self.home / "state" / "sm-line" / "line.jsonl").read_text()
        return [row for row in map(json.loads, record.splitlines()) if row["kind"] == kind]


@pytest.fixture
def hz(tmp_path):
    if not takes_tasks():
        pytest.skip("this hz takes no task from outside, so no answer can be brought into a chat")
    found = Hz(tmp_path)
    found.start()
    yield found
    found.end()


@pytest.mark.timeout(300)
def test_a_message_and_its_answer_and_one_given_out_while_hz_ended(hz):
    chat = hz.heinzel()
    first = hz.write(chat, "Is the page for Lisbon live?")
    assert first == "Nobody has been there yet, your words are kept. If it can't wait, write in the Claude chat."
    got = hz.told("line-wait", "--take", "--named", "Aster")
    assert [(each["n"], each["text"], each["heinzel"]) for each in got["messages"]] == [
        (1, "Is the page for Lisbon live?", "Birch")
    ]
    hz.told("line-got", "1", "--line", "1", "--wish")
    assert (hz.home / "asks").read_text() == "doc ask -- Is the page for Lisbon live? (hz 1)\n"
    assert hz.told("line-say", "1", "I've sent it.\n\nAll of it.", "--line", "1")["why"] == "shown"
    [answer] = [each for each in hz.replies(chat) if "I've sent it." in each]
    assert answer.endswith("I've sent it.\n\nAll of it.")
    assert 'The answer to your message 1: "Is the page for Lisbon live?"' in answer

    (hz.home / "slowly").touch()
    assert hz.write(chat, "And the one for Porto?") == "It waits on the line, the coordinator is busy."
    says = hz.sm("line-say", "2", "Porto is live.", "--line", "1")
    until = time.monotonic() + 60
    while len(hz.has("asked")) < 2:
        assert time.monotonic() < until
        time.sleep(0.1)
    hz.end()  # the turn has begun, and nothing of it stands in the chat
    (hz.home / "slowly").unlink()
    hz.ended(says, code=75)
    assert [len(hz.has("said")), len(hz.has("shown"))] == [2, 1]
    hz.start()
    until = time.monotonic() + 150
    while len(hz.has("shown")) < 2:
        assert time.monotonic() < until
        hz.told("line-wait", "--line", "1", "--most", "10", code=75)
    assert [each.count("Porto is live.") for each in hz.replies(chat) if "Porto is live." in each] == [1]
    assert hz.told("line-status")["not_shown"] == []

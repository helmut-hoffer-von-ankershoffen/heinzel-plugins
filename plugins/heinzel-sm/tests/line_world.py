"""A small hz for the line: one module “heinzel” with the few operations the plugin asks, and chats in memory.

What the person writes, and what stands there, is made by the test; the operations answer as hz's own do.
"""

import hashlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from heinzel import HeinzelError, Module

BEGAN = datetime(2026, 12, 28, 14, 0, tzinfo=UTC)


def turn_of(message):
    return "interactive-" + hashlib.sha256(message.encode()).hexdigest()


def refuse(why):
    raise HeinzelError(why)


class World:
    """The chats of one hz, and what was given to its Heinzels."""

    def __init__(self):
        self.names, self.chats, self.ai = {}, {}, {}
        self.tasks, self.given = {}, []
        self.pages, self.now, self.refuses, self.runs = 0, BEGAN, "", True
        self.on_task = lambda _task: None
        """What the Heinzel does when a task comes in."""

    def chat(self, name="Birch", chat="hz-birch", ai="sm-line"):
        self.names[chat], self.chats[chat], self.ai[chat] = name, [], ai
        return chat

    def write(self, chat, text, message="", *, origin="web-session", files=()):
        name = message or f"m-{sum(map(len, self.chats.values())) + 1}"
        self._add(chat, name, text, role="user", origin=origin, things=[SimpleNamespace(name=file) for file in files])
        return name

    def reply(self, chat, message, text, *, status="completed", backend="sm-line"):
        binding = SimpleNamespace(backend=backend)
        self._add(chat, f"reply-{message}", text, turn_id=turn_of(message), status=status, backend_binding=binding)

    def _add(self, chat, name, text, **more):
        self.now += timedelta(seconds=5)
        said = {
            "role": "assistant",
            "origin": "unknown",
            "status": "completed",
            "turn_id": None,
            "ending": None,
            "things": [],
            "attachment_ids": [],
            "backend_binding": None,
        }
        seq = 3 * (len(self.chats[chat]) + 1)  # hz counts other things in between
        self.chats[chat].append(SimpleNamespace(id=name, seq=seq, text=text, at=self.now, **said | more))

    def texts(self, chat):
        return [each.text for each in self.chats[chat] if each.role == "assistant"]

    # What hz answers --------------------------------------------------------------------------------------------------

    def page(self, chat, cursor, limit):
        if chat not in self.chats:
            refuse("There is no such Heinzel")
        self.pages += 1
        entries = self.chats[chat]
        end = int(cursor) if cursor else len(entries)
        begin = max(0, end - limit)
        return SimpleNamespace(
            name=self.names[chat],
            messages=entries[begin:end],
            earlier_cursor=str(begin) if begin else None,
        )

    def level(self, chat):
        """What answers in this chat; hz names no provider for the AI it is set up with."""
        ai = self.ai[chat]
        return SimpleNamespace(provider=ai, runs_as=SimpleNamespace(provider=ai) if self.runs else None)

    def give(self, **given):
        """The same request is the same task."""
        if self.refuses:
            refuse(self.refuses)
        self.given.append(given)
        if given["request"] not in self.tasks:
            task = SimpleNamespace(**given, id=f"task-{len(self.tasks) + 1}", state="waiting")
            self.tasks[given["request"]] = task
            self.on_task(task)
        return self._told(self.tasks[given["request"]])

    def look(self, task, named):
        """Only the one who gave it sees it."""
        found = [each for each in self.tasks.values() if (each.id, each.named) == (task, named)]
        return self._told(found[0]) if found else refuse("There is no such task of yours")

    @staticmethod
    def _told(task):
        return SimpleNamespace(task=task.id, state=task.state)

    def module(self, *, takes_tasks=True):
        module = Module("heinzel", "The Heinzels of the test.")
        world = self

        @module.operation(private=True, read_only=True)
        def session(session_id: str, cursor: str | None = None, limit: int = 200) -> Any:
            """One page."""
            return world.page(session_id, cursor, limit)

        @module.operation(private=True, read_only=True)
        def level(session_id: str) -> Any:
            """Its AI."""
            return world.level(session_id)

        if takes_tasks:

            @module.operation(name="task-give", private=True)
            def task_give(task: str, named: str, to: str, request: str) -> Any:
                """Take it."""
                return world.give(task=task, named=named, to=to, request=request)

            @module.operation(name="task-wait", private=True, read_only=True)
            def task_wait(task: str, named: str, most: int = 0) -> Any:
                """Look at it."""
                assert most == 0
                return world.look(task, named)

        return module

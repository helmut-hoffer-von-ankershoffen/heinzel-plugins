"""A small hz for the line: one module “heinzel” with the few operations the plugin asks, and chats in memory.

What the person writes, and what stands there, is made by the test; the operations answer as hz's own do.
"""

import hashlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated, Any

from heinzel import HeinzelError, Module
from pydantic import Field

BEGAN = datetime(2026, 12, 28, 14, 0, tzinfo=UTC)


def turn_of(message):
    return "interactive-" + hashlib.sha256(message.encode()).hexdigest()


def refuse(why):
    raise HeinzelError(why)


class Task(SimpleNamespace):
    """One task; hz says when it last stood differently."""

    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if name in {"state", "why"} and "clock" in vars(self):
            super().__setattr__("changed_at", self.clock())


class World:
    """The chats of one hz, and what was given to its Heinzels."""

    def __init__(self):
        self.names, self.chats, self.ai = {}, {}, {}
        self.tasks, self.given = {}, []
        self.pages, self.now, self.refuses, self.runs = 0, BEGAN, "", True
        self.aside, self.retired, self.gives, self._knows_ids = set(), set(), None, True
        self.clock = lambda: datetime.now(UTC)
        """The time of the tasks."""
        self.on_task = lambda _task: None
        """What the Heinzel does when a task comes in."""

    @property
    def knows_ids(self):
        """Whether task-give finds a Heinzel by its chat's id, which hz says in what it tells about `to`."""
        return self._knows_ids

    @knows_ids.setter
    def knows_ids(self, knows):
        self._knows_ids = knows
        self._tell_about_to()

    def _tell_about_to(self):
        said = "The Heinzel's name, or the id of its chat." if self._knows_ids else "The Heinzel's name."
        if self.gives is not None:
            self.gives.__annotations__ = self.gives.__annotations__ | {"to": Annotated[str, Field(description=said)]}

    def chat(self, name="Birch", chat="hz-birch", ai="sm-line"):
        self.names[chat], self.chats[chat], self.ai[chat] = name, [], ai
        return chat

    def write(self, chat, text, message="", *, origin="web-session", files=()):
        name = message or f"m-{sum(map(len, self.chats.values())) + 1}"
        things = [SimpleNamespace(name=file, id=f"f-{file}") for file in files]
        self._add(chat, name, text, role="user", origin=origin, things=things)
        return name

    def reply(self, chat, message, text, *, status="completed", backend="sm-line", **more):
        binding = SimpleNamespace(backend=backend) if backend else None
        how = {"turn_id": turn_of(message), "status": status, "backend_binding": binding}
        self._add(chat, f"reply-{message}", text, **how | more)

    def stop(self, chat, message, *, backend=""):
        """The person presses Stop before anything was said; hz then names no AI."""
        text = "You stopped this answer. Nothing was done yet."
        self.reply(chat, message, text, status="interrupted", ending="stopped", backend=backend)

    def take_back(self, message):
        """The person presses "Take back" under a message hz has not begun with; its status stays as it was."""
        self.aside.add(message)

    def takes_in(self, chat, message, working):
        """Another AI hears it in the turn it works on: hz's short reply names no AI, only that turn."""
        self.reply(chat, message, "I took it in there.", backend="", heard_in=turn_of(working), took_in=message)

    def _add(self, chat, name, text, **more):
        self.now += timedelta(seconds=5)
        said = {
            "role": "assistant",
            "origin": "unknown",
            "status": "completed",
            "turn_id": None,
            "ending": None,
            "heard_in": None,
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
            set_aside=[each.id for each in entries[begin:end] if each.id in self.aside],
        )

    def level(self, chat):
        """What answers in this chat; hz names no provider for the AI it is set up with."""
        ai = self.ai[chat]
        return SimpleNamespace(provider=ai, runs_as=SimpleNamespace(provider=ai) if self.runs else None)

    def give(self, **given):
        """The same request is the same task."""
        if self.refuses:
            refuse(self.refuses)
        living = {chat: name for chat, name in self.names.items() if chat not in self.retired}
        by_name = [chat for chat, name in living.items() if name == given["to"]]
        if not by_name and not (self.knows_ids and given["to"] in living):
            refuse(f"Nobody here is called “{given['to']}”. There are: {', '.join(living.values())}")
        if len(by_name) > 1:
            refuse(f"More than one Heinzel is called “{given['to']}”")
        self.given.append(given)
        if given["request"] not in self.tasks:
            now = {"clock": self.clock, "changed_at": self.clock()}
            task = Task(**now, **given, id=f"task-{len(self.tasks) + 1}", why=None, state="waiting")
            self.tasks[given["request"]] = task
            self.on_task(task)
        return self._told(self.tasks[given["request"]])

    def look(self, task, named):
        """Only the one who gave it sees it."""
        found = [each for each in self.tasks.values() if (each.id, each.named) == (task, named)]
        return self._told(found[0]) if found else refuse("There is no such task of yours")

    @staticmethod
    def _told(task):
        return SimpleNamespace(task=task.id, state=task.state, changed_at=task.changed_at, why=task.why)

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
            def task_give(task: str, named: str, to: str, request: str, done_when: str = "") -> Any:
                """Take it."""
                return world.give(task=task, named=named, to=to, request=request, done_when=done_when)

            world.gives = task_give
            world._tell_about_to()

            @module.operation(name="task-wait", private=True, read_only=True)
            def task_wait(task: str, named: str, most: int = 0) -> Any:
                """Look at it."""
                assert most == 0
                return world.look(task, named)

        return module

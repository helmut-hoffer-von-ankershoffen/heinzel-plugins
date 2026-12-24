"""A stand-in for `bd` with the same JSON shapes, for tests on machines without Beads; rows live in .beads/fake.json.

A file `.beads/held` makes it answer as `bd` does while another program has the database, `.beads/refuses` holds a
reason to refuse every write with, and `.beads/cut-off` makes the next write reach the database but not its caller.
While `.beads/hangs` is there every call waits, `where` too, as during a push. `.beads/killed` holds how many of the
next writes end the program right after they reached the database, `.beads/garbled` makes the next one answer no
JSON, and `.beads/dies` ends the program before every write. `.beads/begins` says how its ids begin, if not `demo`.
"""

import json
import os
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

STORE = Path(".beads/fake.json")
HELD, REFUSES, CUT_OFF, CALLS = (Path(".beads") / name for name in ("held", "refuses", "cut-off", "calls"))
HANGS, KILLED, GARBLED, DIES = (Path(".beads") / name for name in ("hangs", "killed", "garbled", "dies"))
BEGINS = Path(".beads/begins")
WRITES = {"create", "update", "close"}


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def option(args: list[str], name: str) -> str | None:
    """A flag's value, written `--name value` or `--name=value` as the real `bd` takes it."""
    for arg in args:
        if arg.startswith(f"{name}="):
            return arg.split("=", 1)[1]
    return args[args.index(name) + 1] if name in args else None


def options(args: list[str], name: str) -> list[str]:
    """Every value of a repeatable flag, written `--name=value`."""
    return [arg.split("=", 1)[1] for arg in args if arg.startswith(f"{name}=")]


def refuse(reason: str) -> int:
    print(json.dumps({"error": reason, "schema_version": 1}))
    return 1


def save(rows: list[dict]) -> bool:
    """Write the rows; False when the caller is not to hear of it."""
    STORE.write_text(json.dumps(rows))
    if KILLED.exists() and (left := int(KILLED.read_text())):
        KILLED.write_text(str(left - 1))
        os.kill(os.getpid(), signal.SIGKILL)
    if GARBLED.exists():
        GARBLED.unlink()
        print("warning: this is no JSON")
        sys.exit(0)
    if CUT_OFF.exists():
        CUT_OFF.unlink()
        return False
    return True


def main(args: list[str]) -> int:
    rows = json.loads(STORE.read_text()) if STORE.exists() else []
    command, rest, begins = args[0], args[1:], BEGINS.read_text() if BEGINS.exists() else "demo"
    with CALLS.open("a") as calls:
        calls.write(command + "\n")
    while HANGS.exists():
        time.sleep(0.05)
    if command == "where":
        print(json.dumps({"path": str(STORE.parent), "prefix": begins, "schema_version": 1}))
        return 0
    if HELD.exists():
        return refuse(
            "a maintenance operation is running on this workspace; retry when it completes: workspace gate busy"
        )
    if REFUSES.exists() and command in WRITES:
        return refuse(REFUSES.read_text())
    if DIES.exists() and command in WRITES:
        os.kill(os.getpid(), signal.SIGKILL)
    if command == "ready":
        waits = {link["issue_id"] for row in rows for link in row.get("dependencies", ())}
        begin = [row for row in rows if row["status"] == "open" and row["id"] not in waits]
        print(json.dumps(sorted(begin, key=lambda row: row.get("priority", 2))))
        return 0
    if command == "create":
        key = option(rest, "--id") or f"{begins}-{len(rows) + 1}"
        if not key.startswith(f"{begins}-"):
            return refuse(f"prefix mismatch: database uses '{begins}-' but ID '{key}' doesn't match")
        if any(row["id"] == key for row in rows):
            return refuse(f"{key} already exists; use bd update, or bd import for upsert semantics")
        row = {
            "id": key,
            "title": option(rest, "--title") or rest[0],
            "description": sys.stdin.read() if option(rest, "--body-file") == "-" else "",
            "status": "open",
            "labels": (option(rest, "--labels") or "").split(",") if option(rest, "--labels") else [],
            "created_at": now(),
            "updated_at": now(),
            "created_by": option(rest, "--actor") or "Ada Example",
            "issue_type": option(rest, "--type") or "task",
            "priority": int(option(rest, "--priority") or 2),
            "metadata": json.loads(option(rest, "--metadata") or "{}"),
            "acceptance_criteria": option(rest, "--acceptance") or "",
        }
        if notes := option(rest, "--notes"):
            row["notes"] = notes
        rows.append(row)
        if not save(rows):
            return refuse("the database is locked")
        print(json.dumps(row))
        return 0
    if command in {"update", "close", "show"}:
        found = [row for row in rows if row["id"] == rest[0]]
        if not found:
            print(f"Error: no issue found matching {rest[0]!r}", file=sys.stderr)
            return 1
        row = found[0]
        if command == "update":
            if "--claim" in rest:
                actor = option(rest, "--actor") or "Ada Example"
                if row.get("assignee") not in {None, "", actor}:
                    print(f"Error: {rest[0]} is already claimed by {row['assignee']}", file=sys.stderr)
                    return 1
                row.update(assignee=actor, status="in_progress", started_at=now())
            if notes := option(rest, "--append-notes"):
                row["notes"] = f"{row['notes']}\n{notes}" if row.get("notes") else notes
            if kind := option(rest, "--type"):
                row["issue_type"] = kind
            if priority := option(rest, "--priority"):
                row["priority"] = int(priority)
            labels = dict.fromkeys([*row["labels"], *options(rest, "--add-label")])
            row["labels"] = [label for label in labels if label not in options(rest, "--remove-label")]
            for pair in options(rest, "--set-metadata"):
                key, _, value = pair.partition("=")
                row.setdefault("metadata", {})[key] = value
            if acceptance := option(rest, "--acceptance"):
                row["acceptance_criteria"] = acceptance
            if status := option(rest, "--status"):
                row["status"] = status
                if status == "in_progress":
                    row.setdefault("started_at", now())
                if status != "closed":
                    row.pop("closed_at", None)
                    row.pop("close_reason", None)
            row["updated_at"] = now()
        waits = [link for link in row.get("dependencies", ()) if link.get("type") == "blocks"]
        if command == "close" and waits and "--force" not in rest:
            by = waits[0]["depends_on_id"]  # the real one says this as plain text, with no "Error:" before it
            print(
                f"cannot close blocked issue: {rest[0]} is blocked by [{by}] (use --force to override)", file=sys.stderr
            )
            return 1
        if command == "close":
            row.update(
                status="closed", close_reason=option(rest, "--reason") or "Closed", closed_at=now(), updated_at=now()
            )
        if command != "show" and not save(rows):
            return refuse("the database is locked")
        print(json.dumps([row]))
        return 0
    if command == "list":
        label, after = option(rest, "--label"), option(rest, "--updated-after")
        shown = [
            row
            for row in rows
            if (label is None or label in row["labels"]) and (after is None or row["updated_at"] > after)
        ]
        print(json.dumps(shown))
        return 0
    print(f"unknown command {command}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""What a new bead carries besides the text: kind, priority, labels and metadata, as the bead schema asks.

The vocabulary comes from `bead-schema.toml`. Issues ships a copy (`schema = N`); a tracker folder that holds a newer
one (higher `schema`) wins, and one that is missing or cannot be read leaves the copy in effect. A person's report is
never refused: what the form does not ask is guessed and named in `inferred`, or the bead is marked
`inferred=incomplete` for the next sweep. A Heinzel agent fills every field through `ReportFields`; whatever is
missing or not in the vocabulary is refused, all of it in one message.
"""

import importlib.metadata
import json
import re
import tomllib
from collections.abc import Mapping, Sequence
from contextlib import suppress
from importlib.resources import files
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from heinzel_issues._contract import TrackerError
from heinzel_issues._words import plain

SCHEMA_FILE = "bead-schema.toml"
INCOMPLETE = "incomplete"
"""`inferred` of a bead filed with what was known: the next sweep completes it."""
PERSON_REPO = "core"
"""A person reports through hz, so the report is about hz itself."""
SURFACES: Mapping[str, str] = {"cli": "cli", "web-session": "web", "web-device": "web"}
"""The area of the surface a report was sent from, by how the caller signed in."""
Kind = Literal["bug", "feature"]
Usable = Literal["no", "workaround", "looks"]
SEVERITY: Mapping[str, str] = {
    "no": "sev:critical",
    "workaround": "sev:minor",
    "looks": "sev:trivial",
}
"""Question 3, "Can you still use it?": not at all, with a workaround, it only looks wrong."""
SUGGESTED: Mapping[str, int] = {
    "sev:critical": 0,
    "sev:major": 1,
    "sev:minor": 2,
    "sev:trivial": 3,
}
_WRONG = re.compile(
    r"\b(bug|broken|break[s]?|crash\w*|error\w*|fail\w*|wrong|cannot|can't|can not|doesn't|does not|don't|"
    r"won't|isn't|not work\w*|stuck|free(?:ze|zes|zing)|frozen|hang[s]?|missing|lose[s]?|lost|disappear\w*)\b",
    re.IGNORECASE,
)
_VERSION = re.compile(r"^(\d+\.\d+\.\d+)(?:\+(\d+))?$")
_DEV = re.compile(r"^\d+\.\d+\.\d+\.dev\d+\+g([0-9a-f]{7,})")


class Vocabulary(BaseModel):
    """The words a bead may carry, as `bead-schema.toml` lists them."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    version: int = Field(alias="schema", ge=1)
    kinds: dict[str, str]
    headings: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    labels: dict[str, list[str]]
    metadata: dict[str, list[str]]

    def group(self, name: str) -> list[str]:
        """The labels of one group, e.g. `size`; none for a group this version does not have."""
        return self.labels.get(name, [])

    def known(self, label: str) -> bool:
        """Whether `label` is in the vocabulary: a kind or a label of any group."""
        return label in self.kinds or any(label in values for values in self.labels.values())


def _read(text: str) -> Vocabulary:
    return Vocabulary.model_validate(tomllib.loads(text))


def vendored() -> Vocabulary:
    """The copy Issues ships."""
    return _read(files("heinzel_issues").joinpath(SCHEMA_FILE).read_text(encoding="utf-8"))


def vocabulary(folder: Path | None) -> Vocabulary:
    """The tracker folder's vocabulary when it is newer than the shipped copy, else the copy."""
    own = vendored()
    if folder is None:
        return own
    try:
        found = _read((folder.expanduser() / SCHEMA_FILE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, ValidationError):
        return own
    return found if found.version > own.version else own


def running_version() -> str:
    """The running hz as the schema writes a version: `0.9.58`, or `main@<sha7>` for a development build."""
    try:
        version = importlib.metadata.version("heinzel")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
    if _VERSION.fullmatch(version):
        return version
    if dev := _DEV.match(version):
        return f"main@{dev.group(1)[:7]}"
    return version.split("+", 1)[0]


def guessed_kind(text: str) -> Kind:
    """Question 2 preselected from the text: something wrong, or something wanted. The view uses the same words."""
    return "bug" if _WRONG.search(text) else "feature"


class ReportFields(BaseModel):
    """Everything a Heinzel agent files with a finding: the whole schema, nothing guessed.

    The kind is the tag (`bug`, `feature`, ...); the bd type follows from it. `labels` are size, repo, area, severity
    (bugs), traits and waiting tags; kind and phase are set by Issues. `metadata` holds `via`, `source`, and may set
    `found_in` (default: the running hz) and `target`. Who filed it (`by=heinzel`) comes from the call, never from
    here.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str = Field(description="The kind tag: bug, feature, documentation, test, refactor or chore.")
    priority: int = Field(ge=0, le=3, description="0 now, 1 next release, 2 soon, 3 sometime.")
    labels: list[str] = Field(
        default_factory=list[str],
        max_length=24,
        description="Size, repo, area, more tags.",
    )
    metadata: dict[str, str] = Field(default_factory=dict[str, str], description="via, source, found_in, target.")
    acceptance: str = Field(
        default="",
        max_length=4000,
        description="Lines starting `- `, each answered yes or no.",
    )


def report_fields(text: str) -> ReportFields:
    """An agent's `fields` argument, a JSON object.

    Raises:
        TrackerError: If it is not JSON or not the shape of `ReportFields`, naming the first problem.
    """
    with suppress(ValueError, RecursionError):  # what is no JSON is refused below, with the place
        text = json.dumps(_plain(json.loads(text)))
    try:
        return ReportFields.model_validate_json(text)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "fields"
        msg = f"The fields are not valid: {where}: {first['msg']}."
        raise TrackerError(msg) from None


def _plain(value: object) -> object:
    """A JSON value with every text in it as every program can take it."""
    if isinstance(value, str):
        return plain(value)
    if isinstance(value, list):
        return [_plain(entry) for entry in cast("list[object]", value)]
    if isinstance(value, dict):
        return {plain(key): _plain(entry) for key, entry in cast("dict[str, object]", value).items()}
    return value


AGENT_KINDS = ("bug", "feature", "documentation", "test", "refactor", "chore")
"""What an agent may file here; decisions, spikes and epics need a deadline or children, so `sm work add` files them."""
AGENT_KEYS = ("via", "source", "found_in", "target")


class Filing(BaseModel):
    """What one `bd create` writes besides title and body."""

    model_config = ConfigDict(frozen=True)

    by: str
    type: str
    priority: int
    labels: list[str]
    metadata: dict[str, str]
    acceptance: str = ""

    def fields(self) -> dict[str, str]:
        """As `Tracker.create(..., fields=...)` takes them (ADR 0178): the tracker's own field names, as text."""
        given = {
            "type": self.type,
            "priority": str(self.priority),
            "metadata": json.dumps(self.metadata),
        }
        return given | ({"acceptance": self.acceptance} if self.acceptance else {})


def for_person(
    vocabulary: Vocabulary,
    text: str,
    kind: Kind | None,
    usable: Usable | None,
    surface: str | None,
) -> Filing:
    """A person's report: what the form asked, what is known, and the rest guessed or marked incomplete."""
    kind = kind or guessed_kind(text)
    labels = [kind, "phase:idea", PERSON_REPO]
    if area := SURFACES.get(surface or ""):
        labels.append(area)
    severity = SEVERITY.get(usable or "") if kind == "bug" else None
    if severity:
        labels.append(severity)
    # Never above P1 for a person's word; a feature is P2 until a checker says otherwise.
    priority = max(1, SUGGESTED[severity]) if severity else 2
    # Size, and for a bug the three headings, need a reader of the text; the next sweep completes them.
    metadata = {
        "by": "human",
        "via": "hz-issues",
        "found_in": running_version(),
        "inferred": INCOMPLETE,
    }
    return Filing(
        by="human",
        type=vocabulary.kinds[kind],
        priority=priority,
        labels=[label for label in labels if vocabulary.known(label)],
        metadata=metadata,
    )


def for_agent(vocabulary: Vocabulary, body: str, given: ReportFields) -> Filing:
    """A Heinzel agent's finding, checked against the vocabulary.

    Raises:
        TrackerError: Naming every field that is missing or not allowed, with the allowed values.
    """
    problems: list[str] = []
    if given.kind not in AGENT_KINDS or given.kind not in vocabulary.kinds:
        problems.append(f"kind {given.kind!r} is not one of {', '.join(AGENT_KINDS)}")
    labels = list(dict.fromkeys(given.labels))
    if unknown := [label for label in labels if not vocabulary.known(label)]:
        problems.append(f"labels not in the vocabulary: {', '.join(unknown)}")
    if set_here := [label for label in labels if label in vocabulary.kinds or label in vocabulary.group("phase")]:
        problems.append(f"kind and phase are set by Issues, not as labels: {', '.join(set_here)}")
    problems.extend(_counts(vocabulary, labels, given.kind))
    metadata = dict(given.metadata)
    if extra := sorted(set(metadata) - set(AGENT_KEYS)):
        problems.append(f"metadata keys not allowed here: {', '.join(extra)} (allowed: {', '.join(AGENT_KEYS)})")
    via = metadata.setdefault("via", "work")
    if via not in vocabulary.metadata.get("via", []):
        problems.append(f"via {via!r} is not one of {', '.join(vocabulary.metadata.get('via', []))}")
    if via != "hz-issues" and not metadata.get("source"):
        problems.append("source is required: a URL, bead id, path:line or ADR a reader can open")
    missing = [name for name in vocabulary.headings.get(given.kind, []) if f"## {name}" not in body]
    if missing:
        problems.append(f"the description needs the headings {', '.join(f'## {name}' for name in missing)}")
    if problems:
        raise TrackerError("The finding was not filed: " + "; ".join(problems) + ".")
    metadata.setdefault("found_in", running_version())
    return Filing(
        by="heinzel",
        type=vocabulary.kinds[given.kind],
        priority=given.priority,
        labels=[given.kind, "phase:idea", *labels],
        metadata={"by": "heinzel", **metadata},
        acceptance=given.acceptance,
    )


def _counts(vocabulary: Vocabulary, labels: Sequence[str], kind: str) -> list[str]:
    """The label counts of the schema: one size, a repo, an area; one severity on a bug and none elsewhere."""
    problems: list[str] = []

    def count(group: str) -> int:
        return sum(label in vocabulary.group(group) for label in labels)

    if count("size") != 1:
        problems.append(f"exactly one size is required: {', '.join(vocabulary.group('size'))}")
    for group in ("repo", "area"):
        if count(group) < 1:
            problems.append(f"at least one {group} is required")
    severities = count("severity")
    if kind == "bug" and severities != 1:
        problems.append(f"a bug needs exactly one severity: {', '.join(vocabulary.group('severity'))}")
    if kind != "bug" and severities:
        problems.append("only a bug has a severity")
    if kind != "bug" and (bug_only := [label for label in labels if label in {"flaky", "confirmed", "regression"}]):
        problems.append(f"only a bug carries {', '.join(bug_only)}")
    if "confirmed" in labels:
        problems.append("confirmed is set by `sm work confirm`, not at filing")
    if "size:xl" in labels:
        problems.append("size:xl is for epics only; split the work")
    return problems

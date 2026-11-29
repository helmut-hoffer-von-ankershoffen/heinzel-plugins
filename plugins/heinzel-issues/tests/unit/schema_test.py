"""The bead schema a report is filed under: the vocabulary, a person's answers and an agent's whole schema."""

import importlib.metadata
import json

import pytest

from heinzel_issues import ReportFields, TrackerError, vocabulary
from heinzel_issues._schema import (
    INCOMPLETE,
    for_agent,
    for_person,
    guessed_kind,
    report_fields,
    running_version,
    vendored,
)

pytestmark = pytest.mark.unit

BUG_BODY = "It crashes.\n\n## Steps to Reproduce\n1. Save.\n\n## Expected\nSaved.\n\n## Actual\nA crash."


def agent(**given: object) -> ReportFields:
    fields: dict[str, object] = {
        "kind": "bug",
        "priority": 1,
        "labels": ["size:s", "core", "web", "sev:major"],
        "metadata": {"source": "demo-7"},
        "acceptance": "- Saving no longer crashes",
    }
    return ReportFields.model_validate(fields | given)


def test_the_shipped_vocabulary_is_schema_1_with_every_kind_and_group():
    words = vendored()
    assert words.version == 1
    assert words.kinds["documentation"] == "task"
    assert set(words.labels) == {"phase", "size", "severity", "repo", "area", "trait", "waiting"}
    assert words.metadata["via"] == ["owner", "hz-issues", "work", "review", "sweep", "ci"]


@pytest.mark.parametrize(
    ("text", "wins"),
    [
        (None, False),
        ("schema = 2\n[kinds]\nbug = 'bug'\n[labels]\narea = ['moon']\n[metadata]\nvia = ['work']\n", True),
        ("schema = 1\n[kinds]\nbug = 'bug'\n[labels]\narea = ['moon']\n[metadata]\nvia = ['work']\n", False),
        ("schema = 3\n[kinds\n", False),
        ("schema = 'two'\n", False),
    ],
)
def test_a_newer_vocabulary_in_the_tracker_folder_wins_and_anything_else_leaves_the_shipped_one(tmp_path, text, wins):
    if text is not None:
        (tmp_path / "bead-schema.toml").write_text(text)
    words = vocabulary(tmp_path)
    assert (words.group("area") == ["moon"]) is wins
    assert vocabulary(None) == vendored()


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("The app crashes when I save", "bug"),
        ("Saving doesn't work any more", "bug"),
        ("The footer shows the wrong time", "bug"),
        ("The app freezes after waking up", "bug"),
        ("I would like a dark theme", "feature"),
        ("Please add an export to PDF", "feature"),
    ],
)
def test_question_2_is_preselected_from_the_text(text, kind):
    assert guessed_kind(text) == kind


@pytest.mark.parametrize(
    ("usable", "severity", "priority"),
    [("no", "sev:critical", 1), ("workaround", "sev:minor", 2), ("looks", "sev:trivial", 3), (None, None, 2)],
)
def test_a_persons_bug_takes_its_severity_from_question_3_and_never_a_priority_above_p1(usable, severity, priority):
    filing = for_person(vendored(), "It crashes", "bug", usable, "web-session")
    assert (filing.by, filing.type, filing.priority) == ("human", "bug", priority)
    expected = ["bug", "phase:idea", "core", "web", *([severity] if severity else [])]
    assert filing.labels == expected
    assert filing.metadata == {"by": "human", "via": "hz-issues", "found_in": running_version(), "inferred": INCOMPLETE}


def test_a_persons_request_is_a_p2_feature_with_no_severity_and_the_kind_guessed_when_not_given():
    filing = for_person(vendored(), "I would like a dark theme", None, "no", "daemon")
    assert (filing.type, filing.priority, filing.labels) == ("feature", 2, ["feature", "phase:idea", "core"])
    assert filing.fields() == {"type": "feature", "priority": "2", "metadata": json.dumps(filing.metadata)}


def test_an_agents_complete_finding_is_filed_by_heinzel_with_everything_in_one_set_of_fields():
    filing = for_agent(vendored(), BUG_BODY, agent())
    assert (filing.by, filing.type, filing.priority) == ("heinzel", "bug", 1)
    assert filing.labels == ["bug", "phase:idea", "size:s", "core", "web", "sev:major"]
    assert filing.metadata == {"by": "heinzel", "source": "demo-7", "via": "work", "found_in": running_version()}
    assert filing.fields()["acceptance"] == "- Saving no longer crashes"


def test_an_agents_finding_names_every_missing_or_unknown_field_at_once_and_is_not_filed():
    given = agent(
        kind="decision",
        labels=["moon", "bug", "phase:ready", "size:xl", "size:s"],
        metadata={"via": "telepathy", "by": "human", "fixed_in": "0.9.1"},
    )
    with pytest.raises(TrackerError) as refused:
        for_agent(vendored(), "No headings.", given)
    message = str(refused.value)
    for problem in (
        "kind 'decision' is not one of bug, feature, documentation, test, refactor, chore",
        "labels not in the vocabulary: moon",
        "kind and phase are set by Issues, not as labels: bug, phase:ready",
        "exactly one size is required",
        "at least one repo is required",
        "at least one area is required",
        "metadata keys not allowed here: by, fixed_in",
        "via 'telepathy' is not one of",
        "size:xl is for epics only",
    ):
        assert problem in message


def test_an_agents_bug_needs_its_severity_headings_and_a_source_and_a_feature_none_of_the_bug_tags():
    with pytest.raises(TrackerError, match=r"exactly one severity.*source is required.*## Steps to Reproduce"):
        for_agent(vendored(), "It crashes.", agent(labels=["size:s", "core", "web"], metadata={}))
    with pytest.raises(TrackerError, match="only a bug has a severity; only a bug carries flaky"):
        for_agent(vendored(), "Wanted.", agent(kind="feature", labels=["size:s", "core", "web", "sev:minor", "flaky"]))
    with pytest.raises(TrackerError, match="confirmed is set by `sm work confirm`"):
        for_agent(vendored(), BUG_BODY, agent(labels=["size:s", "core", "web", "sev:major", "confirmed"]))
    own = for_agent(
        vendored(), "Wanted.", agent(kind="feature", labels=["size:m", "plugin", "ui"], metadata={"via": "hz-issues"})
    )
    assert (own.type, own.metadata["via"]) == ("feature", "hz-issues")


def test_an_agents_fields_arrive_as_json_and_a_wrong_shape_says_where():
    assert report_fields(agent().model_dump_json()) == agent()
    with pytest.raises(TrackerError, match="The fields are not valid: priority: "):
        report_fields('{"kind": "bug", "priority": 7}')
    with pytest.raises(TrackerError, match="The fields are not valid: fields: Invalid JSON"):
        report_fields("not json")


@pytest.mark.parametrize(
    ("installed", "written"),
    [
        ("0.9.58", "0.9.58"),
        ("0.9.58+37", "0.9.58+37"),
        ("0.9.59.dev4+g1a2b3c4d5", "main@1a2b3c4"),
        ("0.9.59rc1", "0.9.59rc1"),
        (None, "unknown"),
    ],
)
def test_found_in_is_the_running_hz_as_the_schema_writes_versions(monkeypatch, installed, written):
    def version(name: str) -> str:
        if installed is None:
            raise importlib.metadata.PackageNotFoundError(name)
        return installed

    monkeypatch.setattr(importlib.metadata, "version", version)
    assert running_version() == written

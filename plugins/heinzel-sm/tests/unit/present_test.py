"""Detail pages read well on a phone: key facts whole, problems in words; the one card opens its page."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import ViewLet, WidgetLet
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm import ROUTES, module, render
from heinzel_sm._models import (
    Candidate,
    MainCi,
    Problem,
    Queue,
    QueueEta,
    QueueItem,
    Releases,
    Runners,
    SmSettings,
    Speed,
    Waiting,
)
from heinzel_sm._present import (
    clip,
    freeze_words,
    queue_page,
    release_glance,
    releases_page,
    runners_page,
)
from heinzel_sm._read import _reason, queue, releases, runners
from heinzel_sm._sm import SmClient

pytestmark = pytest.mark.unit


@pytest.fixture
def client(fake_sm):
    return SmClient(SmSettings(executable=str(fake_sm)), run=FakeRun(), background=False)


def test_clip_keeps_short_text_and_marks_a_cut():
    assert clip("  a  b ", 5) == "a b"
    assert clip("abcdefgh", 5) == "abcd…"


def test_stored_health_proof_does_not_imply_a_current_observation(client):
    value = releases(client)
    assert (value.running, value.live) == (None, "1.4.2")
    versions = next(section for section in releases_page(value).sections if section.title == "Versions").rows
    assert versions[-1].tone == "neutral"
    page = releases_page(value).model_dump_json()
    assert "Current version not reported" in page
    assert "Running on the Mini" not in page


def test_an_idle_release_shows_the_published_version():
    page = releases_page(Releases(published="1.4.2", accepted="1.4.2", live="1.4.2"))
    assert (page.headline, page.tone) == ("Stable v1.4.2 · no active cut", "ok")
    assert [row.label for row in page.sections[0].rows] == ["Published and accepted"]  # one version, said once
    assert releases_page(Releases(blockers=["x"], active=True, version="1.4.3")).tone == "bad"


def test_the_releases_page_lists_flight_versions_stages_and_notes(client):
    page = releases_page(releases(client))
    assert page.headline == "v1.4.3: candidate CI"
    assert [section.title for section in page.sections] == [
        "Versions",
        "Stages of v1.4.3",
        "Recent releases",
        "From sm",
    ]
    assert page.commands == ["sm why", "sm release", "sm why 1.4.3"]
    assert "Release actions" not in {section.title for section in page.sections}
    blocked = releases_page(Releases(active=True, version="1.4.3", blockers=["Lint failed"], next="Lint failed"))
    assert [(row.label, row.tone) for row in blocked.sections[0].rows][-1] == ("Blocker", "bad")


def row_of(item):
    """The only pull request of a queue whose main is green, as the page lists it."""
    page = queue_page(Queue(items=[item], main=MainCi(state="green")))
    [row] = next(section for section in page.sections if section.title == "Pull requests").rows
    return row


def test_a_pull_request_row_is_repo_number_and_a_linked_title():
    item = QueueItem(
        key="1205",
        state="queued",
        reason="waiting 3 min: checks pending: Tests (shard 1/4)",
        repo="example-org/steuermaschine",
        number=239,
        title="Show the release candidates in a widget on Today",
        url="https://github.com/example-org/steuermaschine/pull/239",
    )
    row = row_of(item)
    assert (row.label, row.value) == ("sm #239", "waiting for CI")
    assert row.detail == f"{item.title} · waiting 3 min: checks pending: Tests (shard 1/4)"
    assert row.href == "https://github.com/example-org/steuermaschine/pull/239"


NOTE = "state/merge-freeze since 12-18 08:47; sm release resume 0.9.99rc5 unfinished (before PyPI); it lifts the freeze"


def test_the_freeze_names_its_release_and_suppresses_speculative_merge_times():
    items = [
        QueueItem(key="a", state="queued", reason="waiting 3 min: checks pending: Tests", repo="o/heinzel", number=5),
        QueueItem(key="b", state="needs work", reason="merge conflicts", repo="o/heinzel", number=6, idle_days=6),
        QueueItem(key="c", state="needs work", reason="merge conflicts", repo="o/heinzel", number=7, idle_days=1),
    ]
    eta = QueueEta(after_blockers=True, items=[{"key": "a", "minutes": 12.0}])
    value = Queue(items=items, freeze=True, freeze_note=NOTE, eta=eta, main=MainCi(state="green"))
    page = queue_page(value)
    assert page.headline.startswith("3 wait to get in, 1 of them needs somebody, 1 left for days")
    assert [(row.label, row.value) for row in page.sections[0].rows] == [
        ("Core #7", "Resolve conflicts"),
        ("Core #5", "waiting for CI"),
        ("Core #6", "idle"),
    ]
    assert "ETA" not in page.model_dump_json()
    assert "Queue estimate" not in page.model_dump_json()
    assert freeze_words(value) == "Merge freeze: release 0.9.99rc5 cutting since 08:47"


def test_idle_pull_requests_that_need_work_do_not_turn_the_queue_to_attention():
    idle = QueueItem(key="x", state="needs work", repo="o/heinzel", number=9, idle_days=9)
    fresh = idle.model_copy(update={"idle_days": 1})
    assert queue_page(Queue(items=[idle], main=MainCi(state="green"))).tone == "ok"
    assert queue_page(Queue(items=[fresh], main=MainCi(state="green"))).tone == "warn"
    row = next(
        s for s in queue_page(Queue(items=[idle], main=MainCi(state="green"))).sections if s.title == "Pull requests"
    ).rows[0]
    assert (row.label, row.value) == ("Core #9", "idle")


def test_the_queue_page_lists_as_many_as_it_counts():
    one = QueueItem(key="x", state="queued", repo="o/heinzel", number=9)
    page = queue_page(Queue(items=[one], main=MainCi(state="green"), waiting=Waiting(all=3, needs=0)))
    rows = next(section for section in page.sections if section.title == "Pull requests").rows
    assert page.headline.startswith("3 wait to get in")
    assert [row.label for row in rows] == ["Core #9", "2 more"]


def test_an_empty_queue_with_a_freeze_says_both():
    page = queue_page(Queue(freeze=True, main=MainCi(state="green")))
    assert page.headline.startswith("nothing waits to get in")
    assert (page.sections[-1].rows[-1].label, page.sections[-1].rows[-1].value) == ("Merge freeze", "on")


def test_the_queue_page_keeps_every_reason_whole(client):
    value = queue(client)
    long = QueueItem(key="2099", state="queued", reason="x " * 200)
    page = queue_page(value.model_copy(update={"items": [*value.items, long]}))
    rows = next(section for section in page.sections if section.title == "Pull requests").rows
    assert rows[-1].detail == long.reason.strip() or rows[-1].detail == long.reason
    assert page.headline == "4 wait to get in, 1 left for days · main CI red · merging held"
    assert page.tone == "bad"
    main = next(section for section in page.sections if section.title == "main")
    assert [row.label for row in main.rows] == ["Run", "Failing", "Failing", "Merge freeze"]
    assert page.model_dump_json().count("main CI red") == 1


def test_queue_tones():
    assert queue_page(Queue(main=MainCi(state="green"))).tone == "ok"
    assert queue_page(Queue(main=MainCi(state="green"), freeze=True)).tone == "warn"
    assert queue_page(Queue(main=MainCi(state="running", last_completed="green"))).headline.endswith(
        "main CI running (last green)"
    )
    assert queue_page(Queue()).headline == "nothing waits to get in · main CI unknown"


def test_the_runners_page(client):
    value = runners(client, "heinzel-mac")
    page = runners_page(value)
    assert page.headline == "Registered runners · 2 of 3 online · 1 busy · 2 GitHub jobs"
    assert [section.title for section in page.sections] == [
        "Host details",
        "Speed gain, last 7 days",
        "Self-hosted runners",
        "VMs",
        "Active GitHub jobs",
        "Waiting for a runner",
        "Job history, last 24 hours",
    ]
    assert page.commands == ["sm status --runners"]
    assert next((row.label, row.value) for row in page.sections[2].rows) == ("Registered", "2 online, 1 busy")
    detail = page.sections[-1].rows[1].detail or ""
    assert detail.startswith("sm · build-mac · 15 Jan ")
    assert detail.endswith("· took 3 min · waited 12 s")
    assert runners_page(Runners()).tone == "bad"


def test_an_old_sm_shows_only_that_it_needs_a_newer_one():
    problem = Problem(kind="outdated", message="Needs sm ≥ the version with --runners.", fix="Update sm.")
    page = runners_page(Runners(problem=problem))
    assert (page.headline, page.sections, page.problem) == ("Needs sm ≥ the version with --runners.", [], None)


@pytest.mark.parametrize(("page", "value"), [(releases_page, Releases), (queue_page, Queue), (runners_page, Runners)])
def test_a_signed_out_gh_is_a_readable_page(page, value):
    problem = Problem(
        kind="signed-out", message="The GitHub CLI (gh) is signed out on this Mac.", fix="Run gh auth login."
    )
    assert page(value(problem=problem)).problem == problem


def test_the_one_card_opens_flow_and_offers_the_menu_bar():
    widgets = {let.name: let for let in module.lets if isinstance(let, WidgetLet)}
    views = {let.route: let for let in module.lets if isinstance(let, ViewLet)}
    assert {name: let.detail.path for name, let in widgets.items()} == {"flow": ROUTES["flow"]}
    # a menu bar that showed one of the four earlier cards keeps a card
    assert widgets["flow"].replaces == ("releases", "merge-queue", "runners", "issues")
    assert set(views) == set(ROUTES.values())
    assert all(let.menu_bar == "medium" for let in widgets.values())
    assert all(view.slot == "page" for view in views.values())


def test_the_terminal_render_shows_fix_sections_and_details(client):
    table = render(runners_page(runners(client, "heinzel-mac")))
    assert table.row_count > 10
    problem = Problem(kind="busy", message="sm is busy.", fix="Later.")
    assert render(releases_page(Releases(problem=problem))).row_count == 1


def test_an_offline_runner_is_a_stale_registration_with_its_reason_never_a_red_busy(client):
    value = runners(client, "heinzel-mac")
    gone = value.runners[2].model_copy(update={"busy": True})
    page = runners_page(value.model_copy(update={"runners": [*value.runners[:2], gone]}))
    rows = page.sections[2].rows
    assert [(row.value, row.tone) for row in rows] == [
        ("2 online, 1 busy", "warn"),
        ("offline, stale registration", "warn"),
    ]
    assert rows[1].detail is not None
    assert "VM is gone" in rows[1].detail
    assert "GitHub still marks it busy" in rows[1].detail


@pytest.mark.parametrize(
    ("hosted", "own", "tone"),
    [(5.0, 12.0, "warn"), (12.0, 5.0, "ok"), (5.0, 5.0, "neutral"), (None, 5.0, "neutral")],
)
def test_the_speed_rows_are_green_only_when_self_hosted_is_faster(client, hosted, own, tone):
    value = runners(client, "heinzel-mac").model_copy(
        update={
            "speed_hosted": Speed(wait_median_minutes=hosted, run_median_minutes=hosted, runs=1),
            "speed_self_hosted": Speed(wait_median_minutes=own, run_median_minutes=own, runs=1),
        }
    )
    speed = runners_page(value).sections[1]
    assert speed.title == "Speed gain, last 7 days"
    assert [row.tone for row in speed.rows] == [tone, tone]


def test_job_outcomes_add_up_to_the_job_count(client):
    value = runners(client, "heinzel-mac").model_copy(
        update={"jobs_total": 648, "jobs_succeeded": 327, "jobs_failed": 25, "jobs_cancelled": 18}
    )
    history = next(s for s in runners_page(value).sections if s.title.startswith("Job history")).rows[0]
    assert history.detail == "327 succeeded, 25 failed, 18 cancelled, 278 skipped or without a result"


def test_an_empty_queue_names_no_eta_and_needs_work_shows_its_failure():
    value = Queue(eta=QueueEta(total_minutes=0, after_blockers=True), main=MainCi(state="green"))
    assert "ETA" not in queue_page(value).model_dump_json()
    assert "Queue estimate" not in queue_page(value).model_dump_json()
    entry = {"status": "needs work", "detail": "checks Coverage", "wait_reason": "checks pending: plugin"}
    assert _reason(entry) == "checks Coverage"
    assert _reason(entry | {"status": "queued"}) == "checks pending: plugin"


@pytest.mark.parametrize(("recorded", "detail"), [("1.4.2", "proof: v1.4.2"), ("", "no health proof")])
def test_the_releases_page_says_running_but_unproven(fake_sm, recorded, detail):
    release = json.loads((FIXTURES / "release.json").read_text())
    release["state"] = {**release.get("state", {}), "live": recorded, "running": "1.4.9"}
    unproven_stages = (FIXTURES / "why-1.4.3.json").read_text()  # no stage of either version has a health proof
    answers = {("release",): (0, json.dumps(release), "")}
    if not recorded:
        answers[("why", "1.4.2")] = (0, unproven_stages, "")
    value = releases(SmClient(SmSettings(executable=str(fake_sm)), run=FakeRun(answers), background=False))
    assert (value.unproven, value.live) == ("1.4.9", recorded or None)
    assert releases_page(value).tone != "ok"
    versions = next(s for s in releases_page(value).sections if s.title == "Versions").rows
    assert (versions[-1].label, versions[-1].value, versions[-1].tone) == ("Running", "v1.4.9", "warn")
    assert "Live" not in [r.label for r in versions]


def _sample(fake_sm, **overrides):
    data = json.loads((FIXTURES / "runners.json").read_text()) | overrides
    run = FakeRun({("status", "--runners"): (0, json.dumps(data), "")})
    return runners(SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False), "heinzel-mac")


@pytest.mark.parametrize("reason", ["workflow runs: private", "jobs of 2 of 7 runs", "jobs: private"])
def test_failed_job_reads_do_not_turn_into_idle_runners(fake_sm, reason):
    value = _sample(fake_sm, unread=[reason], jobs_now=[])
    page = runners_page(value)
    assert page.headline == "Registered runners · 2 of 3 online · 1 busy · GitHub jobs unknown"
    assert page.tone == "warn"
    assert value.macos_queued is None
    assert value.macos_wait_median is None
    assert value.wait_hosted is None
    assert value.speed_hosted is None
    assert page.sections[-3].empty == "Job data unavailable."
    assert page.sections[-1].rows[0].value == "Incomplete"
    assert "private" not in page.model_dump_json()


def test_registration_failure_keeps_the_observed_release_jobs(fake_sm):
    jobs = [{"label": label, "job": label} for label in ("heinzel-mac-release", "ubuntu", "other-mac-ci")]
    value = _sample(fake_sm, unread=["runners: private"], runners=[], jobs_now=jobs)
    assert [job.job for job in value.jobs_now] == ["heinzel-mac-release"]
    page = runners_page(value)
    assert page.headline == "Registered runners · Runners unknown · Busy count unknown · 1 GitHub job"
    assert page.tone == "warn"
    assert page.sections[2].empty == "Registration data unavailable."
    assert "0 online" not in page.headline
    assert "private" not in page.model_dump_json()


@pytest.mark.parametrize("unread", [None, [{}], ["unrecognized diagnostic"]])
def test_unrecognized_diagnostics_do_not_look_like_valid_zero_counts(fake_sm, unread):
    value = _sample(fake_sm, unread=unread, runners=[], jobs_now=[])
    assert not value.registrations_complete
    assert not value.jobs_complete
    assert not value.history_complete


def test_missing_samples_and_a_real_zero_are_distinct(fake_sm):
    missing = _sample(fake_sm, runners=[{"name": "unread"}], jobs_now=None, jobs_24h={})
    assert not missing.registrations_complete
    assert not missing.jobs_complete
    assert not missing.history_complete
    idle = _sample(fake_sm, unread=["RUNNERS_ENABLED: private"], runners=[], jobs_now=[])
    assert idle.registrations_complete
    assert idle.jobs_complete
    assert idle.history_complete
    assert "0 GitHub jobs" in runners_page(idle).headline


def test_unscoped_freeze_is_ambiguous_but_release_receipt_still_names_the_cut():
    from heinzel_sm._models import QueueStats
    from heinzel_sm._overview import plain_blocker

    blocker = "merge freeze (incident)"
    value = Queue(freeze=True, stats=QueueStats(blockers=[blocker]))
    assert plain_blocker(blocker, main_green=True) == "merge freeze (owner unconfirmed)"
    assert "owner unconfirmed" in freeze_words(value)
    assert "incident" not in queue_page(value).model_dump_json()
    assert "0.9.99rc5" in freeze_words(value.model_copy(update={"freeze_note": NOTE}))


def test_a_hosted_job_does_not_inflate_a_zero_self_hosted_total(fake_sm):
    day = {"total": 0, "failed": 0, "succeeded": 0, "cancelled": 0, "jobs": [{"job": "Hosted", "hosted": True}]}
    value = _sample(fake_sm, jobs_24h=day)
    assert value.jobs_total == 0
    assert value.history_complete
    assert runners_page(value).sections[-1].rows[0].value == "0"


def test_runner_api_removes_failed_probe_details(fake_sm):
    host = {"name": "builder", "error": "private", "reasons": ["private"], "availability": "offline", "busy_slots": 2}
    value = _sample(fake_sm, hosts=[host])
    assert "private" not in value.model_dump_json()
    assert value.hosts[0].busy_slots is None
    assert value.hosts[0].availability != "offline"


def test_diverged_pr_has_one_readable_action_even_if_the_queue_marked_it_armed():
    item = QueueItem(
        key="1376",
        repo="o/heinzel",
        number=1376,
        state="queued",
        reason="green checks and unmerged for 84 min: branch is diverged against main",
        title="test: cover settings and loopback hygiene in every preflight",
    )
    row = row_of(item)
    assert (row.label, row.value, row.tone) == ("Core #1376", "Update branch", "warn")
    assert item.title in row.detail


def test_short_title_stays_visible_and_missing_wait_time_is_not_zero():
    item = QueueItem(key="1", repo="o/heinzel", number=1, state="queued", title="Fix wake", reason="checks pending")
    row = row_of(item)
    assert (row.label, row.value, row.detail) == ("Core #1", "waiting for CI", "Fix wake · checks pending")


@pytest.mark.parametrize(
    ("reason", "said", "tone"),
    [
        ("merge rule: #1376 (1b34e0aa): required checks not green: CI OK", "Checks not green yet", "warn"),
        ("waiting 10 min: GitHub mergeStateStatus UNKNOWN", "waiting for CI", "neutral"),
        ("failing checks: Lint, contracts and types", "Fix failing checks", "bad"),
        ("not armed: main's CI run 123 has not completed", "Waiting for main", "warn"),
    ],
)
def test_unconfirmed_is_not_failure(reason, said, tone):
    item = QueueItem(key="1", repo="o/heinzel", number=1, state="queued", reason=reason)
    row = row_of(item)
    assert (row.value, row.tone) == (said, tone)


RELEASE_NOW = datetime(2026, 1, 15, 10, 6, tzinfo=UTC)
RELEASE_FACTS = Releases(activity_at=RELEASE_NOW, metrics_at=RELEASE_NOW, metrics_complete=True, accepted_rc="1.5.0rc3")


def test_the_active_cut_precedes_parallel_acceptance_and_the_last_accepted_version():
    active = Candidate(version="1.5.0rc5", stage="release PR CI", elapsed_minutes=18, testflight="archive in progress")
    tail = Candidate(version="1.5.0rc4", stage="tail running", testflight="upload accepted")
    value = RELEASE_FACTS.model_copy(update={"active": True, "version": active.version, "candidates": [tail, active]})
    assert release_glance(value, RELEASE_NOW).lines == [
        "Release v1.5.0rc5 · release PR CI · 18 min elapsed · +1 in flight",
        "TestFlight: archive in progress",
        "Last accepted v1.5.0rc3",
    ]


def test_the_internal_build_waiting_for_publication_is_named_without_raw_details():
    status = "build 82 of an unpublished tag, internal group only, waiting for the publish since 2026-01-15t10:05:00z"
    item = Candidate(version="1.5.0rc5", stage="tagged", testflight=status)
    value = RELEASE_FACTS.model_copy(update={"active": True, "version": item.version, "candidates": [item]})
    assert release_glance(value, RELEASE_NOW).lines[1] == "TestFlight: waiting for publication"


def test_an_accepted_build_keeps_its_testflight_status_on_the_accepted_line():
    value = RELEASE_FACTS.model_copy(update={"accepted_rc_testflight": "upload accepted; group not reported"})
    glance = release_glance(value, RELEASE_NOW)
    assert glance.lines == [
        "No release in flight",
        "Last accepted v1.5.0rc3 · TestFlight: upload accepted; group not reported",
    ]


def test_a_published_candidate_waits_for_acceptance_without_a_prediction():
    candidate = Candidate(version="1.5.0rc4", stage="tail running", next_stage="accepted", elapsed_minutes=21)
    value = RELEASE_FACTS.model_copy(update={"candidates": [candidate]})
    assert release_glance(value, RELEASE_NOW).lines == [
        "Release v1.5.0rc4 · awaiting acceptance · 21 min elapsed",
        "Last accepted v1.5.0rc3",
    ]


@pytest.mark.parametrize(
    ("elapsed", "median", "eta", "blockers", "hint"),
    [
        (14, 30, 16, [], "Publication in about 16 min"),
        (39, 30, None, [], "Publication past the usual 30 min"),
        (14, None, None, [], ""),
        (14, 30, 16, ["checks failed"], ""),
    ],
)
def test_publication_estimate_is_measured_and_withheld_when_blocked(elapsed, median, eta, blockers, hint):
    candidate = Candidate(
        version="1.5.0rc4",
        stage="release PR CI",
        next_stage="published",
        elapsed_from="request",
        elapsed_minutes=elapsed,
        median_minutes=median,
        eta_minutes=eta,
    )
    value = RELEASE_FACTS.model_copy(
        update={"active": True, "version": candidate.version, "candidates": [candidate], "blockers": blockers}
    )
    glance = release_glance(value, RELEASE_NOW)
    assert glance.lines[1:-1] == ([hint] if hint else [])
    assert ("blocked at release PR CI" in glance.lines[0]) == bool(blockers)


@pytest.mark.parametrize(
    ("update", "line", "tone"),
    [
        ({}, "No release in flight", "neutral"),
        ({"metrics_at": None}, "Release status incomplete", "warn"),
        ({"unread": "receipt unavailable"}, "Release status incomplete", "warn"),
        ({"activity_at": RELEASE_NOW - timedelta(hours=1)}, "Release status is stale", "warn"),
        ({"activity_at": None}, "Release status unavailable", "warn"),
        ({"candidates": [Candidate(version="1.5.0rc4", stage="rejected")]}, "Release v1.5.0rc4 · rejected", "bad"),
        ({"candidates": [Candidate(version="1.5.0rc2", stage="rejected")]}, "No release in flight", "neutral"),
    ],
)
def test_idle_incomplete_stale_failed_and_superseded_releases_read_differently(update, line, tone):
    glance = release_glance(RELEASE_FACTS.model_copy(update=update), RELEASE_NOW)
    assert (glance.lines[0], glance.tone) == (line, tone)
    assert len(glance.lines) == (1 if line in {"Release status is stale", "Release status unavailable"} else 2)

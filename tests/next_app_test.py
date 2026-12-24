"""A new SDK must not leave the versionless app installer without a verified composition."""

import hashlib
import io
import json
import runpy
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
SELECT = runpy.run_path(str(Path(__file__).parents[1] / "scripts/next_app.py"))["select"]


@pytest.mark.parametrize(
    "case", ["held", "changed-plugins", "partial", "changed-core", "changed-wheel", "app-exists", "changed-pins"]
)
def test_recovery_selects_only_the_exact_held_sdk(case, monkeypatch):
    scope = SELECT.__globals__
    repository, core = scope["PLUGINS_REPOSITORY"], scope["CORE_REPOSITORY"]
    plugins_sha, core_sha, digest = "a" * 40, "b" * 40, "c" * 64
    pins = '{"bound":true}'
    environment = {
        "RECOVERY_MARKER": f"dep-123-{hashlib.sha256(pins.encode()).hexdigest()}",
        "EXPECTED_PLUGINS_SHA": plugins_sha,
        "EXPECTED_CORE_VERSION": "1.2.3",
        "EXPECTED_CORE_SHA": core_sha,
        "EXPECTED_CORE_WHEEL_SHA256": digest,
        "DEPENDENCY_PINS": pins + " " if case == "changed-pins" else pins,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_SHA": "d" * 40 if case == "changed-plugins" else plugins_sha,
    }
    if case == "partial":
        del environment["EXPECTED_CORE_WHEEL_SHA256"]
    filename = "heinzel-1.2.3-py3-none-any.whl"
    release = {
        "draft": False,
        "prerelease": True,
        "assets": [{"name": filename, "digest": "sha256:" + ("d" * 64 if case == "changed-wheel" else digest)}],
    }
    monkeypatch.setitem(
        scope, "find_release", lambda repo, _: release if repo == core or case == "app-exists" else None
    )
    monkeypatch.setitem(scope, "tag_revision", lambda *_: "d" * 40 if case == "changed-core" else core_sha)
    monkeypatch.setitem(scope, "api", lambda *_args, **_kw: None)
    monkeypatch.setitem(scope, "package", lambda *_: pytest.fail("held recovery must not wait for PyPI"))
    recover = scope["recovery_selection"]
    if case != "held":
        with pytest.raises(ValueError, match="Recovery|already exists"):
            recover(repository, "", "", environment)
        return
    assert recover(repository, "", "", environment) == {
        "version": "1.2.3",
        "core_wheel": f"https://github.com/{core}/releases/download/v1.2.3/{filename}",
    }


CORE_RELEASES = "repos/helmut-hoffer-von-ankershoffen/heinzel/releases?per_page=30&page=1"


def core_release(version, *, prerelease=False, draft=False, manifest=True, marker=False):
    names = (
        [f"heinzel-{version}-py3-none-any.whl"] + ["artifact-manifest.json"] * manifest + ["acceptance.json"] * marker
    )
    return {
        "tag_name": f"v{version}",
        "prerelease": prerelease,
        "draft": draft,
        "assets": [{"name": name} for name in names],
    }


@pytest.fixture
def releases(monkeypatch):
    metadata = {
        "info": {"version": "1.2.3"},
        "urls": [{"filename": "heinzel-1.2.3-py3-none-any.whl", "yanked": False, "digests": {"sha256": "a" * 64}}],
    }
    sdk = {"assets": [{"name": "heinzel-1.2.3-py3-none-any.whl", "digest": "sha256:" + "a" * 64}]}
    responses = {
        "app": None,
        "repos/example/plugins/git/ref/tags/app-v1.2.3": None,
        "repos/helmut-hoffer-von-ankershoffen/heinzel/releases/tags/v1.2.3": sdk,
        CORE_RELEASES: [core_release("1.2.3")],
    }

    def package(version, **_):
        assert version, "the project-level PyPI JSON must never pick a version"
        return metadata

    monkeypatch.setitem(SELECT.__globals__, "package", package)
    monkeypatch.setitem(SELECT.__globals__, "api", lambda path, **_: responses[path])
    monkeypatch.setitem(SELECT.__globals__, "find_release", lambda *_: responses["app"])
    return metadata, sdk, responses


def test_schedule_selects_a_new_published_sdk_without_plugin_or_core_builds(releases):
    chosen = SELECT("example/plugins")
    assert chosen["version"] == "1.2.3"
    assert chosen["core_wheel"].endswith("/v1.2.3/heinzel-1.2.3-py3-none-any.whl")


def existing_app(releases, monkeypatch, change=lambda _profile: None):
    artifacts = []
    for name, version, digest in (("heinzel", "1.2.3", "a" * 64), ("heinzel-harbor", "4.5.6", "b" * 64)):
        filename = f"{name.replace('-', '_')}-{version}-py3-none-any.whl"
        artifacts.append(
            {
                "name": name,
                "version": version,
                "filename": filename,
                "sha256": digest,
                "url": f"https://github.com/example/plugins/releases/download/app-v1.2.3/{filename}",
            }
        )
    profile = {"format": 2, "sdk": 1, "core_version": "1.2.3", "artifacts": artifacts}
    change(profile)
    content = json.dumps(profile).encode()
    release = {
        "draft": False,
        "assets": [
            {"name": "standard.json", "digest": "sha256:" + hashlib.sha256(content).hexdigest(), "size": len(content)},
            *({"name": a["filename"], "digest": "sha256:" + a["sha256"]} for a in artifacts),
        ],
    }
    monkeypatch.setitem(SELECT.__globals__, "download", lambda *_: content)
    releases[2]["app"] = release
    return release


@pytest.mark.parametrize("profile_format", [1, 2])
def test_an_existing_complete_app_is_immutable_even_when_its_lifecycle_is_legacy(releases, monkeypatch, profile_format):
    existing_app(releases, monkeypatch, lambda profile: profile.update(format=profile_format))
    assert SELECT("example/plugins") is None


@pytest.mark.parametrize("field", ["version", "filename", "url"])
def test_a_profile_rejected_by_installer_field_bounds_is_not_a_complete_app(releases, monkeypatch, field):
    def change(profile):
        artifact = profile["artifacts"][1]
        if field == "version":
            artifact["version"] = "1" * 81
            artifact["filename"] = f"heinzel_harbor-{artifact['version']}-py3-none-any.whl"
        elif field == "filename":
            artifact["name"] = "heinzel-" + "h" * 240
            artifact["filename"] = f"{artifact['name'].replace('-', '_')}-4.5.6-py3-none-any.whl"
        else:
            artifact["url"] = "https://github.com/" + "h" * 4096
        if field != "url":
            artifact["url"] = f"https://github.com/example/plugins/releases/download/app-v1.2.3/{artifact['filename']}"

    existing_app(releases, monkeypatch, change)
    with pytest.raises(ValueError, match="installer contract"):
        SELECT("example/plugins")


@pytest.mark.parametrize(
    "problem", ["missing-provider", "wrong-provider-hash", "wrong-profile-hash", "invalid-profile"]
)
def test_a_published_partial_or_corrupt_app_requires_review_instead_of_a_false_noop(releases, monkeypatch, problem):
    change = (lambda profile: profile.update(sdk=2)) if problem == "invalid-profile" else lambda _: None
    release = existing_app(releases, monkeypatch, change)
    if problem == "missing-provider":
        release["assets"].pop()
    elif problem == "wrong-provider-hash":
        release["assets"][-1]["digest"] = "sha256:" + "c" * 64
    elif problem == "wrong-profile-hash":
        release["assets"][0]["digest"] = "sha256:" + "c" * 64
    with pytest.raises(ValueError, match="operator review"):
        SELECT("example/plugins")


@pytest.mark.parametrize("state", ["draft-at-old-main", "prerelease-at-old-main", "tag-with-no-release"])
def test_an_existing_identity_never_recomposes_at_a_new_main_revision(releases, state):
    if state == "draft-at-old-main":
        releases[2]["app"] = {"draft": True, "target_commitish": "older-immutable-commit"}
    elif state == "prerelease-at-old-main":
        releases[2]["app"] = {"draft": False, "prerelease": True, "target_commitish": "older-immutable-commit"}
    else:
        releases[2]["repos/example/plugins/git/ref/tags/app-v1.2.3"] = {"object": {"sha": "older-immutable-commit"}}
    with pytest.raises(ValueError, match="operator review"):
        SELECT("example/plugins")


@pytest.mark.parametrize(
    "version",
    [
        "1.2",
        "01.2.3",
        "1.2.3rc0",
        "1.2.3RC1",
        "1.2.3rc01",
        "1.2.3rc1.dev1",
        "1.2.3a1",
        "1.2.3rc1+local",
        "1.2.3.dev1",
        "1.2.3+local",
    ],
)
def test_nonstable_or_noncanonical_sdk_versions_are_not_app_releases(releases, version):
    releases[0]["info"]["version"] = version
    with pytest.raises(ValueError, match="canonical stable or release-candidate"):
        SELECT("example/plugins", version=version, core_wheel="https://github.com/any.whl")


def test_explicit_sdk_metadata_must_match_the_selected_version(releases):
    url = "https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/download/v1.2.4/heinzel-1.2.4-py3-none-any.whl"
    with pytest.raises(ValueError, match="metadata does not match"):
        SELECT("example/plugins", version="1.2.4", core_wheel=url)


@pytest.mark.parametrize("incomplete", ["draft", "missing-wheel", "yanked"])
def test_partially_published_sdks_do_not_start_composition(releases, incomplete):
    metadata, sdk, _ = releases
    if incomplete == "draft":
        sdk["draft"] = True
    elif incomplete == "missing-wheel":
        sdk["assets"] = []
    else:
        metadata["urls"][0]["yanked"] = True
    assert SELECT("example/plugins") is None


def test_mismatched_sdk_bytes_fail_before_any_composition(releases):
    releases[1]["assets"][0]["digest"] = "sha256:" + "b" * 64
    with pytest.raises(ValueError, match="does not match"):
        SELECT("example/plugins")


def test_explicit_unreviewed_core_urls_are_rejected(releases):
    with pytest.raises(ValueError, match="official immutable"):
        SELECT("example/plugins", version="1.2.3", core_wheel="https://example.test/not-the-sdk.whl")


def test_a_dev_build_never_becomes_an_app(releases):
    selected = SELECT.__globals__["selected"]
    wheel = "https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/download/v0.9.10.dev7/heinzel-0.9.10.dev7-py3-none-any.whl"
    with pytest.raises(ValueError, match="stable"):
        selected("owner/repo", "0.9.10.dev7", wheel)


def _core_releases(monkeypatch, releases, app=None):
    monkeypatch.setitem(SELECT.__globals__, "api", lambda *_args, **_kwargs: releases)
    monkeypatch.setitem(SELECT.__globals__, "find_release", lambda *_args: app)


def test_a_held_core_release_gets_a_prerelease_app(monkeypatch):
    filename = "heinzel-1.2.3-py3-none-any.whl"
    _core_releases(monkeypatch, [{"tag_name": "v1.2.3", "prerelease": True, "assets": [{"name": filename}]}])
    chosen = SELECT.__globals__["select_held"]("owner/repo")
    assert chosen["version"] == "1.2.3"
    assert chosen["core_wheel"].endswith(f"/v1.2.3/{filename}")


@pytest.mark.parametrize(
    "release",
    [
        {"tag_name": "v1.2.3", "prerelease": False, "assets": [{"name": "heinzel-1.2.3-py3-none-any.whl"}]},
        {"tag_name": "v1.2.3.dev4", "prerelease": True, "assets": []},
        {"tag_name": "v1.2.3", "prerelease": True, "assets": []},
    ],
)
def test_only_a_complete_held_final_is_composed(monkeypatch, release):
    _core_releases(monkeypatch, [release])
    assert SELECT.__globals__["select_held"]("owner/repo") is None


def test_a_held_app_finalizes_only_after_its_core_matches_pypi(monkeypatch):
    monkeypatch.setitem(SELECT.__globals__, "newest_final_core", lambda: "1.2.3")
    monkeypatch.setitem(SELECT.__globals__, "package", lambda version, **_: {"info": {"version": version}})
    monkeypatch.setitem(SELECT.__globals__, "find_release", lambda *_args: {"prerelease": True})
    checked = []
    monkeypatch.setitem(SELECT.__globals__, "complete_app", lambda *args: checked.append(args))
    assert SELECT.__globals__["held_to_finalize"]("owner/repo") == "1.2.3"
    assert checked
    monkeypatch.setitem(SELECT.__globals__, "find_release", lambda *_args: {"prerelease": False})
    assert SELECT.__globals__["held_to_finalize"]("owner/repo") is None


def test_held_finalization_waits_for_a_final_core_release(monkeypatch):
    monkeypatch.setitem(SELECT.__globals__, "newest_final_core", lambda: None)
    monkeypatch.setitem(SELECT.__globals__, "package", lambda *_: pytest.fail("no version, no PyPI lookup"))
    assert SELECT.__globals__["held_to_finalize"]("owner/repo") is None


def _newest(monkeypatch, listed, markers=None):
    pages = {f"{CORE_RELEASES[:-1]}{at // 30 + 1}": listed[at : at + 30] for at in range(0, len(listed) + 1, 30)}
    monkeypatch.setitem(SELECT.__globals__, "api", lambda path, **_: pages[path])
    fetched = []

    def download(url, *_):
        fetched.append(url)
        return json.dumps(markers[url.split("/download/v")[1].split("/")[0]]).encode()

    monkeypatch.setitem(SELECT.__globals__, "download", download)
    return SELECT.__globals__["newest_final_core"](), fetched


def test_the_newest_final_core_with_its_manifest_is_selected_from_github_releases(monkeypatch):
    listed = [
        core_release("1.3.0", prerelease=True),  # held, not final
        core_release("1.2.9", draft=True),
        core_release("1.2.8", manifest=False),  # not fully published
        core_release("1.2.7", marker=True),  # rejected by acceptance
        core_release("1.2.6", marker=True),
        core_release("1.2.5"),
        core_release("1.2.10rc1"),
    ]
    markers = {"1.2.7": {"version": "1.2.7", "accepted": False}, "1.2.6": {"version": "1.2.6", "accepted": True}}
    version, fetched = _newest(monkeypatch, listed, markers)
    assert version == "1.2.6"
    assert fetched == [
        "https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/download/v1.2.7/acceptance.json",
        "https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/download/v1.2.6/acceptance.json",
    ]


def test_the_newest_final_core_is_ordered_by_version_not_by_listing(monkeypatch):
    version, _ = _newest(monkeypatch, [core_release("1.2.9"), core_release("1.2.10")])
    assert version == "1.2.10"


@pytest.mark.parametrize("candidates", [29, 30, 75])
def test_many_candidates_do_not_hide_the_last_final_core(monkeypatch, candidates):
    waiting = [core_release(f"1.3.0rc{number}", prerelease=True) for number in range(candidates, 0, -1)]
    assert _newest(monkeypatch, [*waiting, core_release("1.2.9"), core_release("1.2.8")])[0] == "1.2.9"
    assert _newest(monkeypatch, waiting)[0] is None


def test_a_marker_for_another_version_does_not_count_as_accepted(monkeypatch):
    version, _ = _newest(
        monkeypatch, [core_release("1.2.3", marker=True)], {"1.2.3": {"version": "1.2.4", "accepted": True}}
    )
    assert version is None


def test_the_schedule_reads_the_version_specific_pypi_endpoint(releases, monkeypatch):
    asked = []
    metadata = releases[0]
    monkeypatch.setitem(
        SELECT.__globals__, "package", lambda version, **options: asked.append((version, options)) or metadata
    )
    assert SELECT("example/plugins")["version"] == "1.2.3"
    assert asked == [("1.2.3", {"attempts": 1})]


def test_a_final_core_not_yet_on_pypi_is_not_composed(releases, monkeypatch):
    from urllib.error import HTTPError

    def missing(version, **_):
        raise HTTPError(f"https://pypi.org/pypi/heinzel/{version}/json", 404, "Not Found", {}, io.BytesIO())

    monkeypatch.setitem(SELECT.__globals__, "package", missing)
    assert SELECT("example/plugins") is None


def test_no_final_core_release_composes_nothing(releases):
    releases[2][CORE_RELEASES] = [core_release("1.2.3", prerelease=True)]
    assert SELECT("example/plugins") is None


def test_explicit_version_metadata_still_waits_for_pypi(monkeypatch):
    package = SELECT.__globals__["package"]
    calls = []

    def download(url, *_):
        calls.append(url)
        from urllib.error import HTTPError

        raise HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setitem(package.__globals__, "download", download)
    monkeypatch.setitem(package.__globals__, "EXPLICIT_METADATA_WAIT", 0)
    with pytest.raises(Exception, match="404") as raised:
        package("1.2.3", attempts=1)
    raised.value.close()
    assert calls == ["https://pypi.org/pypi/heinzel/1.2.3/json"]


def test_a_held_app_whose_final_core_is_not_on_pypi_yet_waits(monkeypatch):
    from urllib.error import HTTPError

    def missing(version, **_):
        raise HTTPError(f"https://pypi.org/pypi/heinzel/{version}/json", 404, "Not Found", {}, io.BytesIO())

    monkeypatch.setitem(SELECT.__globals__, "newest_final_core", lambda: "1.2.3")
    monkeypatch.setitem(SELECT.__globals__, "find_release", lambda *_args: {"prerelease": True})
    monkeypatch.setitem(SELECT.__globals__, "package", missing)
    monkeypatch.setitem(SELECT.__globals__, "complete_app", lambda *_: pytest.fail("nothing to verify yet"))
    assert SELECT.__globals__["held_to_finalize"]("owner/repo") is None


RC = "1.2.3rc1"
RC_URL = (
    f"https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/download/v{RC}/heinzel-{RC}-py3-none-any.whl"
)
FINAL_URL = RC_URL.replace(RC, "1.2.3")


def _rc(releases):
    metadata, sdk, responses = releases
    metadata["info"]["version"] = RC
    metadata["urls"][0]["filename"] = f"heinzel-{RC}-py3-none-any.whl"
    sdk["prerelease"] = True
    sdk["assets"][0]["name"] = f"heinzel-{RC}-py3-none-any.whl"
    responses["repos/example/plugins/git/ref/tags/app-v" + RC] = None
    responses["repos/helmut-hoffer-von-ankershoffen/heinzel/releases/tags/v" + RC] = sdk


def test_an_explicit_rc_composes_from_its_prerelease_core(releases, monkeypatch):
    _rc(releases)  # beside its upload to PyPI, which is never asked here
    monkeypatch.setitem(SELECT.__globals__, "package", lambda *_a, **_k: pytest.fail("the upload may still run"))
    assert SELECT("example/plugins", version=RC, core_wheel=RC_URL) == {"version": RC, "core_wheel": RC_URL}
    releases[1]["assets"] = []
    assert SELECT("example/plugins", version=RC, core_wheel=RC_URL) is None


def _composed(digest="a" * 64, version=RC, name="heinzel"):
    core = {"name": name, "version": version, "filename": f"heinzel-{version}-py3-none-any.whl", "sha256": digest}
    return json.dumps({"artifacts": [{"name": "heinzel-harbor", "version": "4.5.6"}, core]}).encode()


def test_an_rcs_app_is_published_only_with_the_core_that_pypi_serves(releases, monkeypatch):
    require = SELECT.__globals__["require_public_core"]
    _rc(releases)
    metadata, asked = releases[0], []
    monkeypatch.setitem(SELECT.__globals__, "package", lambda *args, **how: asked.append((args, how)) or metadata)
    require(RC, _composed())
    assert asked == [((RC,), {"attempts": 31})]  # five minutes, as the core waits for its own upload
    misnamed = _composed().replace(f'"version": "{RC}"'.encode(), b'"version": "1.2.3rc2"')
    for wrong in (_composed("b" * 64), _composed(version="1.2.3rc2"), misnamed, _composed(name="heinzel-core")):
        with pytest.raises(ValueError, match="refusing to publish"):
            require(RC, wrong)
    metadata["info"]["version"] = "1.2.3"
    with pytest.raises(ValueError, match="refusing to publish"):
        require(RC, _composed())
    metadata["info"]["version"] = RC
    metadata["urls"][0]["yanked"] = True
    with pytest.raises(ValueError, match="refusing to publish"):
        require(RC, _composed())
    metadata["urls"] = []
    with pytest.raises(ValueError, match="refusing to publish"):
        require(RC, _composed())


@pytest.mark.parametrize("version", ["1.2.3", "1.2.3.dev1", "1.2.3rc0"])
def test_only_an_rc_is_composed_before_pypi_serves_its_core(releases, version):
    with pytest.raises(ValueError, match="Only a release candidate"):
        SELECT.__globals__["require_public_core"](version, _composed(version=version))


def test_a_core_that_never_reaches_pypi_publishes_no_app(monkeypatch):
    from urllib.error import HTTPError

    waits = []
    url = f"https://pypi.org/pypi/heinzel/{RC}/json"

    def download(_url):
        raise HTTPError(url, 404, "Not Found", {}, io.BytesIO())

    monkeypatch.setitem(SELECT.__globals__, "download", download)
    monkeypatch.setattr(SELECT.__globals__["time"], "sleep", waits.append)
    with pytest.raises(HTTPError) as failure:
        SELECT.__globals__["require_public_core"](RC, _composed())
    failure.value.close()
    assert sum(waits) == 300


def test_the_publish_job_checks_pypi_for_an_rc_before_it_writes_the_app(monkeypatch, releases):
    import yaml

    root = Path(__file__).parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/compose.yml").read_text())
    steps = workflow["jobs"]["publish"]["steps"]
    (check,) = [index for index, step in enumerate(steps) if "--public-core" in step.get("run", "")]
    (write,) = [index for index, step in enumerate(steps) if "scripts/publish.py" in step.get("run", "")]
    (fetch,) = [index for index, step in enumerate(steps) if "download-artifact" in step.get("uses", "")]
    assert fetch < check < write
    assert steps[check]["if"] == "contains(needs.select.outputs.version, 'rc')"
    assert "continue-on-error" not in steps[check]
    assert "if" not in steps[write]  # a failed check stops the job here
    command = steps[check]["run"].split("scripts/next_app.py", 1)[1].split()
    assert command == ["--public-core", '"$VERSION"', "<", "dist/standard.json"]
    assert steps[check]["env"]["VERSION"] == steps[write]["env"]["VERSION"] == "${{ needs.select.outputs.version }}"

    _rc(releases)

    def profile(content):
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(content)))

    monkeypatch.setattr("sys.argv", ["next_app.py", "--public-core", RC])
    profile(_composed())
    monkeypatch.setitem(SELECT.__globals__, "selected", lambda *_a, **_k: pytest.fail("it selects nothing"))
    SELECT.__globals__["main"]()
    for wrong in (_composed("b" * 64), b""):  # another wheel, and nothing at all
        profile(wrong)
        with pytest.raises(ValueError, match=r"refusing to publish|Expecting value"):
            SELECT.__globals__["main"]()


def test_an_rc_core_release_is_never_the_newest_final(releases):
    releases[2][CORE_RELEASES] = [core_release(RC, prerelease=True)]
    assert SELECT.__globals__["newest_final_core"]() is None


def test_a_final_still_needs_a_final_core_release(releases):
    releases[1]["prerelease"] = True
    assert SELECT("example/plugins", version="1.2.3", core_wheel=FINAL_URL) is None


def test_an_existing_prerelease_app_of_a_final_still_needs_review(releases):
    releases[2]["app"] = {"draft": False, "prerelease": True}
    with pytest.raises(ValueError, match="operator review"):
        SELECT("example/plugins", version="1.2.3", core_wheel=FINAL_URL)


def test_a_draft_rc_app_still_needs_review(releases):
    _rc(releases)
    releases[2]["app"] = {"draft": True}
    with pytest.raises(ValueError, match="operator review"):
        SELECT("example/plugins", version=RC, core_wheel=RC_URL)


def test_an_rc_app_is_never_finalized_to_latest(monkeypatch):
    monkeypatch.setitem(SELECT.__globals__, "newest_final_core", lambda: RC)
    monkeypatch.setitem(SELECT.__globals__, "package", lambda *_a, **_k: pytest.fail("an rc is not looked up"))
    monkeypatch.setitem(SELECT.__globals__, "find_release", lambda *_args: {"prerelease": True})
    assert SELECT.__globals__["held_to_finalize"]("owner/repo") is None


def test_the_held_selection_skips_an_rc(monkeypatch):
    _core_releases(monkeypatch, [core_release(RC, prerelease=True)])
    assert SELECT.__globals__["select_held"]("owner/repo") is None


def test_an_rc_whose_core_release_is_not_a_prerelease_fails_closed(releases):
    _rc(releases)
    releases[1]["prerelease"] = False
    with pytest.raises(ValueError, match="must be a pre-release"):
        SELECT("example/plugins", version=RC, core_wheel=RC_URL)


def test_an_existing_prerelease_rc_app_is_verified_and_is_a_no_op(releases, monkeypatch):
    _rc(releases)
    releases[2]["app"] = {"draft": False, "prerelease": True}
    checked = []
    monkeypatch.setitem(SELECT.__globals__, "complete_app", lambda *args: checked.append(args))
    assert SELECT("example/plugins", version=RC, core_wheel=RC_URL) is None
    assert [args[-1] for args in checked] == [releases[0]]  # an existing app is checked against PyPI


def test_an_existing_rc_app_that_is_not_a_prerelease_needs_review(releases):
    _rc(releases)
    releases[2]["app"] = {"draft": False, "prerelease": False}
    with pytest.raises(ValueError, match="operator review"):
        SELECT("example/plugins", version=RC, core_wheel=RC_URL)

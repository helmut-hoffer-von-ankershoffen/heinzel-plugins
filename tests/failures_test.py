"""A failed plugin test is named in one line that Core's release can read (heinzel_plugin_tools/_failures.py)."""

import os
import subprocess
import sys

import pytest

from heinzel_plugin_tools import _failures

pytestmark = pytest.mark.unit
KEY = "made-up" + "_K3y7" * 7  # as long and mixed as the token of a session
LIFECYCLE = 'Tailscale failure lifecycle: {"unavailable":true,"boundary":"uncaughtExceptionMonitor"}'


def suite(directory, body):
    """Run pytest as `acceptance` does and return its report."""
    tests = directory / "tests/browser"
    tests.mkdir(parents=True)
    (tests / "web_test.py").write_text(f"import pytest\n\n{body}\n", encoding="utf-8")
    report = directory / "report.xml"
    options = ["tests/browser", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", *_failures.REPORT_OPTIONS]
    environment = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    subprocess.run(  # noqa: S603 - this interpreter, on a test written above
        [sys.executable, "-m", "pytest", *options], cwd=directory, env=environment, capture_output=True, check=False
    )
    return report


def test_the_failure_of_run_51290583743_is_one_line_without_its_token_and_paths(tmp_path, monkeypatch, capsys):
    """v0.9.99rc39 burnt three tails: Core read only "Process completed with exit code 1."."""
    told = (
        f"{LIFECYCLE}\nnode:internal/modules/run_main:107\nAssertionError [ERR_ASSERTION]: Expected values\n"
        f"+ '#token={KEY}'\n    at file:///home/runner/work/heinzel-plugins/web/e2e/tailscale.mjs:133:10"
    )
    body = f"def test_fine():\n    pass\n\n\ndef test_mounted_sharing_hot_applies():\n    pytest.fail({told!r})"
    report = suite(tmp_path, body)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    _failures.announce("heinzel-tailscale", report)
    assert capsys.readouterr().out == (
        "::error::heinzel-tailscale: tests/browser/web_test.py::test_mounted_sharing_hot_applies: "
        f"Failed: {LIFECYCLE}\n"
    )


def test_every_kind_of_failure_is_named_and_a_long_list_is_cut(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    body = (
        "@pytest.fixture\ndef broken():\n    raise OSError('no display')\n\n\n"
        "def test_setup(broken):\n    pass\n\n\n"
        "@pytest.mark.parametrize('number', range(6))\ndef test_many(number):\n    assert number == 9\n"
    )
    _failures.announce("heinzel-clock", suite(tmp_path, body))
    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("heinzel-clock: tests/browser/web_test.py::test_setup: failed on setup with")
    assert "OSError: no display" in line
    assert "tests/browser/web_test.py::test_many[0]: assert 0 == 9; " in line
    assert line.endswith("test_many[3]: assert 3 == 9; and 2 more")


def test_a_file_that_cannot_be_imported_is_named_too(tmp_path):
    (found,) = _failures.failed_tests(suite(tmp_path, "import heinzel_never_there"))
    assert "web_test" in found
    assert "collection failure" in found


@pytest.mark.parametrize(
    ("reason", "said"),
    [
        (f"AssertionError: http://127.0.0.1:52113/hz/?x=1#token={KEY} is shown", "http://127.0.0.1/hz/ is shown"),
        (f"AssertionError: '#token={KEY}' == ''", "AssertionError: '#token=<hidden>' == ''"),
        (f'KeyError: {{"session": "{KEY}", "a": 1}}', 'KeyError: {"session": <hidden>, "a": 1}'),
        ("Error: Authorization: Bearer abc.def.ghi", "Error: Authorization: <hidden>"),
        (f"Error: got {KEY} instead", "Error: got <hidden> instead"),
        ("FileNotFoundError: '/tmp/pytest-of-runner/pytest-2/test_x0/state.json'", "FileNotFoundError: 'state.json'"),
        ("Error at file:///home/runner/work/a/b/e2e/x.mjs:133:10", "Error at x.mjs:133:10"),
        ("AssertionError: <Page object at 0x7f3a2c10d5e0> is None", "AssertionError: <Page object at 0x> is None"),
        (
            "\x1b[31mTimeoutError\x1b[0m: Timeout 30000ms exceeded.\nCall log:",
            "TimeoutError: Timeout 30000ms exceeded.",
        ),
        ("\n\n  AssertionError: 5% of a/b and and/or", "AssertionError: 5% of a/b and and/or"),
        ("Error: https://example.org/docs/guide is gone", "Error: https://example.org/docs/guide is gone"),
        (f"Failed: {LIFECYCLE}", f"Failed: {LIFECYCLE}"),
        ("x" * 19 + " " + "y " * 200, None),
    ],
)
def test_a_reason_says_the_same_in_every_run_and_nothing_private(reason, said):
    found = _failures.plain(reason)
    assert KEY not in found
    assert "\n" not in found
    assert len(found) <= _failures.REASON
    if said is not None:
        assert found.endswith(said)


def test_no_report_or_a_broken_one_says_nothing(tmp_path, capsys):
    _failures.announce("heinzel-clock", tmp_path / "none.xml")
    (tmp_path / "half.xml").write_text("<testsuites><testsuite>", encoding="utf-8")
    _failures.announce("heinzel-clock", tmp_path / "half.xml")
    assert capsys.readouterr().out == ""


def test_a_percent_sign_or_a_line_break_cannot_start_another_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(_failures, "failed_tests", lambda _: ["a: 5%0A::set-output name=x::y\n::error::z"])
    _failures.announce("heinzel-clock", tmp_path)
    assert capsys.readouterr().out == "::error::heinzel-clock: a: 5%250A::set-output name=x::y%0A::error::z\n"

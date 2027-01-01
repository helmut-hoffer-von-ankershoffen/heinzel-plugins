"""Every capability the adapter declares is implemented with the protocol's methods and signatures (ADR 0028)."""

import inspect
import tomllib
from pathlib import Path

import heinzel
import pytest
from heinzel import ProviderLet
from heinzel.kernel import CAPABILITIES
from heinzel.testing import assert_adapter

from heinzel_google import (
    CALENDAR_HOSTS,
    DOCUMENT_HOSTS,
    MAIL_HOSTS,
    Gmail,
    GoogleCalendar,
    GoogleDocuments,
    module,
)

pytestmark = pytest.mark.unit

PROVIDERS = [let for let in module.lets if isinstance(let, ProviderLet)]
FILES = hasattr(heinzel, "Files")
"""Whether this hz knows the files capability and the calendar's newer keywords (Core ADR 0248)."""

FILE_WRITES = (
    FILES
    and "all_children_visible" in heinzel.StoredFile.model_fields
    and "full_fidelity" in heinzel.FileContent.model_fields
    and "sheet_id" in heinzel.FileChange.model_fields
)


def test_the_adapter_reads_documents_and_reads_and_writes_calendar_and_mail_on_googles_hosts():
    assert sorted((p.name, sorted(p.modes)) for p in PROVIDERS) == [
        ("google:calendar", ["read", "write"]),
        ("google:documents", ["read"]),
        *([("google:files", ["read", "write"] if FILE_WRITES else ["read"])] if FILES else []),
        ("google:mail", ["read", "write"]),
    ]
    hosts = {p.capability: p.hosts for p in PROVIDERS}
    assert hosts.pop("files", ()) == (tuple(DOCUMENT_HOSTS) if FILES else ())
    assert hosts == {"documents": tuple(DOCUMENT_HOSTS), "calendar": tuple(CALENDAR_HOSTS), "mail": tuple(MAIL_HOSTS)}
    assert all(host.endswith(".googleapis.com") for host in (*DOCUMENT_HOSTS, *CALENDAR_HOSTS, *MAIL_HOSTS))


def test_the_adapters_pass_the_shared_check():
    assert_adapter(GoogleDocuments, "documents")
    if FILES:  # an older hz: the test of the signatures
        assert_adapter(GoogleCalendar, "calendar", modes=("read", "write"))
        from heinzel_google._files import GoogleFiles

        assert_adapter(GoogleFiles, "files", modes=("read", "write") if FILE_WRITES else ("read",))
    assert_adapter(Gmail, "mail", modes=("read", "write"))


def test_package_dependency_claims_include_every_declared_capability_mode():
    metadata = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())
    claims = metadata["tool"]["heinzel"]["plugin"]["provides"]
    assert len(claims) == 7
    files = {"files:read", "files:write"}
    assert set(claims) == {"documents:read", "calendar:read", "calendar:write", "mail:read", "mail:write"} | files
    omitted = files if not FILES else (set() if FILE_WRITES else {"files:write"})
    assert set(claims) - omitted == {
        f"{provider.capability}:{mode}" for provider in PROVIDERS for mode in provider.modes
    }


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_methods_of_the_declared_modes_match_the_protocol(provider):
    capability = CAPABILITIES[provider.capability]
    served = [name for name, mode in capability.methods.items() if mode in provider.modes]
    assert served
    for name in served:
        implemented = inspect.signature(getattr(provider.factory, name), eval_str=True)
        declared = inspect.signature(getattr(capability.protocol, name), eval_str=True)
        given = list(implemented.parameters.values())
        if not FILES:  # an older hz never passes what it does not know, so that may only be a keyword one can leave out
            newer = [each for each in given if each.name not in declared.parameters]
            assert all(each.kind is each.KEYWORD_ONLY and each.default is not each.empty for each in newer), name
            given = [each for each in given if each not in newer]
        assert given == list(declared.parameters.values()), name
        assert implemented.return_annotation == declared.return_annotation, name


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_a_write_method_is_implemented_only_where_the_write_mode_is_declared(provider):
    capability = CAPABILITIES[provider.capability]
    writes = [name for name, mode in capability.methods.items() if mode == "write"]
    implemented = [name for name in writes if hasattr(provider.factory, name)]
    assert implemented == (writes if "write" in provider.modes else [])

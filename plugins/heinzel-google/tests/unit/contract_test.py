"""Every capability the adapter declares is implemented with the protocol's methods and signatures (ADR 0028)."""

import inspect
import tomllib
from pathlib import Path

import pytest
from heinzel import ProviderLet
from heinzel.kernel import CAPABILITIES
from heinzel.testing import assert_adapter

from heinzel_google import CALENDAR_HOSTS, DOCUMENT_HOSTS, MAIL_HOSTS, Gmail, GoogleCalendar, GoogleDocuments, module

pytestmark = pytest.mark.unit

PROVIDERS = [let for let in module.lets if isinstance(let, ProviderLet)]
LATER_KEYWORDS = {
    "create_event": {"repeat"},
    "update_event": {"series", "all_day", "notes_end"},
    "cancel_event": {"series"},
}
"""Keywords a newer hz may give the calendar's writes. hz asks first whether an adapter knows them (Core ADR 0248)."""
LATER_WRITES = {"restore_event"}
"""Writes a newer hz knows and an adapter may lack: it keeps loading, and hz says the calendar can't do that."""


def test_the_adapter_reads_documents_and_reads_and_writes_calendar_and_mail_on_googles_hosts():
    assert sorted((p.name, sorted(p.modes)) for p in PROVIDERS) == [
        ("google:calendar", ["read", "write"]),
        ("google:documents", ["read"]),
        ("google:mail", ["read", "write"]),
    ]
    hosts = {p.capability: p.hosts for p in PROVIDERS}
    assert hosts == {"documents": tuple(DOCUMENT_HOSTS), "calendar": tuple(CALENDAR_HOSTS), "mail": tuple(MAIL_HOSTS)}
    assert all(host.endswith(".googleapis.com") for host in (*DOCUMENT_HOSTS, *CALENDAR_HOSTS, *MAIL_HOSTS))


def test_the_adapters_pass_the_shared_check():
    assert_adapter(GoogleDocuments, "documents")
    assert_adapter(GoogleCalendar, "calendar", modes=("read", "write"))
    assert_adapter(Gmail, "mail", modes=("read", "write"))


def test_package_dependency_claims_include_every_declared_capability_mode():
    metadata = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())
    claims = metadata["tool"]["heinzel"]["plugin"]["provides"]
    assert len(claims) == 5
    assert set(claims) == {"documents:read", "calendar:read", "calendar:write", "mail:read", "mail:write"}
    assert set(claims) == {f"{provider.capability}:{mode}" for provider in PROVIDERS for mode in provider.modes}


def has(provider, name):
    """Whether this method must be there: all but the calendar's later writes, which count once the adapter has them."""
    return provider.capability != "calendar" or name not in LATER_WRITES or hasattr(provider.factory, name)


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_methods_of_the_declared_modes_match_the_protocol(provider):
    capability = CAPABILITIES[provider.capability]
    served = [name for name, mode in capability.methods.items() if mode in provider.modes and has(provider, name)]
    assert served
    for name in served:
        implemented = inspect.signature(getattr(provider.factory, name), eval_str=True)
        declared = inspect.signature(getattr(capability.protocol, name), eval_str=True)
        later = LATER_KEYWORDS.get(name, set()) if provider.capability == "calendar" else set()
        lacks = [each for key, each in declared.parameters.items() if key in later - set(implemented.parameters)]
        assert all(each.kind is each.KEYWORD_ONLY and each.default is not each.empty for each in lacks), name
        known = [each for each in declared.parameters.values() if each not in lacks]
        assert implemented == declared.replace(parameters=known), name


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_a_write_method_is_implemented_only_where_the_write_mode_is_declared(provider):
    capability = CAPABILITIES[provider.capability]
    writes = [name for name, mode in capability.methods.items() if mode == "write" and has(provider, name)]
    implemented = [name for name in writes if hasattr(provider.factory, name)]
    assert implemented == (writes if "write" in provider.modes else [])

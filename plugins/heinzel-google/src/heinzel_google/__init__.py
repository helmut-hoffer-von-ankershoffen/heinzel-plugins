"""Google Docs, Sheets, Slides, Drive, Calendar and Gmail: the documents, calendar and mail capabilities.

A Heinzelmännchen plugin, discovered through the `heinzel.modules` entry point in pyproject.toml. It is the default
provider of the `documents` (Docs, Sheets and Slides, read), `calendar` (Google Calendar, read and write) and
`mail` (Gmail, read and write) capabilities for Google Workspace (Heinzelmännchen ADR 0028), backed by the Google
Workspace CLI (`gws`), which signs in and talks to Google (ADR 0035, ADR 0042). Bind it with
`[capabilities] documents = "google"`,
`calendar = "google"` and, if you want mail read, `mail = "google"` in your user configuration; another plugin
providing the same capabilities can be bound instead. Writes (events, drafts, sending, filing) run only from publish
operations, after the person confirmed them, and need the write scopes `hz setup google` offers.
"""

from pathlib import Path
from typing import Annotated, Any

import heinzel
import heinzel.kernel as kernel_contracts
from heinzel import Check, ConfigEditor, CurrentUser, Navigate, Prompter
from heinzel.kernel import CapabilityView
from pydantic import Field

from heinzel_google._calendar import GoogleCalendar
from heinzel_google._documents import LINK_HOSTS, Drive, GoogleDocuments
from heinzel_google._gws import (
    CALENDAR_WRITE_SCOPE,
    LOGIN,
    LOGIN_WITH_MAIL,
    MAIL_SCOPE,
    MAIL_WRITE_SCOPE,
    SCOPES,
    GoogleSession,
    Gws,
    Process,
    login_command,
)
from heinzel_google._mail import Gmail
from heinzel_google._models import DriveFile, GoogleAbout, GoogleSettings, GoogleSourceReview
from heinzel_google._module import module
from heinzel_google._selected_gws import describe_selection
from heinzel_google._service import GoogleService
from heinzel_google._setup import run_setup
from heinzel_google._sign_in import GRANTS, GoogleSignIn

DOCUMENT_HOSTS = [
    "www.googleapis.com",
    "docs.googleapis.com",
    "sheets.googleapis.com",
    "slides.googleapis.com",
    "oauth2.googleapis.com",
]
"""Where `documents` reads go, through `gws`: Drive v3, Docs v1, Sheets v4 and Slides v1."""
MAIL_HOSTS = ["gmail.googleapis.com", "oauth2.googleapis.com"]
"""Where `mail` reads and writes go, through `gws`: Gmail v1."""
CALENDAR_HOSTS = ["www.googleapis.com", "oauth2.googleapis.com"]
"""Where `calendar` reads and writes go, through `gws`: Calendar v3; every provider's `gws` refreshes its sign-in at
oauth2.googleapis.com."""

module.settings(GoogleSettings)
module.service(GoogleService)
module.service(GoogleSession)
module.service(Drive)
module.service(Gws)
# The captured adapter requires the host's source-only loader during this module's initialization.
# Older cores and ordinary plugin loading retain the usual Google capabilities without this service.
_captured_source_active = getattr(heinzel, "captured_source_active", None)
_captured_source_enabled = callable(_captured_source_active) and _captured_source_active()
captured_source_enabled = _captured_source_enabled
if (
    all(
        hasattr(heinzel, name)
        for name in (
            "ConnectedReadLease",
            "ConnectedReadMethod",
            "ConnectedReadReview",
            "ConnectedReadService",
            "capability_read_schema",
        )
    )
    and all(hasattr(heinzel.Kernel, name) for name in ("resolve_registered_service", "selected_capability_provider"))
    and _captured_source_enabled
):
    from heinzel_google._connected_calendar import GoogleConnectedReadService

    module.service(GoogleConnectedReadService)
    if hasattr(kernel_contracts, "CapturedWriteService"):
        from heinzel_google._document_write import GoogleDocumentWrites

        module.service(GoogleDocumentWrites)
        if hasattr(kernel_contracts, "DraftAppendService"):
            from heinzel_google._draft_append import GoogleDraftAppends

            module.service(GoogleDraftAppends)
_links: dict[str, Any] = {"links": LINK_HOSTS} if hasattr(heinzel, "DocumentHit") else {}
"""Core 0.9.43 (ADR 0161) routes a document link by host with `links`; an older Core does not know it and gets none."""
module.provides("documents", modes={"read"}, hosts=DOCUMENT_HOSTS, **_links)(GoogleDocuments)
module.provides("calendar", modes={"read", "write"}, hosts=CALENDAR_HOSTS)(GoogleCalendar)
module.provides("mail", modes={"read", "write"}, hosts=MAIL_HOSTS)(Gmail)

if hasattr(heinzel, "Files"):  # Core ADR 0248; an older Core knows no files
    from heinzel_google._files import GoogleFileReads, GoogleFiles, supports_file_writes

    if supports_file_writes():
        module.provides("files", modes={"read", "write"}, hosts=DOCUMENT_HOSTS)(GoogleFiles)
    else:
        module.provides("files", modes={"read"}, hosts=DOCUMENT_HOSTS)(GoogleFileReads)

Days = Annotated[int, Field(ge=1, le=366, description="How many days back to look for changes, 1 to 366.")]
Name = Annotated[
    str | None, Field(description="Only files whose name contains this text; all Docs and Sheets when not given.")
]


@module.operation
def info(service: GoogleService) -> GoogleAbout:
    """Show this plugin's version, the Heinzelmännchen it runs on and the gws, scopes and APIs it uses."""
    return service.about()


@module.operation(heads={"cli", "web"}, private=True, read_only=True)
def source_review(current: CurrentUser, session: GoogleSession) -> GoogleSourceReview:
    """Review the owner-selected GWS source without starting it or accessing a Google account."""
    selection = describe_selection(current, session)
    if selection is None:
        return GoogleSourceReview(configured=False, command=None, binary=None, binary_sha256=None, wrapper=None)
    return GoogleSourceReview(
        configured=True,
        command=str(selection.command),
        binary=str(selection.binary),
        binary_sha256=selection.binary_sha256,
        wrapper=selection.wrapper,
    )


module.action(
    "source-review",
    label="Google source review",
    icon="info",
    effect=Navigate(path="/?panel=google:source-review"),
)
module.view(
    Path(__file__).parent / "views",
    abi=1,
    name="source-review",
    source="source-review",
    title="Google source review",
    fallback="Run hz google source-review to inspect the selected source.",
)


@module.operation(private=True, read_only=True)
def files(drive: Drive, days: Days = 7, name: Name = None) -> list[DriveFile]:
    """List the Google Docs and Sheets you can open that changed recently, newest first."""
    return drive.recent(days, name)


@module.setup
def setup(  # noqa: PLR0913, PLR0917 - what the step is injected with
    settings: GoogleSettings,
    session: GoogleSession,
    gws: Gws,
    view: CapabilityView,
    prompter: Prompter,
    editor: ConfigEditor,
) -> None:
    """Connect Google Workspace so Heinzel can read and act on your behalf.

    Accept the default read/write permissions to open Google's consent screen, or choose permissions individually.
    Heinzel asks for confirmation before carrying out a supported write.
    """
    run_setup(settings, session, gws, view, prompter, editor)


@module.info
def system_info(service: GoogleService) -> GoogleAbout:
    """Contribute this plugin's details to `hz system info`."""
    return service.about()


@module.health
def health(service: GoogleService, view: CapabilityView) -> list[Check]:
    """gws, its sign-in and the bindings; never a request to Google."""
    return service.checks(view)


@module.health(live=True)
def live(service: GoogleService) -> list[Check]:
    """Ask Google who `gws` is signed in as: one read, run only by `hz system connector test google`."""
    return service.live()


__all__ = [
    "CALENDAR_HOSTS",
    "CALENDAR_WRITE_SCOPE",
    "DOCUMENT_HOSTS",
    "GRANTS",
    "LOGIN",
    "LOGIN_WITH_MAIL",
    "MAIL_HOSTS",
    "MAIL_SCOPE",
    "MAIL_WRITE_SCOPE",
    "SCOPES",
    "Drive",
    "DriveFile",
    "Gmail",
    "GoogleAbout",
    "GoogleCalendar",
    "GoogleDocuments",
    "GoogleService",
    "GoogleSession",
    "GoogleSettings",
    "GoogleSignIn",
    "Gws",
    "Process",
    "login_command",
    "module",
]

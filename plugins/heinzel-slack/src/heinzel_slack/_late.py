"""Loads the Slack client (`_client`, with the bundled SDK) on the first operation that needs it, never at start.

Heinzel can be updated in place while it runs, so a late import may find other files than the ones this process
started with. Where Core loads the plugin from its captured source (ADR 0106), Core's own loader compiles the captured
bytes and refuses once the files on disk differ; these are ordinary import statements, so they stay under it. Under
Python's ordinary loader nobody checks that, so `ensure_client` does: it refuses when a source file of this plugin
changed since the plugin was loaded. (There, a file replaced during the import may run its top-level code once before
the second look refuses it.) A failed load leaves nothing half-loaded behind, so the next try starts afresh.

Call it before recording that anything was sent, stored or removed. `client_problem` tells the health check, without
loading anything, that the next first use would be refused.
"""

import importlib.machinery
import importlib.util
import logging
import sys
import threading
from pathlib import Path
from types import ModuleType

from heinzel import HeinzelError

_PACKAGE = "heinzel_slack"
_RESTART = "Heinzel was updated while it runs; Slack was not contacted. Restart Heinzel, then try again"
_LOG = logging.getLogger(__name__)
_ROOT = Path(__file__).parent
_LOCK = threading.Lock()
_READY = threading.Event()
_WARNED = threading.Event()
_failure: list[str] = []
"""Why the last load failed; empty again once a load succeeds."""
_Files = tuple[tuple[str, int, int, int], ...]


class ClientUnavailable(HeinzelError):
    """The Slack client could not be loaded: nothing was asked of Slack, and it may be tried again."""


def _files() -> _Files:
    """Name, inode, size and modification time of every source file of this plugin."""
    found = ((path, path.stat()) for path in sorted(_ROOT.rglob("*.py")))
    return tuple((str(path), stat.st_ino, stat.st_size, stat.st_mtime_ns) for path, stat in found)


def _started_with() -> _Files | None:
    """The files this process loaded the plugin from; None where Core's source-bound loader checks them itself."""
    spec = __spec__
    ordinary = spec is not None and isinstance(spec.loader, importlib.machinery.SourceFileLoader)
    if not ordinary:
        return None
    try:
        return _files()
    except OSError:  # files are being replaced right now: nothing later can be shown to match
        return ()


_STARTED_WITH = _started_with()


def _refuse_changed() -> None:
    """Refuse files other than those the plugin was loaded from.

    Raises:
        ClientUnavailable: If a source file was changed, added or removed.
    """
    if _STARTED_WITH is not None and _files() != _STARTED_WITH:
        raise ClientUnavailable(_RESTART)


def client_problem() -> str | None:
    """Why the next Slack action would be refused, or None; loads nothing, and warns in the log once per process."""
    if _READY.is_set():
        return None  # what is loaded stays loaded: later changes on disk do not matter
    try:
        _refuse_changed()
        importlib.util.find_spec(f"{_PACKAGE}._client")  # Core's source-bound finder compares the files here
    except Exception:  # noqa: BLE001 - whatever stops the lookup would stop the import too
        problem: str | None = _RESTART
    else:
        problem = _failure[-1] if _failure else None
    if problem is not None and not _READY.is_set():
        _warn(problem)
        return problem
    return None


def _warn(problem: str) -> None:
    if not _WARNED.is_set():
        _WARNED.set()
        _LOG.warning("Slack actions are refused: %s", problem)


def _own_modules() -> dict[str, ModuleType]:
    return {name: module for name, module in sys.modules.copy().items() if name.startswith(f"{_PACKAGE}.")}


def ensure_client() -> None:
    """Make sure `heinzel_slack._client` is loaded, from the same files as the rest of the plugin.

    Import from it, `_sdk` or `_vendor` only after this returned: the import then finds the loaded module.

    Raises:
        ClientUnavailable: If it cannot be loaded, or the plugin's files changed since Heinzel started.
    """
    if _READY.is_set():
        return
    with _LOCK:
        if _READY.is_set():
            return
        before = _own_modules()
        try:
            _refuse_changed()
            # The late import this module exists for; a statement, so Core's source-bound import function runs it.
            import heinzel_slack._client  # noqa: F401, PLC0415 # pyright: ignore[reportUnusedImport]

            _refuse_changed()  # an update during the import may have mixed in newer files
        except Exception as error:  # noqa: BLE001 - whatever a half-updated file raises, the caller gets one clear error
            for name in _own_modules().keys() - before.keys():
                sys.modules.pop(name, None)
            if isinstance(error, HeinzelError):  # changed files, found here or by Core's source-bound loader
                _failure[:] = [_RESTART]
                _warn(_RESTART)
                raise ClientUnavailable(_RESTART) from None
            msg = (
                f"The Slack client could not be loaded ({type(error).__name__}); Slack was not contacted. "
                "Try again, and restart Heinzel if it keeps failing"
            )
            _failure[:] = [msg]
            _warn(msg)
            raise ClientUnavailable(msg) from None
        _failure.clear()
        _READY.set()

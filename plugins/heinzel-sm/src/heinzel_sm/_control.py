"""The Fleet page from the same five read-only answers as the Overview.

The VM offer is `slots` of `sm status --runners`, what each Mac's supervisor is set to; sm has no command that changes
it, so the page only shows it. How many can take a job now follows from the host's availability and its gates.
"""

from datetime import datetime
from typing import cast

from pydantic import ValidationError

from heinzel_sm import _overview, _pace
from heinzel_sm._facts import MINUTE, Reading, proof_gap, proof_words, running_version, waiting_words, words
from heinzel_sm._models import (
    ControlPlane,
    Host,
    PageRow,
    SmSettings,
    Source,
    Tile,
    Tone,
    Verdict,
    VmOffer,
    Waiting,
    host_image,
    newest_image,
    runner_host,
)
from heinzel_sm._routes import ROUTES
from heinzel_sm._sm import SmClient


def _object(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _queue_state(queue: Reading, main_green: bool, waiting: Waiting | None) -> tuple[str, Tone]:
    """The merge queue in a clause and its tone; a blocker is named first."""
    if not queue.usable:
        return f"unknown, {queue.why_not}", "warn"
    blockers = _object(queue.data.get("stats")).get("blockers")
    if isinstance(blockers, list) and blockers:
        first = str(cast("list[object]", blockers)[0])
        return f"blocked: {_overview.plain_blocker(first, main_green)}", "warn"
    if waiting is not None:
        return waiting_words(waiting), "ok"
    return _overview.queue_words(queue) or "nothing queued", "ok"


CARD_KEYS = ("throughput", "lead", "quality")
"""The Overview cards whose headline the footer pane shows, in this order."""


def _card(tile: Tile) -> PageRow:
    """The headline of one Overview card: its first view's first slide, the very value the card shows (one source)."""
    slide = tile.views[0].slides[0]
    meter = next((m for m in slide.meters if m.tone in {"ok", "warn", "bad"}), None)
    tone: Tone = "warn" if slide.state in {"unknown", "placeholder"} else meter.tone if meter else "neutral"
    return PageRow(label=tile.title, value=slide.value, tone=tone, href=tile.key)


def _hosts(data: dict[str, object]) -> list[Host]:
    raw = data.get("hosts") or ([data["host"]] if data.get("host") else [])
    if not isinstance(raw, list):
        return []
    try:
        return [runner_host(Host.model_validate(item)) for item in cast("list[object]", raw)]
    except ValidationError:
        return []


HOST_PROBE_UNKNOWN = "status unknown"


def host_offline(host: Host) -> bool:
    return not host.error and (host.availability == "offline" or host.supervisor == "down")


def _occupancy(host: Host, usable: int | None) -> tuple[int | None, int | None]:
    """A slot ceiling includes occupied VMs. Never infer spare slots from a failed or partial probe."""
    if usable == 0:
        return 0, 0
    jobs = sum(bool(vm.job) for vm in host.vms)
    observed = host.busy_slots
    if observed is None and (host.availability == "idle" or (host.vms and len(host.vms) == usable)):
        observed = jobs
    if observed is None or observed < jobs or (observed == 0 and host.availability == "busy"):
        return None, None
    if usable is None or observed > usable or host.availability not in {"busy", "idle", "gated"}:
        return observed, None
    return observed, usable - observed


def _offer(host: Host) -> VmOffer:
    """Distinguish the configured limit, capacity after gates and current occupancy."""
    if host.error:
        return VmOffer(host=host.name, offered=host.slots, note="Host probe failed", tone="warn")
    reason = "; ".join(host.reasons)
    if host_offline(host):
        usable: int | None = 0
        tone: Tone = "bad"
        reason = "supervisor down" if host.supervisor == "down" else "offline"
    elif host.availability == "gated" or (host.reasons and (host.slots is None or len(host.vms) < host.slots)):
        usable, tone = len(host.vms), "warn"  # running VMs go on; a gate stops new ones
    else:
        usable, tone = host.slots, "neutral"
    if usable is not None and host.slots is not None:
        usable = min(usable, host.slots)
    busy, free = _occupancy(host, usable)
    return VmOffer(host=host.name, offered=host.slots, usable=usable, busy=busy, free=free, note=reason, tone=tone)


def _consequence(offers: list[VmOffer]) -> str:
    """Count only measured hosts and explicitly scope partial totals."""
    known = [offer for offer in offers if offer.free is not None]
    if not known:
        return "Free capacity unknown."
    free = sum(offer.free or 0 for offer in known)
    busy = sum(offer.busy or 0 for offer in known)
    held = sum(max(0, (offer.offered or 0) - (offer.usable or 0)) for offer in known)
    counts = [f"{free} free", f"{busy} busy"]
    if held:
        counts.append(f"{held} unavailable")
    if len(known) < len(offers):
        counts.append(f"{len(known)} of {len(offers)} hosts measured")
    return " · ".join(counts)


def _shared_reasons(offers: list[VmOffer]) -> tuple[list[VmOffer], str]:
    groups: dict[str, list[str]] = {}
    for offer in offers:
        if offer.note:
            groups.setdefault(offer.note, []).append(offer.host)
    shared = {note: names for note, names in groups.items() if len(names) > 1}
    rows = [offer.model_copy(update={"note": ""}) if offer.note in shared else offer for offer in offers]
    return rows, "".join(f" · {note} ({', '.join(names)})" for note, names in shared.items())


def _host_part(host: Host, latest: str) -> PageRow:
    if host.error:
        return PageRow(label=f"Runner {host.name}", value=HOST_PROBE_UNKNOWN, tone="warn", href=ROUTES["machines"])
    image, behind = host_image(host, latest)
    tone: Tone = "bad" if host_offline(host) else "warn" if host.availability == "gated" or behind else "ok"
    state = "offline" if host_offline(host) else host.availability or "unknown"
    return PageRow(
        label=f"Runner {host.name}",
        value=state,
        detail=image or None,
        tone=tone,
        href=ROUTES["machines"],
    )


def _data_part(sources: list[Source]) -> PageRow:
    old = [source.name for source in sources if source.state != "fresh"]
    tone: Tone = "ok" if not old else "bad" if len(old) == len(sources) else "warn"
    value = f"{len(sources) - len(old)} of {len(sources)} fresh"
    return PageRow(label="Readings", value=value, detail=", ".join(old) or None, tone=tone)


def build(client: SmClient, settings: SmSettings, now: datetime, waiting: Waiting | None = None) -> ControlPlane:
    """The Fleet, aged against `now`; a part that cannot be read says unknown."""
    readings = _overview.read_sources(client, settings, now)
    releases, why, queue, _, runners = readings
    sources = [reading.source for reading in readings]

    driver = str(_object(queue.data.get("this_host") or runners.data.get("this_host")).get("driver") or "")
    queued, queue_tone = _queue_state(queue, _overview.main_green(client.read("why", "main")), waiting)

    headline = _overview.core_next(why, releases)[0]
    version, verified_at = _overview.core_live(releases)
    gap = proof_gap(releases.data) if version else None
    published = _overview.published_version(releases) if releases.usable else ""
    observed = running_version(releases.data)
    if version and not observed:
        prefix = f"published {published}, " if published and published != version else ""
        ago = (
            f" {words((now - verified_at).total_seconds() / MINUTE)} ago" if verified_at and verified_at <= now else ""
        )  # the age the page header says too
        live = (
            f"Core {prefix}last verified {version}{ago}"
            if prefix
            else f"{_overview.core_label(version)} {version} last verified{ago}"
        )
    elif version and published and published != version:
        live = (
            f"Core published {published}, live {version}"
            if gap is None
            else f"Core published {published}, running {version}, {proof_words(gap)}"
        )
    elif version:
        live = f"Core {version} live" if gap is None else f"Core {version} running, {proof_words(gap)}"
    elif releases.usable:
        live = f"Core {_overview.NOT_RECORDED}"
    else:
        live = "Core unknown"
    release = live if headline == "none in flight" else f"{live} · {headline}"
    unsure = headline == "unknown" or not releases.usable or gap is not None
    release_tone: Tone = "warn" if unsure else "ok" if version and observed else "neutral"

    hosts = _hosts(runners.data) if runners.usable else []
    latest = newest_image(hosts, str(runners.data.get("golden_latest") or ""))
    offers = [_offer(host) for host in hosts]
    overview = _overview.build(client, settings, now)
    cards = [_card(tile) for tile in overview.tiles if tile.key in CARD_KEYS]
    cards.sort(key=lambda row: CARD_KEYS.index(row.href or ""))
    parts = [
        _data_part(sources),
        PageRow(label="Controller", value=driver or "unknown", tone="ok" if driver else "warn"),
        PageRow(label="Merge queue", value=queued, tone=queue_tone, href=ROUTES["pull-requests"]),
        PageRow(label="Release", value=release, tone=release_tone, href=ROUTES["releases"]),
        *(_host_part(host, latest) for host in hosts),
    ]
    wrong = [part for part in parts if part.tone in {"warn", "bad"}]
    consequence = _consequence(offers) if runners.usable else f"Runners unknown: {runners.why_not}."
    tone: Tone = "bad" if any(part.tone == "bad" for part in wrong) else "warn" if wrong else "ok"
    sentence = f"Check {', '.join(part.label for part in wrong)}." if wrong else "All parts answer."
    offers, shared = _shared_reasons(offers)
    return ControlPlane(
        verdict=Verdict(tone=tone, sentence=sentence),
        offers=offers,
        consequence=consequence + shared,
        parts=parts,
        driver=driver,
        cards=cards,
        pace=_pace.headline(overview.trends),
        queue=queued,
        release=release,
        release_live=live,
        sources=sources,
        read_at=min(reading.answer.read_at for reading in readings),
    )

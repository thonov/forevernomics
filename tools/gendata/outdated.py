"""`outdated`: is there a newer Forever client build, and did a pinned upstream file change?

wago: the latest `wowf` 1.60.x build from https://wago.tools/api/builds (robots.txt allows /api/). When it is
newer than the pin, its pinned tables are fetched into the cache (`cache/wago/<build>/`), the data is built in
memory against them, and every generated file but Meta is compared with the current `Data/` (stamp lines
ignored). github: the HEAD commit of each pinned repo; when it moved, each pinned file at that commit is
hashed and compared with its pin. Only differences are listed.

Codes: 0 up to date, 4 something listed, 1 a check failed (the other checks still run and print).
The small API and file requests use a shorter timeout than fetch's table downloads, so an offline start of
devwatch does not hang for minutes.
"""
from __future__ import annotations

import json
import re
import tempfile
import urllib.parse
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from . import sources
from .adapters import wago
from .compare import CAUGHT_UP
from .model import GenError
from .sources import Pin

BUILDS_URL = "https://wago.tools/api/builds"
GITHUB_API = "https://api.github.com/repos/{repo}/commits/HEAD"
GITHUB_HEADERS = {"Accept": "application/vnd.github+json"}
FOREVER = re.compile(r"^1\.60\.\d+(\.\d+)*$")
MIN_INTERVAL = 3.0  # seconds between two requests to the same host, as in fetch
API_TIMEOUT = 15  # seconds, for the builds list, GitHub HEAD lookups and pinned GitHub files

UP_TO_DATE, OUTDATED, FAILED = 0, 4, 1


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    code: int = UP_TO_DATE


class _Spacer:
    """Keeps requests to one host at least MIN_INTERVAL apart, with the injected clock and sleep."""

    def __init__(self, sleep: Callable[[float], None], clock: Callable[[], float]):
        self.sleep, self.clock = sleep, clock
        self.last: dict[str, float] = {}

    def wait(self, url: str) -> None:
        host = urllib.parse.urlsplit(url).netloc
        now = self.clock()
        if host in self.last:
            gap = MIN_INTERVAL - (now - self.last[host])
            if gap > 0:
                self.sleep(gap)
                now += gap
        self.last[host] = now

    def done(self, url: str) -> None:
        """Mark `url`'s host as just used (after a call that made its own requests)."""
        self.last[urllib.parse.urlsplit(url).netloc] = self.clock()


def _version(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


def _json(body: bytes, what: str):
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise GenError(f"{what}: not a JSON answer ({e})") from e


def _strip_stamp(text: str) -> str:
    return "\n".join(ln for ln in text.split("\n") if not ln.startswith("-- Stamp: "))


def latest_forever(body: bytes) -> str:
    """The highest wowf 1.60.x build in a wago.tools /api/builds answer."""
    doc = _json(body, "wago: " + BUILDS_URL)
    entries = doc.get("wowf") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise GenError(f"wago: no wowf builds in {BUILDS_URL}")
    found = [e["version"] for e in entries
             if isinstance(e, dict) and isinstance(e.get("version"), str) and FOREVER.match(e["version"])]
    if not found:
        raise GenError(f"wago: no Forever build (wowf 1.60.x) listed in {BUILDS_URL}")
    return max(found, key=_version)


def _changed_files(pins_doc: dict, pin: Pin, new: str, hashes: dict[str, str], *, cache: Path, data_dir: Path,
                   hand_file: Path, hotfix_file: Path | None) -> tuple[list[str] | str, list[str]]:
    """Generated files (but Meta) that differ from `data_dir` when built from build `new`, or a text
    describing why it could not be built; plus the build's hotfix warnings that ask to remove an entry."""
    from . import build as bld

    doc = json.loads(json.dumps(pins_doc))
    w = doc["sources"][pin.name]
    w["ref"] = new
    w.pop("equivalent", None)
    w["files"] = {f: hashes[f] for f in w["files"]}
    with tempfile.TemporaryDirectory(prefix="outdated-") as tmp:
        src = Path(tmp) / "sources.json"
        src.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
        result = bld.build(sources_file=src, cache=cache, data_dir=data_dir, hand_file=hand_file,
                           hotfix_file=hotfix_file)
    notes = [w for w in result.warnings if w.startswith("hotfix ") and w.endswith("; " + CAUGHT_UP)]
    if result.problems:
        n = len(result.problems)
        shown = ", ".join(f"{p.kind} {p.path}" for p in result.problems[:3]) + (", ..." if n > 3 else "")
        return f"the build stops with {n} problem{'s' if n != 1 else ''} ({shown})", notes
    changed = []
    for name in bld.GENERATED:
        if name == "Meta":
            continue
        current = Path(data_dir) / f"{name}.lua"
        if not current.is_file() or _strip_stamp(sources.read_text(current)) != _strip_stamp(result.files[name]):
            changed.append(name)
    return changed, notes


def _check_wago(pins_doc: dict, pin: Pin, spacer: _Spacer, opener, sleep, clock, **paths) -> list[str]:
    wago.check_forever(pin)
    if not FOREVER.match(pin.ref):
        raise GenError(f"wago: pinned build {pin.ref} is not a numeric version")
    spacer.wait(BUILDS_URL)
    new = latest_forever(sources._get(BUILDS_URL, opener, timeout=API_TIMEOUT))
    if _version(new) <= _version(pin.ref):
        return []
    candidate = replace(pin, ref=new, files={f: "" for f in pin.files}, equivalent=())
    if any(not sources.cache_path(paths["cache"], candidate, f).exists() for f in candidate.files):
        spacer.wait(BUILDS_URL)  # the tables come from the same host
    hashes = sources.fetch(candidate, paths["cache"], opener=opener, sleep=sleep, clock=clock,
                           min_interval=MIN_INTERVAL, update_pins=True)
    spacer.done(BUILDS_URL)
    changed, notes = _changed_files(pins_doc, pin, new, hashes, **paths)
    tail = "".join(f"; {w}" for w in notes)
    if changed == []:
        return [f"wago: new build {new} (pinned {pin.ref}): generated data unchanged; "
                f"re-pin and list {pin.ref} under equivalent{tail}"]
    what = changed if isinstance(changed, str) else "changes " + ", ".join(changed)
    return [f"wago: new build {new} (pinned {pin.ref}): {what}; re-pin, rebuild and review{tail}"]


def _check_github(pin: Pin, spacer: _Spacer, opener) -> list[str]:
    url = GITHUB_API.format(repo=pin.repo)
    spacer.wait(url)
    try:
        body = sources._get(url, opener, GITHUB_HEADERS, timeout=API_TIMEOUT)
    except GenError as e:
        if str(e).startswith(("HTTP 403 ", "HTTP 429 ")):
            raise GenError(f"{e} (GitHub rate limit? try again later)") from e
        raise
    doc = _json(body, f"{pin.name}: {url}")
    head = doc.get("sha") if isinstance(doc, dict) else None
    if not isinstance(head, str) or not head:
        raise GenError(f"{pin.name}: no commit sha in {url}")
    if head == pin.ref:
        return []
    moved = replace(pin, ref=head)
    lines = []
    for file, want in pin.files.items():
        if not want:
            raise GenError(f"no pinned sha256 for {pin.name} {file}; rerun fetch with --update-pins")
        raw = sources.url_for(moved, file)
        spacer.wait(raw)
        if sources._sha_bytes(sources._get(raw, opener, what=f"{pin.name} {file}", timeout=API_TIMEOUT)) != want:
            lines.append(f"{pin.name}: {file} changed upstream (pinned {pin.ref[:8]}, now {head[:8]})")
    return lines


def check(pins_doc: dict, pins: dict[str, Pin], *, cache: Path, data_dir: Path, hand_file: Path,
          hotfix_file: Path | None, opener, sleep: Callable[[float], None], clock: Callable[[], float]) -> Report:
    report = Report()
    failed = False
    spacer = _Spacer(sleep, clock)
    jobs = []
    for pin in sorted(pins.values(), key=lambda p: p.kind != "wago-db2"):  # wago first, then pin order
        if pin.kind == "wago-db2":
            jobs.append(lambda pin=pin: _check_wago(pins_doc, pin, spacer, opener, sleep, clock, cache=Path(cache),
                                                    data_dir=Path(data_dir), hand_file=Path(hand_file),
                                                    hotfix_file=hotfix_file))
        elif pin.kind == "github":
            jobs.append(lambda pin=pin: _check_github(pin, spacer, opener))
    for job in jobs:
        try:
            report.lines.extend(job())
        except GenError as e:
            failed = True
            report.lines.append(f"outdated: check failed: {e}")
        except Exception as e:  # noqa: BLE001 - one broken check must not hide the others' findings
            failed = True
            report.lines.append(f"outdated: check failed: {type(e).__name__}: {e}")
    if failed:
        report.code = FAILED
    elif report.lines:
        report.code = OUTDATED
    else:
        refs = ", ".join(f"{p.name} {p.ref if p.kind == 'wago-db2' else p.ref[:8]}"
                         for p in sorted(pins.values(), key=lambda p: p.kind != "wago-db2"))
        report.lines.append(f"outdated: up to date ({refs})")
    return report

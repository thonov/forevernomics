"""Judging context: archived evidence plus the current data, overrides and hand doc."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gendata.adapters.hand import confidence_for
from gendata.hotfixes import EMPTY, HotfixLog, load_hotfixes
from gendata.luaread import read_data_file
from gendata.ingest.evidence import record_order
from gendata.model import GenError
from gendata.overrides import Override, parse_overrides
from gendata.sources import read_text


@dataclass
class Context:
    records: list[dict]
    tables: dict[str, Any]
    overrides: dict[str, Override]
    hand: dict
    build: str
    builds: frozenset[str] = frozenset()   # the data build plus Meta.equivalentBuilds
    hotfixes: HotfixLog = EMPTY            # tools/hotfixes.json: per-path cut-offs for in-game evidence

    def __post_init__(self) -> None:
        self.builds = frozenset(self.builds) | {self.build}

    @classmethod
    def load(cls, records: list[dict], data_dir: Path, hand_file: Path,
             hotfix_file: Path | None = None) -> "Context":
        data_dir = Path(data_dir)
        tables: dict[str, Any] = {}
        for p in sorted(data_dir.glob("*.lua")):
            if p.stem == "Overrides":
                continue
            tables[p.stem] = read_data_file(read_text(p), p.stem, p.name)
        ov = data_dir / "Overrides.lua"
        overrides = parse_overrides(read_text(ov), ov.name) if ov.is_file() else {}
        try:
            hand = json.loads(Path(hand_file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise GenError(f"{Path(hand_file).name}: cannot read: {e}") from e
        conf = hand.get("confidence") if isinstance(hand, dict) else None
        if not isinstance(conf, dict) or not isinstance(conf.get("data"), dict):
            raise GenError(f"{hand_file}: missing confidence.data")
        meta = tables.get("Meta")
        if not isinstance(meta, dict) or "clientBuild" not in meta:
            raise GenError("Data/Meta.lua: missing clientBuild")
        equivalent = meta.get("equivalentBuilds", [])
        if not isinstance(equivalent, list) or not all(isinstance(b, str) for b in equivalent):
            raise GenError("Data/Meta.lua: equivalentBuilds is not a list of builds")
        return cls(sorted(records, key=record_order), tables, overrides, hand, meta["clientBuild"],
                   frozenset(equivalent), load_hotfixes(hotfix_file))

    def all(self, *kinds: str) -> list[dict]:
        return [r for r in self.records if r["kind"] in kinds]

    def of(self, *kinds: str) -> list[dict]:
        """Records of the data build or an equivalent one; build-less records never drive edits and are not foreign."""
        return [r for r in self.all(*kinds) if r["build"] in self.builds]

    def foreign(self) -> list[dict]:
        return [r for r in self.records if r["build"] is not None and r["build"] not in self.builds]

    def char(self) -> dict | None:
        def latest(pool: list[dict]) -> dict | None:
            timed = [r for r in pool if r["t"] is not None] or pool
            return max(timed, key=record_order) if timed else None

        r = latest([r for r in self.records if r["kind"] == "session" and r.get("faction")]) \
            or latest([r for r in self.records if r.get("faction")])
        return {"char": r["char"], "realm": r["realm"], "faction": r["faction"]} if r else None

    def since(self, path: str) -> int | None:
        """The latest hotfix instant (epoch) touching `path`, or None."""
        return self.hotfixes.since(path)

    def fresh(self, rec: dict, path: str) -> bool:
        """The record can measure `path`: it has a time, at or after the latest hotfix touching the path.

        A record without a time is never fresh, whatever the path."""
        since = self.since(path)
        return rec["t"] is not None and (since is None or rec["t"] >= since)

    def stale(self, rec: dict, path: str) -> bool:
        """A hotfix touches `path` and the record is not fresh for it: its evidence for the path is void.

        Untouched paths keep every record, timed or not."""
        return self.since(path) is not None and not self.fresh(rec, path)

    def hotfix_set(self, path: str) -> str | None:
        """The label of the hotfix value the build applies at `path`, or None when no hotfix sets it."""
        s = self.hotfixes.values(path.split(".", 1)[0]).get(path)
        return s.confidence if s is not None else None

    def label(self, path: str) -> str:
        """The label the build gives `path`: an override's, else a hotfix value's, else the hand patterns'."""
        if path in self.overrides:
            return self.overrides[path].confidence
        hot = self.hotfix_set(path)
        if hot is not None:
            return hot
        return confidence_for(path, self.hand["confidence"]["data"])

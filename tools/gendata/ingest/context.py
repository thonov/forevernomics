"""Judging context: archived evidence plus the current data, overrides and hand doc."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gendata.adapters.hand import confidence_for
from gendata.luaread import read_data_file
from gendata.model import GenError
from gendata.overrides import Override, parse_overrides
from gendata.sources import read_text


def _order(r: dict) -> tuple:
    # Task 2's None-safe ordering; (t, key) wherever t is set
    return (r["t"] is None, r["t"] or 0, r["key"])


@dataclass
class Context:
    records: list[dict]
    tables: dict[str, Any]
    overrides: dict[str, Override]
    hand: dict
    build: str

    @classmethod
    def load(cls, records: list[dict], data_dir: Path, hand_file: Path) -> "Context":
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
        meta = tables.get("Meta")
        if not isinstance(meta, dict) or "clientBuild" not in meta:
            raise GenError("Data/Meta.lua: missing clientBuild")
        return cls(sorted(records, key=_order), tables, overrides, hand, meta["clientBuild"])

    def all(self, *kinds: str) -> list[dict]:
        return [r for r in self.records if r["kind"] in kinds]

    def of(self, *kinds: str) -> list[dict]:
        return [r for r in self.all(*kinds) if r["build"] is None or r["build"] == self.build]

    def foreign(self) -> list[dict]:
        return [r for r in self.records if r["build"] is not None and r["build"] != self.build]

    def char(self) -> dict | None:
        sessions = [r for r in self.records if r["kind"] == "session" and r.get("faction")]
        pool = sessions or [r for r in self.records if r.get("faction")]
        if not pool:
            return None
        r = max(pool, key=_order)
        return {"char": r["char"], "realm": r["realm"], "faction": r["faction"]}

    def label(self, path: str) -> str:
        if path in self.overrides:
            return self.overrides[path].confidence
        return confidence_for(path, self.hand.get("confidence", {}).get("data", {}))

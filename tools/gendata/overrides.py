"""Schema and loader for the hand-edited Data/Overrides.lua (design §6)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .luaread import read_data_file
from .model import GenError
from .sources import read_text

TEMPLATE = """\
-- HAND-EDITED. Settled source conflicts for tools/gen_data.py (design §6).
-- Entry: ["<Table>.<key>[.<field>]"] = { value = <chosen>, confidence = "C"|"L"|"U",
--   reason = "<why>", seen = { <source> = "<that source's value as Lua text>", ... } }
-- Each seen value is the Lua string literal of the observation text, as the generator stub writes it:
--   seen = { warlune = "nil", waylay = "15", other = "\\"Expert\\"" }
-- Record presence: value = true (keep) or false (drop); seen values are "present"/"absent".
local _, ns = ...
ns.Data = ns.Data or {}
ns.Data.Overrides = {
}
"""

# Shared with hotfixes.py (set paths use the same syntax, restricted to field paths).
PATH = re.compile(r"^(Crates|Writs|Rewards|Recipes|Vendor)\.[A-Za-z0-9_]+(\.[A-Za-z][A-Za-z0-9]*)?$")


@dataclass(frozen=True)
class Override:
    path: str
    value: Any
    confidence: str
    reason: str
    seen: dict[str, str]


def parse_overrides(text: str, filename: str = "Data/Overrides.lua") -> dict[str, Override]:
    table = read_data_file(text, "Overrides", filename)
    if not isinstance(table, dict):
        raise GenError("%s: Overrides must be a table of entries" % filename)
    out: dict[str, Override] = {}
    for path, entry in table.items():
        def fail(msg: str, path=path) -> GenError:
            return GenError("%s: %s: %s" % (filename, path, msg))

        if not isinstance(path, str) or not PATH.fullmatch(path):
            raise fail(
                "path must look like Table.key or Table.key.field "
                "(Table one of Crates, Writs, Rewards, Recipes, Vendor)"
            )
        if not isinstance(entry, dict) or "value" not in entry:
            raise fail("missing value")
        if entry.get("confidence") not in ("C", "L", "U"):
            raise fail("confidence must be C, L or U")
        reason = entry.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise fail("missing reason")
        if reason.strip().casefold() == "todo":
            raise fail("reason still TODO")
        seen = entry.get("seen")
        if not isinstance(seen, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in seen.items()
        ):
            raise fail("seen must map source names to strings")
        out[path] = Override(path, entry["value"], entry["confidence"], reason, seen)
    return out


def load_overrides(path: Path) -> dict[str, Override]:
    if not path.is_file():
        raise GenError(
            "Data/Overrides.lua not found; create it with the template in tools/gendata/overrides.py"
        )
    return parse_overrides(read_text(path))

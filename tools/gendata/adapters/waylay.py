"""tylxr59/Waylay (MIT): crates, writs and reward constants.

Raw schema (pinned ref 7336c457):
- `data/crates.json`: `crates[]` with `itemId, name, tier, category, quality, reqLevel, favor,
  options[] {itemId, name, qty}`.
- `data/writs.json`: `writs[]` with `itemId, name, professions, tier, npc, zone, questId, rep,
  requires[] {itemId, name, qty}, requiresSource` (plus optional `npcId, npcType, coords`).
- `data/faction.json`: `factions.{alliance,horde}.id`, `firstCrate {rep, favor}`,
  `receipt {itemId, favor, rep, minStanding}`, `writRepByTier`, `coinPouchCopper` (per tier),
  plus `standings`, `legacyRepBonus` and the Favor shop `rewards`, which are not used.
"""
from __future__ import annotations

from pathlib import Path

from ..model import GenError, SourceData
from .common import Where

NAME = "waylay"
CRATES = "data/crates.json"
WRITS = "data/writs.json"
FACTION = "data/faction.json"
TIERS = ("Journeyman", "Expert", "Artisan")

PROVIDES = {
    "Crates": frozenset({"name", "tier", "level", "quality", "favor", "options"}),
    # Writs.rep is not provided: the build takes it from Rewards[tier].rep; load() checks they agree here.
    "Writs": frozenset({"name", "quest", "tier", "item", "qty"}),
    "Rewards": frozenset({"rep", "pouchCopper", "item", "favor", "minStanding",
                          "allianceFaction", "hordeFaction"}),
}


def _crates(root: Path) -> dict:
    where = Where(NAME, CRATES)
    out = {}
    for cid, rec, w in where.records(where.load(root), "crates", "crate", "itemId"):
        out[cid] = {
            "name": w.field(rec, "name"),
            "tier": w.field(rec, "tier"),
            "level": w.integer(rec, "reqLevel"),
            "quality": w.field(rec, "quality"),
            "favor": w.integer(rec, "favor", nullable=True),
            "options": w.options(rec),
        }
    return out


def _writs(root: Path) -> dict:
    where = Where(NAME, WRITS)
    out = {}
    for wid, rec, w in where.records(where.load(root), "writs", "writ", "itemId"):
        requires = w.list_field(rec, "requires")
        if len(requires) != 1:
            raise w.error(f"expected 1 required item, found {len(requires)}")
        req = requires[0]
        rw = w.at(f"{w.record} requires[0]")
        if not isinstance(req, dict):
            raise rw.error("expected an object")
        out[wid] = {
            "name": w.field(rec, "name"),
            "quest": w.integer(rec, "questId"),
            "tier": w.field(rec, "tier"),
            "rep": w.integer(rec, "rep"),
            "item": rw.integer(req, "itemId"),
            "qty": rw.integer(req, "qty"),
        }
    return out


def _rewards(root: Path) -> dict:
    where = Where(NAME, FACTION)
    doc = where.load(root)
    rep_by_tier = where.object_field(doc, "writRepByTier")
    pouch = where.object_field(doc, "coinPouchCopper")
    out: dict = {}
    for tier in TIERS:
        out[tier] = {
            "rep": where.at("writRepByTier").integer(rep_by_tier, tier),
            "pouchCopper": where.at("coinPouchCopper").integer(pouch, tier),
        }
    receipt = where.object_field(doc, "receipt")
    rw = where.at("receipt")
    out["receipt"] = {
        "item": rw.integer(receipt, "itemId"),
        "favor": rw.integer(receipt, "favor"),
        "rep": rw.integer(receipt, "rep"),
        "minStanding": rw.field(receipt, "minStanding"),
    }
    first = where.object_field(doc, "firstCrate")
    fw = where.at("firstCrate")
    out["firstCrate"] = {"rep": fw.integer(first, "rep"), "favor": fw.integer(first, "favor")}
    factions = where.object_field(doc, "factions")
    sides = where.at("factions")
    alliance = sides.object_field(factions, "alliance")
    horde = sides.object_field(factions, "horde")
    out["currency"] = {
        "allianceFaction": where.at("factions.alliance").integer(alliance, "id"),
        "hordeFaction": where.at("factions.horde").integer(horde, "id"),
    }
    return out


def load(root: Path) -> SourceData:
    tables = {"Crates": _crates(root), "Writs": _writs(root), "Rewards": _rewards(root)}
    for wid, w in tables["Writs"].items():
        where = f"{NAME} {WRITS}: writ {wid}"
        if w["tier"] not in TIERS:
            raise GenError(f"{where}: unknown tier {w['tier']}")
        want = tables["Rewards"][w["tier"]]["rep"]
        if w["rep"] != want:
            raise GenError(f"{where}: rep {w['rep']} differs from writRepByTier.{w['tier']} {want}")
    return SourceData(NAME, tables, dict(PROVIDES), partial=frozenset({"Rewards"}))

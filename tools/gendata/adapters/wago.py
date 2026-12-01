"""wago.tools DB2 CSV exports of the Forever client (product wowf, build 1.60.*): recipes and vendor prices.

Recipe selection ports the exclusion regex and the yield rounding of Warlune's forever-waylaid-ledger
`scripts/generate-recipes.mjs` (MIT, Copyright (c) 2026 Warlune).

Tables and the columns read (every other column is ignored; join keys marked *):
`SpellEffect.csv` SpellID*, Effect, EffectItemType, EffectBasePointsF, Variance;
`SpellReagents.csv` SpellID*, Reagent_0..7, ReagentCount_0..7;
`SkillLineAbility.csv` Spell*, SkillLine; `SpellName.csv` ID*, Name_lang;
`ItemSparse.csv` ID*, BuyPrice, VendorStackCount.
"""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Mapping, Sequence

from ..model import GenError, Recipe, SourceData
from ..sources import Pin

NAME = "wago"
PROFESSIONS = {164: "Blacksmithing", 165: "Leatherworking", 171: "Alchemy", 186: "Mining",
               197: "Tailoring", 202: "Engineering", 333: "Enchanting"}
EXCLUDED_NAME = re.compile(r"\b(?:test|old|mass|transmute|melt key)\b", re.I)
EFFECT_CREATE_ITEM = 24
REAGENT_SLOTS = 8

RECIPE_FIELDS = frozenset({"item", "profession", "yieldMin", "yieldMax", "reagents"})
VENDOR_FIELDS = frozenset({"price"})


def check_forever(pin: Pin) -> None:
    if pin.product != "wowf" or not re.match(r"^1\.60\.", pin.ref):
        raise GenError(f"wago: {pin.product} {pin.ref} is not a Forever build; "
                       "Classic recipes are not allowed (design §6)")


def read_csv(path: Path, required: Sequence[str]) -> list[dict[str, str]]:
    path = Path(path)
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            have = set(reader.fieldnames or ())
            for name in required:
                if name not in have:
                    raise GenError(f"{path.name}: missing column {name}")
            return list(reader)
    except OSError as e:
        raise GenError(f"{path.name}: cannot read: {e}") from e


def yield_range(base: float, variance: float) -> tuple[int, int]:
    """JS `Math.round` semantics (floor(x + 0.5)), as the ledger does; not Python's `round`."""
    lo = max(1, math.floor(base * (1 - variance / 2) + 0.5))
    hi = max(lo, math.floor(base * (1 + variance / 2) + 0.5))
    return lo, hi


def _num(row: dict[str, str], column: str, file: str, default: float | None = None) -> float:
    text = row[column].strip()
    if text == "":
        if default is not None:
            return default
        raise GenError(f"{file}: row {row.get('ID', '?')}: empty {column}")
    try:
        return float(text)
    except ValueError as e:
        raise GenError(f"{file}: row {row.get('ID', '?')}: {column} is not a number: {text!r}") from e


def load_recipes(db2_dir: Path, excluded_spells: Mapping[int, str]) -> list[Recipe]:
    db2_dir = Path(db2_dir)
    reagent_cols = [f"Reagent_{i}" for i in range(REAGENT_SLOTS)]
    count_cols = [f"ReagentCount_{i}" for i in range(REAGENT_SLOTS)]
    effects = read_csv(db2_dir / "SpellEffect.csv",
                       ["SpellID", "Effect", "EffectItemType", "EffectBasePointsF", "Variance"])
    reagent_rows = read_csv(db2_dir / "SpellReagents.csv", ["SpellID", *reagent_cols, *count_cols])
    abilities = read_csv(db2_dir / "SkillLineAbility.csv", ["Spell", "SkillLine"])
    names = read_csv(db2_dir / "SpellName.csv", ["ID", "Name_lang"])

    name_of = {int(r["ID"]): r["Name_lang"] for r in names}
    skill_of: dict[int, int] = {}
    for r in abilities:
        line = int(r["SkillLine"])
        if line in PROFESSIONS:
            skill_of.setdefault(int(r["Spell"]), line)
    reagents_of: dict[int, list[tuple[int, int]]] = {}
    for r in reagent_rows:
        spell = int(r["SpellID"])
        got = [(int(r[a]), int(r[b])) for a, b in zip(reagent_cols, count_cols)
               if int(r[a]) > 0 and int(r[b]) > 0]
        if got:
            reagents_of.setdefault(spell, []).extend(got)

    out: dict[int, Recipe] = {}
    for r in effects:
        if int(r["Effect"]) != EFFECT_CREATE_ITEM:
            continue
        spell = int(r["SpellID"])
        if spell in out or spell in excluded_spells or spell not in skill_of or spell not in reagents_of:
            continue
        base = _num(r, "EffectBasePointsF", "SpellEffect.csv")
        if not base.is_integer() or base < 1:
            continue
        if EXCLUDED_NAME.search(name_of.get(spell, "")):
            continue
        lo, hi = yield_range(base, _num(r, "Variance", "SpellEffect.csv", default=0.0))
        out[spell] = Recipe(spell, int(r["EffectItemType"]), PROFESSIONS[skill_of[spell]], lo, hi,
                            tuple(reagents_of[spell]))
    return [out[s] for s in sorted(out)]


def vendor_source(itemsparse: list[dict], vendor_items: frozenset[int]) -> SourceData:
    """`Vendor[item] = {price}` per unit, for whitelisted items with BuyPrice > 0."""
    vendor: dict[int, dict] = {}
    for r in itemsparse:
        item = int(r["ID"])
        buy = int(r["BuyPrice"] or 0)
        if item not in vendor_items or buy <= 0:
            continue
        stack = max(1, int(r["VendorStackCount"] or 0))
        price = buy // stack if buy % stack == 0 else buy / stack
        vendor[item] = {"price": price}
    return SourceData(NAME, {"Vendor": vendor}, {"Vendor": VENDOR_FIELDS})


def recipes_source(name: str, recipes: list[Recipe], spells: set[int]) -> SourceData:
    """`Recipes[spell]` records for `spells`. Reagents are sorted ascending by item ID, once, here,
    so every source lists them the same way (preflight P23)."""
    table: dict[int, dict] = {}
    for r in recipes:
        if r.spell not in spells:
            continue
        table[r.spell] = {
            "item": r.item,
            "profession": r.profession,
            "yieldMin": r.yield_min,
            "yieldMax": r.yield_max,
            "reagents": [{"item": i, "qty": q} for i, q in sorted(r.reagents)],
        }
    return SourceData(name, {"Recipes": table}, {"Recipes": RECIPE_FIELDS})

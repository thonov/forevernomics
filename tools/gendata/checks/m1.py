"""M1 checklist rows (docs/checklists/m1.md) and their judges (spec section 5.5).

Judges report what the game showed as `Measured` / `HandValue` edits and return a `Verdict`; the `Editor` decides
whether an edit is a correction. A judge's edits and notes depend only on the records and on data ingest never
writes, so a second run over the same records emits the same edits.
"""
from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction
from typing import Any

from gendata.ingest.changes import (Container, Fill, Ids, Mixed, Other, Pouch, QuestReward, ReceiptBuy, ReceiptUse,
                                    TurnIn, Writ, classify, window)
from gendata.ingest.context import Context
from gendata.ingest.edits import DELETE, HandValue, Measured, current
from gendata.ingest.evidence import fn_fields, record_order
from gendata.ingest.model import Action, Choice, Question, Row, Verdict, _int, as_list, combine, currency, faction, item
from gendata.model import GenError

ORE_CRATE = 248697
M0_P09 = {"11370": "Dark Iron Ore", "11099": "Dark Iron Ore",
          "tip248697": "Waylaid Crate: Artisan Ore / Requires Level 35"}
NEUTRAL_AH = (("5a", 1434, "Booty Bay"), ("5b", 1446, "Gadgetzan"), ("5c", 1452, "Everlook"))
FACTION_WRITS = (264136, 264139, 264156, 264159)
SEALED = range(248765, 248780)
POUCHES = (284584, 284585, 284586)
RECEIPT, CONTAINER, LABEL = 262902, 262917, 280179
# [L] docs/research/favor-system.md, receipt section: the receipt works on any empty crate; the helper links
# the lowest tier, Waylaid Crate: Apprentice Herbs
EMPTY_CRATE = 248682
# [U] docs/research/favor-system.md, receipt section: the quest that turns in the Notarized Shipping Container
CONTAINER_QUEST = 93862
FAVOR = 3402
FACTION_IDS = {"Alliance": 2586, "Horde": 2587}
FACTION_NAMES = {2586: "Azeroth Commerce Authority", 2587: "Durotar Supply and Logistics"}
# Legacy talents, read by the helper from the Legacy talent trees (C_Traits) when a change window closes:
# Diplomat +2% reputation a rank (5 ranks); Performance Bonus a 5% chance a rank (3 ranks) of double Favor from a
# crate turn-in. [L] docs/research/favor-system.md, multipliers. The helper's `diplomat` flag reads the first spell.
DIPLOMAT = 1225485
PERFORMANCE = 1225456
# Turn-ins that must agree on a crate group's Favor while Performance Bonus may be active (any rank not read as 0):
# all of them doubled is then at most 0.15^3 = 0.3% likely (two: 2%). With rank 0 read in every turn-in, 2 do.
DOUBLED_AGREE = 3
REACTIONS = {4: "Neutral", 5: "Friendly", 6: "Honored", 7: "Revered", 8: "Exalted"}
BLUE_SEALED = range(248775, 248780)
TIERS = ("Journeyman", "Expert", "Artisan")
# One-time quests of the 2026-12-08 hotfix, by title (their quest IDs are not known yet): Rewards key of each.
# [L] docs/superpowers/specs/2026-12-09-hotfix-tracking-design.md
ONE_TIME = {"You're Hired!": "youreHired", "Special Deliveries": "specialDeliveries"}

MD_PARENTS = {"9": ("9.3", "9.7", "9.11")}

_OTHER = {"Alliance": "Horde", "Horde": "Alliance"}
_HOUSE_NOTE = "house unconfirmed until a sale here shows the Neutral cut (row 9.3)"
_ORE_EDIT = 'Data/Overrides.lua ["Crates.248697.options"]'
_ORE_REDO = ("to take the new answer, revert the Crates.248697.options line in Data/Overrides.lua and delete its "
             "entry from applied.json")


def _latest(recs: list[dict]) -> dict | None:
    return max(recs, key=record_order) if recs else None


def _with_note(v: Verdict, text: str) -> None:
    if text in v.note:
        return
    v.note = f"{v.note}; {text}" if v.note else text


# -- shared AH helpers ---------------------------------------------------------------------------------------

def _complete(d: dict) -> bool:
    return (_int(d.get("map")) and isinstance(d.get("realZone"), str) and d["realZone"] != ""
            and isinstance(d.get("subZone"), str) and d["subZone"] != "")


def _incomplete_line(r: dict) -> str:
    d = r["data"]
    return f"AH record incomplete (t={r['t']}): map {d.get('map')}, {d.get('realZone')}/{d.get('subZone')}"


def ah_groups(ctx: Context, row_map: int, row_subzone: str) -> dict[tuple[int, str, str], int]:
    """The complete `ah` records at a row's map or subzone, counted by (map, realZone, subZone)."""
    out: Counter = Counter()
    for r in ctx.of("ah"):
        d = r["data"]
        if _complete(d) and (d["map"] == row_map or d["subZone"] == row_subzone):
            out[(d["map"], d["realZone"], d["subZone"])] += 1
    return dict(out)


def _single(ctx: Context, row_map: int, row_subzone: str) -> tuple | None:
    groups = ah_groups(ctx, row_map, row_subzone)
    return next(iter(groups)) if len(groups) == 1 else None


def _guarded(row_id: str, t: tuple) -> bool:
    """The tuple names another neutral row's map or subzone: it cannot settle this row."""
    return any(rid != row_id and (t[0] == m or t[2] == s) for rid, m, s in NEUTRAL_AH)


def final_key(ctx: Context, row_id: str) -> int | None:
    """The AH map a 5a-5c row settles on: None when it has no tuple, two or more, or a guarded one."""
    _, row_map, row_subzone = next(x for x in NEUTRAL_AH if x[0] == row_id)
    t = _single(ctx, row_map, row_subzone)
    if t is None or _guarded(row_id, t):
        return None
    return t[0]


def is_neutral(ctx: Context, map: int | None, subzone: str | None) -> bool:
    """A known neutral house, from records, NEUTRAL_AH and only the ahZones entries ingest never writes."""
    neutral_keys = {str(m) for _, m, _ in NEUTRAL_AH}
    hand = ctx.hand["ahZones"]["data"]
    singles = [t for t in (_single(ctx, m, s) for _, m, s in NEUTRAL_AH) if t is not None]
    if map is not None:
        if any(map == m for _, m, _ in NEUTRAL_AH):
            return True
        if any(map == t[0] for t in singles):
            return True
        if str(map) in hand and str(map) not in neutral_keys:
            return True
    if subzone is not None:
        if any(subzone == s for _, _, s in NEUTRAL_AH):
            return True
        if any(subzone == t[2] for t in singles):
            return True
        if any(k not in neutral_keys and isinstance(e, dict) and e.get("subzone") == subzone
               for k, e in hand.items()):
            return True
    return False


# -- judges --------------------------------------------------------------------------------------------------

_NO_CAPTURE = "error capture was not active (BugGrabber?); disable it or check /fnd errors"
_LOADED_LATE = "the helper loaded after Forevernomics; its load errors were not captured"


def _load(ctx: Context) -> Verdict:
    latest = _latest(ctx.of("session"))
    newest = _latest(ctx.all("session"))
    foreign = None
    if newest is not None and newest["build"] not in ctx.builds and (latest is None or newest is not latest):
        foreign = f"latest session is build {newest['build']}, not {ctx.build}"
    if latest is None:
        return Verdict("open", "no session recorded yet" + (f"; {foreign}" if foreign else ""))
    data = latest["data"]
    errors = []
    for r in ctx.all("error"):
        # the session is of this build; an error recorded before the build was known has none
        if r["session"] != latest["session"] or (r["build"] is not None and r["build"] not in ctx.builds):
            continue
        text = (str(r["data"].get("msg") or "") + "\n" + str(r["data"].get("stack") or "")).replace("\\", "/")
        if "addons/forevernomics/" in text.lower():
            errors.append(r)
    evidence = [f"helper loaded first: {'yes' if data.get('firstLoaded') else 'no'}"]
    notes = []
    if data.get("errorCapture") is False:   # a missing field (an older helper) counts as active
        notes.append(_NO_CAPTURE)
    if data.get("firstLoaded") is False:
        notes.append(_LOADED_LATE)
    if not data.get("fnLoaded"):
        notes.append("Forevernomics did not load")
    if errors:
        first = (str(errors[0]["data"].get("msg") or "").splitlines() or [""])[0]
        notes.append(f"{len(errors)} Forevernomics error(s) since load: {first}")
    status = "needs you" if notes else "pass"
    if not notes:
        notes.append("no Forevernomics error since load")
    if foreign:
        notes.append(foreign)
    return Verdict(status, "; ".join(notes), evidence=evidence)


_TABLES_RE = re.compile(r"data tables (\S+)")
_CLIENT_RE = re.compile(r"client (\S+)")


def _version(ctx: Context) -> Verdict:
    latest = _latest([r for r in ctx.all("slash") if r["data"].get("args") == "version"])
    if latest is None:
        return Verdict("open", "press Run")
    d = c = None
    for line in as_list(latest["data"].get("lines")):
        if not isinstance(line, str):
            continue
        m, n = _TABLES_RE.search(line), _CLIENT_RE.search(line)
        if m and n:
            d, c = m.group(1), n.group(1)
    if c in ctx.builds and d == ctx.build:
        same = "" if c == ctx.build else f" (equivalent to {ctx.build})"
        return Verdict("pass", f"client {c}{same}, data tables {d}")
    if c in ctx.builds and d is not None:
        # the client is right and the data is built for it: the addon still runs the data it loaded earlier
        return Verdict("needs you", f"client {c}, data tables {d}: the addon has older data loaded; /reload so it "
                                    f"loads the data for {ctx.build}, then press Run again")
    return Verdict("needs you", f"client {c or '?'}, data tables {d or '?'}: rebuild the data for the client build")


def _ore_names(ctx: Context) -> Verdict:
    resolved: list[tuple[dict, str, dict]] = []
    skipped = 0
    runs = [r for r in ctx.all("probe", "slash") if r["kind"] == "probe" or r["data"].get("args") == "probe"]
    for r in runs:   # /fn probe from the probe log and from the panel's Run capture, latest by (t, key)
        for line in as_list(r["data"].get("lines")):
            if not isinstance(line, str):
                continue
            tag, fields = fn_fields(line)
            if tag != "P09":
                continue
            if "error" in fields or any(v == "pending" for v in fields.values()):
                skipped += 1
                continue
            resolved.append((r, line, fields))
    if not resolved:
        note = "P09 still pending; run /fn probe again after the items load" if skipped else "press Run"
        return Verdict("open", note)
    rec = _latest([r for r, _, _ in resolved])
    _, line, fields = [x for x in resolved if x[0] is rec][-1]
    if fields == M0_P09:
        return Verdict("pass", "ore names and tooltip as in M0", evidence=[line])
    findings = []
    for k in list(M0_P09) + sorted(k for k in fields if k not in M0_P09):
        old, new = M0_P09.get(k, "(none)"), fields.get(k, "(missing)")
        if old != new:
            findings.append(f"{k}: M0 {old}, now {new}")
    return Verdict("differs", "ore names or tooltip differ from M0", evidence=[line], findings=findings)


def _ore_fill(ctx: Context) -> Verdict:
    recs = [r for r in ctx.of("answer") if r["data"].get("row") == "4"]
    if not recs:
        return Verdict("open", "not answered yet")
    latest = _latest(recs)   # a misclick is corrected by answering again
    choice = str(latest["data"].get("choice"))
    evidence = [f"earlier answer {r['data'].get('choice')} at {r['t']}" for r in recs
                if r is not latest and str(r["data"].get("choice")) != choice]
    path = f"Crates.{ORE_CRATE}.options"
    if path not in ctx.overrides:
        return Verdict("needs you", f"no override {path}; edit {_ORE_EDIT} value", evidence=evidence)
    cur = as_list(ctx.overrides[path].value)
    base = [o for o in cur if o["item"] != 11099]
    b = ctx.build
    if choice == "only-11370":
        return Verdict("pass", f"only {item(11370)} fills the bundle", evidence=evidence,
                       edits=[Measured(path, base, f"confirmed in game {b}: only 11370 fills the bundle")])
    if choice == "both":
        return Verdict("pass", f"{item(11370)} and {item(11099)} both fill the bundle", evidence=evidence,
                       edits=[Measured(path, base + [{"item": 11099, "qty": 20}],
                                       f"confirmed in game {b}: 11370 and 11099 both fill the bundle")])
    if choice == "only-11099":
        return Verdict("needs you", f"only {item(11099)} fills the bundle: record it under Findings and ask before editing "
                                    f"{_ORE_EDIT}", evidence=evidence)
    return Verdict("needs you", f"unknown answer {choice}; check in game, then edit {_ORE_EDIT} value",
                   evidence=evidence)


def _ah_judge(row_id: str, row_map: int, row_subzone: str):
    def judge(ctx: Context) -> Verdict:
        evidence = []
        first = row_id == NEUTRAL_AH[0][0]
        for r in ctx.of("ah"):
            d = r["data"]
            if not _complete(d):
                mine = d.get("map") == row_map or d.get("subZone") == row_subzone
                nobody = not any(d.get("map") == m or d.get("subZone") == s for _, m, s in NEUTRAL_AH)
                if mine or (first and nobody):
                    evidence.append(_incomplete_line(r))
            elif first and not is_neutral(ctx, d["map"], d["subZone"]):
                evidence.append(f"AH at {d['realZone']} / {d['subZone']} (map {d['map']}): "
                                "not a known neutral house")
        groups = ah_groups(ctx, row_map, row_subzone)
        if not groups:
            return Verdict("open", "AH not opened here yet", evidence=evidence)
        if len(groups) > 1:
            listed = ", ".join(f"{m}/{z}/{s} x{n}" for (m, z, s), n in
                               sorted(groups.items(), key=lambda kv: tuple(str(x) for x in kv[0])))
            return Verdict("needs you", f"AH records disagree: {listed}; check in game, then edit "
                                        "tools/hand_data.json ahZones", evidence=evidence)
        (map_, zone, sub), = groups
        if _guarded(row_id, (map_, zone, sub)):
            return Verdict("needs you", f"AH record {map_}/{zone}/{sub} names another neutral house's map or "
                                        "subzone; check in game, then edit tools/hand_data.json ahZones",
                           evidence=evidence)
        b = ctx.build
        if map_ == row_map:
            if str(row_map) not in ctx.hand["ahZones"]["data"]:
                return Verdict("needs you", f"no ahZones entry for map {row_map}; add it to tools/hand_data.json "
                                            "ahZones by hand", evidence=evidence)
            reason = f"in game {b}: AH map {map_}"
            return Verdict("pass", f"map {map_}: {zone} / {sub}", evidence=evidence,
                           edits=[Measured(f"AHZones.{map_}.zone", zone, reason),
                                  Measured(f"AHZones.{map_}.subzone", sub, reason)])
        return Verdict("pass", f"map {map_} (data had {row_map}): {zone} / {sub}", evidence=evidence,
                       edits=[HandValue("ahZones", (str(row_map),), DELETE),
                              HandValue("ahZones", (str(map_),), {"house": "Neutral", "zone": zone, "subzone": sub})])
    return judge


def _writs(ctx: Context) -> Verdict:
    latest: dict[str, dict] = {}
    for r in ctx.of("answer"):
        if r["data"].get("row") == "6":
            latest[str(r["data"].get("subject"))] = r   # records are in (t, key) order
    writs = ctx.tables.get("Writs", {})
    hand = ctx.hand.get("factionWrits", {}).get("data", {})
    evidence, findings, conflicts = [], [], []
    answered: set[int] = set()
    for s in sorted(latest, key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else 0, x)):
        r = latest[s]
        if not s.isdigit():
            evidence.append(f"{s}: not a writ ID, ignored")
            continue
        wid = int(s)
        answered.add(wid)
        listed = (writs.get(wid) or {}).get("faction") or hand.get(s)
        if listed not in _OTHER:
            listed = None
        f = r.get("faction")
        choice = r["data"].get("choice")
        evidence.append(f"{wid} (listed {listed or 'no faction'}): {choice} accept on {f}")
        if f not in _OTHER or choice not in ("can", "cannot"):
            conflicts.append(wid)
            findings.append(f"Writ {wid}: answer {choice} on faction {f} is not understood; answer again")
            continue
        other = _OTHER[f]
        expected = "cannot" if listed == other else "can"
        if choice == expected:
            continue
        conflicts.append(wid)
        if choice == "can":
            findings.append(f"Writ {wid} is listed {other} but can be accepted on {f}: "
                            "the factionWrits listing may be wrong")
        elif listed == f:
            findings.append(f"Writ {wid} is listed {f} but cannot be accepted on {f}: the listing may be wrong "
                            "or the writ is gated (standing, one-time, already done, or level 20/35); check in game")
        else:
            findings.append(f"Writ {wid} (no faction listed) cannot be accepted on {f}: it may be {other}-only, "
                            "or gated; check in game")
    quests = ctx.all("quest")
    for wid in sorted(answered | set(FACTION_WRITS)):
        q = (writs.get(wid) or {}).get("quest")
        if q is None:
            continue
        for r in quests:
            if r["data"].get("accepted") == q:
                evidence.append(f"writ {wid}: quest {q} accepted at {r['t']}")
    carried = ["M1 follow-up: writs 264136, 264139, 264156 and 264159 on the other faction (one character)"]
    if conflicts:
        status, note = "needs you", "writs " + ", ".join(item(w) for w in conflicts) + " disagree with the listing"
    elif not answered:
        status, note = "open", "not answered yet"
    elif set(FACTION_WRITS) <= answered:
        status, note = "pass", "every writ answered as listed"
    else:
        status = "open"
        note = f"{len(set(FACTION_WRITS) & answered)} of {len(FACTION_WRITS)} writs answered"
    return Verdict(status, note, evidence=evidence, findings=findings, carried=carried)


def _variants(ctx: Context) -> dict[int, dict]:
    out = {}
    for variants in ctx.tables.get("Recipes", {}).values():
        for v in variants if isinstance(variants, list) else ():
            if isinstance(v, dict) and _int(v.get("spell")):
                out[v["spell"]] = v
    return out


def _complete_recipe(rec: dict) -> bool:
    try:
        reagents = as_list(rec.get("reagents"))
    except GenError:
        return False
    return bool(_int(rec.get("yieldMin")) and _int(rec.get("yieldMax")) and reagents
                and all(isinstance(x, dict) and _int(x.get("item")) and _int(x.get("qty")) for x in reagents))


def _recipes(ctx: Context) -> Verdict:
    latest: dict[Any, dict] = {}     # the latest entry per spell
    complete: dict[Any, dict] = {}   # the latest complete entry per spell
    for r in ctx.of("recipes"):
        for rec in as_list(r["data"].get("recipes")):
            if isinstance(rec, dict):
                latest[rec.get("spell")] = rec
                if _complete_recipe(rec):
                    complete[rec.get("spell")] = rec
    if not latest:
        return Verdict("open", "no profession window opened yet")
    variants = _variants(ctx)
    tracked = ctx.tables.get("Tracked", {})
    edits, evidence, carried = [], [], []
    compared = others = incomplete = 0
    reason = f"in game {ctx.build}: profession window"
    for spell in sorted(latest, key=lambda s: (not _int(s), s if _int(s) else 0, str(s))):
        rec = latest[spell]
        if spell in variants and _int(spell):
            if spell not in complete:
                incomplete += 1
                evidence.append(f"recipe {spell}: incomplete record, not compared")
                continue
            rec = complete[spell]
            reagents = as_list(rec.get("reagents"))
            compared += 1
            edits += [Measured(f"Recipes.{spell}.yieldMin", rec["yieldMin"], reason),
                      Measured(f"Recipes.{spell}.yieldMax", rec["yieldMax"], reason),
                      Measured(f"Recipes.{spell}.reagents",
                               sorted(({"item": x["item"], "qty": x["qty"]} for x in reagents),
                                      key=lambda x: x["item"]), reason)]
        elif rec.get("item") in tracked:
            carried.append(f"Discovery: recipe {spell} (item {rec.get('item')}) is not in Data/Recipes.lua")
        else:
            others += 1
    note = f"compared {compared}, other recipes {others}" + (f", incomplete {incomplete}" if incomplete else "")
    return Verdict("pass" if compared else "open", note, edits=edits, evidence=evidence, carried=carried)


def _vial(ctx: Context) -> Verdict:
    vendor = ctx.tables.get("Vendor", {})
    best: dict[int, tuple[int, int, int]] = {}   # item -> (unit, price, stack)
    malformed: set[int] = set()
    evidence = []
    for r in ctx.of("merchant"):
        for e in as_list(r["data"].get("items")):
            if not isinstance(e, dict) or e.get("item") not in vendor:
                continue
            iid, price, stack = e["item"], e.get("price"), e.get("stack")
            if e.get("currency") is not None or price == 0:
                continue
            if not (_int(price) and _int(stack)) or stack <= 0 or price % stack != 0:
                malformed.add(iid)
                evidence.append(f"{iid}: {price} per {stack} not a whole unit price")
                continue
            unit = price // stack
            if iid not in best or unit >= best[iid][0]:   # records are in (t, key) order: ties keep the latest
                best[iid] = (unit, price, stack)
    b = ctx.build
    edits, notes = [], []
    statuses: dict[int, str] = {}
    for iid in sorted(set(best) | malformed):
        if iid not in best:
            statuses[iid] = "unattributed"
            notes.append(f"{item(iid)}: no whole unit price")
            continue
        unit, price, stack = best[iid]
        path = f"Vendor.{iid}.price"
        data = current(ctx, path)
        if not _int(data):
            statuses[iid] = "needs you"
            notes.append(f"{item(iid)}: {unit} in game, no price in data; edit Data/Overrides.lua [\"{path}\"]")
        elif unit >= data:
            statuses[iid] = "pass"
            notes.append(f"{item(iid)}: {unit} in game")
            edits.append(Measured(path, unit, f"in game {b}: {price} per {stack}"))
        else:
            statuses[iid] = "needs you"
            notes.append(f"{item(iid)}: {unit} in game vs {data} in data; possible reputation or PvP-rank discount, "
                         "check at a vendor where you are Neutral or Friendly")
    status = statuses.get(3372, "open")
    if 3372 not in statuses:
        notes.insert(0, f"{item(3372)} not priced at a vendor yet")
    return Verdict(status, "; ".join(notes), edits=edits, evidence=evidence)


def _first_crate(ctx: Context) -> Verdict:
    return Verdict("open", "not possible on this character",
                   carried=["M1 follow-up (needs a fresh character): first-crate bonus, row 9a-c "
                            "(Shipping Label 280179)"])


def _names(ctx: Context) -> Verdict:
    rec = _latest(ctx.of("read"))
    if rec is None:
        return Verdict("open", "press Read")
    f = rec.get("faction")
    own = FACTION_IDS.get(f)
    currencies = rec["data"].get("currencies") or {}
    factions = rec["data"].get("factions") or {}
    cname = currencies.get(str(FAVOR)) if isinstance(currencies, dict) else None
    fname = factions.get(str(own)) if isinstance(factions, dict) and own is not None else None
    carried = []
    if f in _OTHER:
        o = _OTHER[f]
        carried.append(f"M1 follow-up: {o} faction ID {FACTION_IDS[o]} (one character)")
    if own is not None and isinstance(cname, str) and "Favor" in cname and fname == FACTION_NAMES[own]:
        b = ctx.build
        key = "hordeFaction" if f == "Horde" else "allianceFaction"
        return Verdict("pass", f"{currency(FAVOR)} is the Favor currency, {faction(own)} is the {f} faction",
                       carried=carried,
                       edits=[Measured("Rewards.currency.favorCurrency", FAVOR,
                                       f"read in game {b}: currency {FAVOR} is {cname}"),
                              Measured(f"Rewards.currency.{key}", own, f"read in game {b}: faction {own} is {fname}")])
    return Verdict("needs you", f"read on {f}: {currency(FAVOR)} reads {cname}, "
                                f"{faction(own) if own is not None else 'faction ' + str(own)} reads {fname}; expected "
                                f"a Favor currency and {FACTION_NAMES.get(own, 'a known faction')}", carried=carried)


# -- measured rows: change attribution (9.7, 9.11, 9a-a, 9a-b) -----------------------------------------------

def ids(ctx: Context) -> Ids:
    """The item, quest and faction IDs `classify` needs, from the data tables and the constants above."""
    crates = ctx.tables.get("Crates", {})
    writs = ctx.tables.get("Writs", {})
    rewards = ctx.tables.get("Rewards", {})
    options: dict[int, frozenset[tuple[int, int]]] = {}
    for cid, c in crates.items():
        try:
            opts = as_list(c.get("options")) if isinstance(c, dict) else []
        except GenError:
            opts = []
        options[cid] = frozenset((o["item"], o["qty"]) for o in opts
                                 if isinstance(o, dict) and _int(o.get("item")) and _int(o.get("qty")))
    pouches = set(POUCHES) | {v["pouchItem"] for v in rewards.values()
                              if isinstance(v, dict) and _int(v.get("pouchItem"))}
    return Ids(
        crates=frozenset(crates), sealed=frozenset(SEALED), pouches=frozenset(pouches),
        writs=frozenset(writs) | frozenset(FACTION_WRITS), crate_options=options,
        writ_items={w: (e["item"], e["qty"]) for w, e in writs.items()
                    if isinstance(e, dict) and _int(e.get("item")) and _int(e.get("qty"))},
        writ_quests={e["quest"]: w for w, e in writs.items() if isinstance(e, dict) and _int(e.get("quest"))},
        receipt=RECEIPT, container=CONTAINER, container_quest=CONTAINER_QUEST, faction_ids=dict(FACTION_IDS),
        diplomat_spell=DIPLOMAT, performance_spell=PERFORMANCE,
        sealed_writs=frozenset(v["sealedWrit"] for v in rewards.values()
                               if isinstance(v, dict) and _int(v.get("sealedWrit"))))


def _events(ctx: Context) -> tuple[Ids, list[tuple[dict, Any]]]:
    i = ids(ctx)
    return i, [(r, classify(r, i)) for r in ctx.of("change")]   # ctx.of keeps (t, key) order


def _window_line(rec: dict, ev: Any, i: Ids) -> str:
    w = window(rec, i)
    parts = [ev.reason] if isinstance(ev, Mixed) else []
    parts.append("items " + (", ".join(f"{item(k)}:{w.items[k]}" for k in sorted(w.items)) or "none"))
    if w.quests:
        parts.append("quests " + ", ".join(str(q) + (f" ({w.titles[q]})" if q in w.titles else "")
                                           for q in w.quests))
    return f"{rec['t']}: " + ", ".join(parts)


def _mixed_rows(rec: dict, i: Ids) -> set[str]:
    """The rows a Mixed window is unattributed on: by the measured items it touches."""
    rows = set()
    w = window(rec, i)
    for item, d in w.items.items():
        if item in i.pouches:
            rows |= {"9a-a", "9a-e"} if d > 0 else {"9.11"}
        elif item in i.sealed:
            rows.add("9.7")
        elif item in (i.receipt, i.container):
            rows.add("9a-b")
    if any(q in i.writ_quests for q in w.quests):   # a writ window, whatever else moved
        rows |= {"9a-a", "9a-e"}
    return rows or {"9a-a", "9a-e"}   # a writ that does not match its quest, with no measured item


def _unexplained(row_id: str, events: list, i: Ids) -> tuple[list[str], bool]:
    """Window lines for a row's note, and whether one of them is a Mixed window (the row is then unattributed)."""
    lines, mixed = [], False
    for rec, ev in events:
        if isinstance(ev, Mixed) and row_id in _mixed_rows(rec, i):
            lines.append(_window_line(rec, ev, i))
            mixed = True
        elif isinstance(ev, Other) and row_id == "9.7":
            w = window(rec, i)
            if w.favor > 0 and not w.merchant and LABEL not in w.items:
                lines.append(_window_line(rec, ev, i))
    return lines, mixed


def _join(xs) -> str:
    return ", ".join(str(x) for x in xs)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _ignored(counts: Counter, word: str) -> list[str]:
    """Evidence lines for records a hotfix cut off, one per hotfix id."""
    return [f"{_plural(n, word)} before hotfix {hid} ignored" for hid, n in sorted(counts.items())]


def _performance(ranks: set) -> str:
    known = sorted(r for r in ranks if r is not None)
    if None in ranks or not known:
        return "Performance Bonus (rank not read)"
    return "Performance Bonus (rank " + "/".join(str(r) for r in known) + ")"


def _base_rep(rep: int, rank: int) -> int | None:
    """The base reputation that Diplomat at this rank (+2% a rank) turns into rep, or None when it is not certain.
    A base fits when rep is its boosted value rounded down, half to even or up; an exact product also fits one more,
    since a float product (50 x 1.1 = 55.000000000000007) rounded up gives 56. One fit is the base; none or several
    give None (56 at rank 5 fits 50 and 51), so an unsure value is never taken."""
    if rank == 0:
        return rep
    pct = 100 + 2 * rank
    guess = rep * 100 // pct
    fits = []
    for b in range(max(guess - 2, 0), guess + 3):
        down, up = b * pct // 100, -(-b * pct // 100)
        if rep in {down, round(Fraction(b * pct, 100)), up} or (down == up and rep == up + 1):
            fits.append(b)
    return fits[0] if len(fits) == 1 else None


def _crate_favor(ctx: Context) -> Verdict:
    i, events = _events(ctx)
    b = ctx.build
    crates = ctx.tables.get("Crates", {})

    def stale(r: dict, cid: Any) -> str | None:
        """The id of a hotfix touching the crate's Favor that the record predates, or None."""
        path = f"Crates.{cid}.favor"
        return ctx.hotfixes.latest_id(path) if ctx.stale(r, path) else None

    # A hotfix touching a crate's Favor voids the fills of that crate before it (they may have given another sealed
    # crate). Turn-ins are kept: a sealed crate gives its own Favor, and its group comes from the kept fills.
    learned: dict[int, list[tuple]] = {}
    cut: dict[int, str] = {}           # sealed -> id of the hotfix that cut off its first cut-off fill
    refilled: set[int] = set()         # touched crates filled since the latest hotfix touching them
    fills_ignored: Counter = Counter()
    for r, ev in events:
        if isinstance(ev, Fill):
            c = crates.get(ev.crate) or {}
            g = (c.get("tier"), c.get("quality"))
            hid = stale(r, ev.crate)
            if hid is not None:
                fills_ignored[hid] += 1
                cut.setdefault(ev.sealed, hid)
                continue
            if ctx.since(f"Crates.{ev.crate}.favor") is not None:
                refilled.add(ev.crate)
            if g not in learned.setdefault(ev.sealed, []):
                learned[ev.sealed].append(g)
    turnins = []
    sealed_ignored: Counter = Counter()   # hotfix id -> turn-ins of sealed crates seen only in cut-off fills
    for r, ev in events:
        if not isinstance(ev, TurnIn):
            continue
        if ev.sealed not in learned and ev.sealed in cut:
            # a sealed crate whose only fills a hotfix cut off: it was filled, but its group is not known
            sealed_ignored[cut[ev.sealed]] += 1
            continue
        turnins.append((r, ev))
    evidence = (_ignored(fills_ignored, "fill")
                + [f"{_plural(n, 'turn-in')} of sealed crates filled before hotfix {hid} ignored"
                   for hid, n in sorted(sealed_ignored.items())])
    findings = [f"sealed {ev.sealed} turned in for {ev.favor} Favor (t={r['t']})" for r, ev in turnins
                if ev.sealed in BLUE_SEALED or ev.sealed not in learned]
    lines, mixed = _unexplained("9.7", events, i)
    statuses: list[str] = ["unattributed"] if mixed else []
    notes: list[str] = []
    edits: list = []
    conflicts = sorted(s for s, gs in learned.items() if len(gs) > 1)
    if conflicts:
        for s in conflicts:
            groups = " and ".join(f"{t} {q}" for t, q in learned[s])
            notes.append(f"sealed {item(s)} filled from crates of {groups}; check in game")
        return Verdict("needs you", "; ".join(notes + lines), findings=findings, evidence=evidence)
    samples: dict[tuple, list[TurnIn]] = {}
    for _, ev in turnins:
        if ev.sealed not in learned:
            statuses.append("unattributed")
            text = f"sealed {item(ev.sealed)} was never seen being filled"
            if text not in notes:
                notes.append(text)
        else:
            samples.setdefault(learned[ev.sealed][0], []).append(ev)
    bases: dict[tuple, int] = {}
    for g, evs in samples.items():
        vals = [e.favor for e in evs]
        prefix = f"{g[0]} {g[1]}: " if len(samples) > 1 else ""
        count = Counter(vals)
        base = next((v for v in sorted(count) if count[v] >= 2 and all(x in (v, 2 * v) for x in vals)), None)
        group_crates = sorted(cid for cid, c in crates.items()
                              if isinstance(c, dict) and (c.get("tier"), c.get("quality")) == g)
        m = min(vals)
        ranks = {e.performance for e in evs}
        # Every value is base or 2 x base here: the risk is that each turn-in at base was itself doubled. A turn-in
        # at 2 x base proves the base, since a turn-in is doubled at most once.
        if base is not None and ranks != {0} and count[base] < DOUBLED_AGREE and not count[2 * base]:
            statuses.append("open")
            half = f", or 2 at {base // 2}" if base % 2 == 0 else ""
            notes.append(f"{prefix}{_plural(len(vals), 'turn-in')} ({_join(vals)}): {_performance(ranks)} may have "
                         f"doubled them; need {DOUBLED_AGREE} that agree{half}")
        elif base is not None:
            bases[g] = base
            n = count[base]
            sealed = "/".join(str(s) for s in sorted({e.sealed for e in evs}))
            for cid in group_crates:
                hid = ctx.hotfixes.latest_id(f"Crates.{cid}.favor")
                if hid is not None and cid not in refilled:
                    # the hotfix changed what this crate gives: it measures only once filled again since then
                    evidence.append(f"Crates.{cid}.favor not written: not filled since hotfix {hid}")
                    continue
                edits.append(Measured(f"Crates.{cid}.favor", base,
                                      f"measured in game {b}: {n} turn-ins of sealed {sealed} agree ({base} Favor)"))
            statuses.append("pass")
            notes.append(f"{prefix}{base} Favor ({_plural(len(vals), 'turn-in')})")
        elif all(x in (m, 2 * m) for x in vals):
            statuses.append("open")
            notes.append(f"{prefix}{_plural(len(vals), 'turn-in')} ({_join(vals)}): need 2 that agree")
        else:
            statuses.append("needs you")
            ids_ = "/".join(str(c) for c in group_crates) or "?"
            notes.append(f"{prefix}turn-ins disagree ({_join(vals)}); check in game, then edit Data/Overrides.lua "
                         f'["Crates.{ids_}.favor"] value')
    ratios = [ev.money // bases[learned[ev.sealed][0]] for _, ev in turnins
              if ev.sealed in learned and learned[ev.sealed][0] in bases
              and ev.favor == bases[learned[ev.sealed][0]] and ev.money > 0
              and ev.money % bases[learned[ev.sealed][0]] == 0]
    if len(set(ratios)) > 1:
        statuses.append("needs you")
        notes.append(f"silver per Favor disagrees ({_join(ratios)}); check in game, then edit "
                     "tools/hand_data.json rewards.silver.perFavor")
    elif len(ratios) >= 2:
        r = ratios[0]
        edits.append(Measured("Rewards.silver.perFavor", r,
                              f"measured in game {b}: {len(ratios)} turn-ins at {r} copper per Favor"))
        notes.append(f"{r} copper per Favor")
    elif ratios:
        notes.append(f"1 turn-in at {ratios[0]} copper per Favor: need 2 that agree")
    if not statuses:
        notes.insert(0, "no sealed crate turned in yet")
    return Verdict(combine(statuses) if statuses else "open", "; ".join(notes + lines), edits=edits,
                   findings=findings, evidence=evidence)


def _writ_pouches(ctx: Context, events: list) -> tuple[dict[str, dict[int, int]], list[str]]:
    """Per tier, the pouch IDs writ turn-ins gave (pouch -> first writ), and the writs with no tier."""
    writs = ctx.tables.get("Writs", {})
    per_tier: dict[str, dict[int, int]] = {}
    untiered: list[str] = []
    for _, ev in events:
        if isinstance(ev, Writ) and ev.pouch is not None:
            tier = (writs.get(ev.writ) or {}).get("tier")
            if tier in TIERS:
                per_tier.setdefault(tier, {}).setdefault(ev.pouch, ev.writ)
            else:
                text = f"writ {item(ev.writ)} has no tier in Data/Writs.lua"
                if text not in untiered:
                    untiered.append(text)
    return per_tier, untiered


def _pouch_ids(ctx: Context) -> Verdict:
    i, events = _events(ctx)
    b = ctx.build
    per_tier, untiered = _writ_pouches(ctx, events)
    lines, mixed = _unexplained("9a-a", events, i)
    statuses: list[str] = ["unattributed"] * bool(untiered or mixed)
    notes, edits, evidence, findings = list(untiered), [], [], []
    for r, ev in events:
        if not isinstance(ev, Writ):
            continue
        if ev.pouch is not None:
            evidence.append(f"{r['t']}: writ {ev.writ} gave pouch {ev.pouch}, {ev.rep} rep")
            continue
        evidence.append(f"{r['t']}: writ {ev.writ} gave no pouch, {ev.money} copper, {ev.rep} rep")
        findings.append(f"writ {ev.writ} paid {ev.money} copper without a pouch (t={r['t']}): the pouch data may be "
                        "obsolete, or the pouch was opened in the same window; check in game")
    if findings:
        statuses.append("needs you")
        notes.append(f"{_plural(len(findings), 'writ')} paid money without a pouch (see Findings)")
    for tier in TIERS:
        if tier not in per_tier:
            continue
        pouches = per_tier[tier]
        if len(pouches) > 1:
            statuses.append("needs you")
            notes.append(f"{tier} writs gave pouches {_join(item(p) for p in sorted(pouches))}; check in game, then edit "
                         f"tools/hand_data.json rewards.{tier}.pouchItem")
            continue
        (pouch, writ), = pouches.items()
        statuses.append("pass")
        notes.append(f"{tier} pouch {item(pouch)}")
        edits.append(Measured(f"Rewards.{tier}.pouchItem", pouch, f"measured in game {b}: writ {writ} gave pouch {pouch}"))
    if not statuses:
        notes.insert(0, "no writ turned in yet")
    return Verdict(combine(statuses) if statuses else "open", "; ".join(notes + lines), edits=edits,
                   evidence=evidence, findings=findings)


def _pouch_value(ctx: Context) -> Verdict:
    i, events = _events(ctx)
    b = ctx.build
    per_tier, _ = _writ_pouches(ctx, events)
    tiers_of: dict[int, set[str]] = {}
    for tier, pouches in per_tier.items():
        if len(pouches) == 1:   # a tier whose writs gave two pouch IDs maps neither (row 9a-a needs you)
            tiers_of.setdefault(next(iter(pouches)), set()).add(tier)
    for tier in TIERS:
        if tier in per_tier:   # this run's writ observations decide the tier, not hand data
            continue
        path = f"Rewards.{tier}.pouchItem"
        p = current(ctx, path)
        if ctx.label(path) == "C" and _int(p):
            tiers_of.setdefault(p, set()).add(tier)
    lines, mixed = _unexplained("9.11", events, i)
    statuses: list[str] = ["unattributed"] if mixed else []
    notes, edits = [], []
    openings: dict[str, list[int]] = {}
    ignored: Counter = Counter()   # hotfix id -> openings before it
    for r, ev in events:
        if not isinstance(ev, Pouch):
            continue
        tiers = tiers_of.get(ev.item, set())
        if len(tiers) == 1:
            path = f"Rewards.{next(iter(tiers))}.pouchCopper"
            if ctx.stale(r, path):
                ignored[ctx.hotfixes.latest_id(path)] += 1
                continue
        if len(tiers) != 1:
            statuses.append("unattributed")
            text = (f"pouch {item(ev.item)} has no tier: turn in a writ that gives it (row 9a-a)" if not tiers
                    else f"pouch {item(ev.item)} is given by writs of several tiers ({_join(sorted(tiers))})")
            if text not in notes:
                notes.append(text)
            continue
        openings.setdefault(next(iter(tiers)), []).append(ev.money)
    for tier in TIERS:
        vals = openings.get(tier)
        if not vals:
            continue
        n = len(vals)
        if n == 1:
            statuses.append("open")
            notes.append(f"{tier}: 1 opening ({vals[0]}): need 2 or more")
            continue
        lo, hi = min(vals), max(vals)
        if lo == hi:
            v, conf, reason = lo, "C", f"measured in game {b}: {n} openings, all {lo}"
        else:
            v, conf = round(sum(vals) / n), "L"
            reason = f"measured in game {b}: mean of {n} openings, range {lo}-{hi}"
        statuses.append("pass")
        notes.append(f"{tier}: {v} copper ({n} openings)")
        edits.append(Measured(f"Rewards.{tier}.pouchCopper", v, reason, conf))
    if not statuses:
        notes.insert(0, "no Coin Pouch opened yet")
    return Verdict(combine(statuses) if statuses else "open", "; ".join(notes + lines), edits=edits,
                   evidence=_ignored(ignored, "opening"))


_MIN_STANDING = "M1 follow-up: receipt minStanding (buying above Friendly cannot prove the minimum)"


def _receipt(ctx: Context) -> Verdict:
    i, events = _events(ctx)
    b = ctx.build
    lines, mixed = _unexplained("9a-b", events, i)
    statuses: list[str] = ["unattributed"] if mixed else []
    notes, edits, evidence = [], [], []
    costs: list[int] = []
    reps: list[int] = []
    boosted = False
    for r, ev in events:
        t = r["t"]
        if isinstance(ev, ReceiptBuy):
            at = REACTIONS.get(ev.reaction, "an unknown standing") if ev.reaction is not None else "an unknown standing"
            evidence.append(f"{t}: {ev.qty} for {-ev.favor} Favor, bought at {at}")
            if ev.favor % ev.qty != 0:
                statuses.append("unattributed")
                notes.append(f"{t}: {ev.qty} receipts for {-ev.favor} Favor is no whole price")
            else:
                costs.append(-ev.favor // ev.qty)
        elif isinstance(ev, ReceiptUse):
            evidence.append(f"{t}: receipt used on an empty crate")
        elif isinstance(ev, Container):
            rank = ev.diplomat_rank
            if rank is not None:
                base = _base_rep(ev.rep, rank)
                evidence.append(f"{t}: container turned in, {ev.rep} rep at Diplomat rank {rank}"
                                + (f" (base {base})" if rank and base is not None else ""))
                if base is None:
                    statuses.append("unattributed")
                    notes.append(f"container rep {ev.rep} fits no single base at Diplomat rank {rank}")
                else:
                    reps.append(base)
                    boosted = boosted or rank > 0
            elif ev.diplomat:
                evidence.append(f"{t}: container turned in, {ev.rep} rep, Diplomat known (rank not read)")
                statuses.append("unattributed")
                text = "container rep: Diplomat adds a bonus whose rank was not read"
                if text not in notes:
                    notes.append(text)
            else:
                evidence.append(f"{t}: container turned in, {ev.rep} rep")
                reps.append(ev.rep)
    if len(set(costs)) > 1:
        statuses.append("needs you")
        notes.append(f"receipt costs disagree ({_join(sorted(set(costs)))}); check in game, then edit "
                     'Data/Overrides.lua ["Rewards.receipt.favor"] value')
    elif costs:
        c = costs[0]
        statuses.append("pass")
        notes.append(f"receipt {c} Favor")
        edits += [Measured("Rewards.receipt.favor", c, f"measured in game {b}: {_plural(len(costs), 'purchase')} "
                                                       f"at {c} Favor"),
                  Measured("Rewards.receipt.item", RECEIPT, f"measured in game {b}: bought item {RECEIPT}")]
    if len(set(reps)) > 1:
        statuses.append("needs you")
        notes.append(f"receipt rep disagrees ({_join(sorted(set(reps)))}); check in game, then edit "
                     'Data/Overrides.lua ["Rewards.receipt.rep"] value')
    elif reps:
        statuses.append("pass")
        notes.append(f"container +{reps[0]} rep" + (" (Diplomat removed)" if boosted else ""))
        edits.append(Measured("Rewards.receipt.rep", reps[0],
                              f"measured in game {b}: {_plural(len(reps), 'container')} gave {reps[0]} rep"
                              + (" after removing Diplomat" if boosted else "")))
    if not statuses:
        notes.insert(0, "no receipt bought or container turned in yet")
    return Verdict(combine(statuses) if statuses else "open", "; ".join(notes + lines), edits=edits,
                   evidence=evidence, carried=[_MIN_STANDING])


class _Rep:
    """Rep samples of one value with Diplomat removed as in `_receipt`: bases, and why a sample was not taken."""

    def __init__(self, what: str):
        self.what = what
        self.bases: list[int] = []
        self.boosted = False
        self.notes: list[str] = []

    def add(self, rep: int, diplomat: bool, rank: int | None, name: str) -> str:
        """Take one sample; returns its evidence text after the raw rep."""
        if rank is not None:
            base = _base_rep(rep, rank)
            if base is None:
                self._note(f"{name} rep {rep} fits no single base at Diplomat rank {rank}")
                return f" at Diplomat rank {rank} (no single base)"
            self.bases.append(base)
            self.boosted = self.boosted or rank > 0
            return f" at Diplomat rank {rank} (base {base})" if rank else ""
        if diplomat:
            self._note(f"{self.what} rep: Diplomat adds a bonus whose rank was not read")
            return ", Diplomat known (rank not read)"
        self.bases.append(rep)
        return ""

    def _note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def reason(self) -> str:
        return " after removing Diplomat" if self.boosted else ""


def _writ_rep(ctx: Context) -> Verdict:
    i, events = _events(ctx)
    b = ctx.build
    writs = ctx.tables.get("Writs", {})
    rep_paths = [f"Rewards.{t}.rep" for t in TIERS]

    def cut_by(r: dict) -> str | None:
        """The id of the latest hotfix touching writ rep, when the record predates one for every tier; else None."""
        if all(ctx.stale(r, p) for p in rep_paths):
            return ctx.hotfixes.latest_id(max(rep_paths, key=ctx.since))
        return None

    ignored: Counter = Counter()
    windows_ignored: Counter = Counter()
    kept = []
    for r, ev in events:   # a Mixed window that cannot measure any tier is not worth a line
        hid = cut_by(r) if isinstance(ev, Mixed) and "9a-e" in _mixed_rows(r, i) else None
        if hid is not None:
            windows_ignored[hid] += 1
        else:
            kept.append((r, ev))
    lines, mixed = _unexplained("9a-e", kept, i)
    statuses: list[str] = ["unattributed"] if mixed else []
    notes: list[str] = []
    edits: list = []
    evidence: list[str] = []
    per_tier: dict[str, _Rep] = {}
    counts: Counter = Counter()
    for r, ev in events:
        if not isinstance(ev, Writ):
            continue
        tier = (writs.get(ev.writ) or {}).get("tier")
        if tier not in TIERS:
            hid = cut_by(r)
            if hid is not None:
                ignored[hid] += 1
                continue
            statuses.append("unattributed")
            text = f"writ {item(ev.writ)} has no tier in Data/Writs.lua"
            if text not in notes:
                notes.append(text)
            continue
        path = f"Rewards.{tier}.rep"
        if ctx.stale(r, path):
            ignored[ctx.hotfixes.latest_id(path)] += 1
            continue
        s = per_tier.setdefault(tier, _Rep("writ"))
        counts[tier] += 1
        evidence.append(f"{r['t']}: writ {ev.writ} ({tier}) gave {ev.rep} rep"
                        + s.add(ev.rep, ev.diplomat, ev.diplomat_rank, f"writ {ev.writ}"))
    for tier in TIERS:
        s = per_tier.get(tier)
        if s is None:
            continue
        if s.notes:
            statuses.append("unattributed")
            notes += s.notes
        bases = sorted(set(s.bases))
        if len(bases) > 1:
            statuses.append("needs you")
            notes.append(f"{tier} writs gave {_join(bases)} rep; check in game, then edit Data/Overrides.lua "
                         f'["Rewards.{tier}.rep"] value')
        elif bases:
            base = bases[0]
            statuses.append("pass")
            notes.append(f"{tier} {base} rep" + (" (Diplomat removed)" if s.boosted else ""))
            edits.append(Measured(f"Rewards.{tier}.rep", base, f"measured in game {b}: "
                                  f"{_plural(len(s.bases), 'writ')} gave {base} rep{s.reason()}"))
    if not statuses:
        notes.insert(0, "no writ turned in yet")
    return Verdict(combine(statuses) if statuses else "open", "; ".join(notes + lines), edits=edits,
                   evidence=_ignored(ignored, "writ") + _ignored(windows_ignored, "mixed window") + evidence)


def _untitled_one_time(ctx: Context, r: dict, ev: QuestReward) -> str | None:
    """The title of the one-time quest whose data rep and Favor an untitled quest turn-in gave, or None."""
    for title, key in ONE_TIME.items():
        rep, favor = current(ctx, f"Rewards.{key}.rep"), current(ctx, f"Rewards.{key}.favor")
        if rep is None or favor is None or ctx.stale(r, f"Rewards.{key}.rep") or ev.favor != favor:
            continue
        if ev.diplomat_rank is not None:
            base = _base_rep(ev.rep, ev.diplomat_rank)
        else:
            base = None if ev.diplomat else ev.rep
        if base == rep:
            return title
    return None


def _one_time(ctx: Context) -> Verdict:
    i, events = _events(ctx)
    b = ctx.build
    statuses: list[str] = []
    notes: list[str] = []
    edits: list = []
    evidence: list[str] = []
    lines: list[str] = []
    ignored: Counter = Counter()
    reps: dict[str, _Rep] = {}
    favors: dict[str, list[int]] = {}
    quests: dict[str, set[int]] = {}
    for r, ev in events:
        if not isinstance(ev, QuestReward):
            # a one-time quest in a window that mixes it with something else: cannot be measured
            w = window(r, i)
            if any(w.titles.get(q) in ONE_TIME for q in w.quests):
                statuses.append("unattributed")
                lines.append(_window_line(r, ev, i))
            continue
        key = ONE_TIME.get(ev.title or "")
        guess = _untitled_one_time(ctx, r, ev) if key is None and ev.title is None else None
        if guess is not None:
            # an older helper recorded no title: the quest cannot be redone, so ask instead of ignoring it
            statuses.append("unattributed")
            notes.append(f"quest {ev.quest} (title not recorded) gave {ev.rep} rep, {ev.favor} Favor, as {guess} "
                         f"should; if it was {guess}, check in game, then edit Data/Overrides.lua")
            evidence.append(f"{r['t']}: quest {ev.quest} (title not recorded) gave {ev.rep} rep, {ev.favor} Favor: "
                            f"the values of {guess}")
            continue
        if key is None:
            evidence.append(f"{r['t']}: quest {ev.quest} {ev.title or '(title unknown)'} gave {ev.rep} rep, "
                            f"{ev.favor} Favor: not a one-time quest of this row")
            continue
        rep_path, favor_path = f"Rewards.{key}.rep", f"Rewards.{key}.favor"
        stale = [p for p in (rep_path, favor_path) if ctx.stale(r, p)]
        if len(stale) == 2:   # counted only when nothing of the turn-in is used
            ignored[ctx.hotfixes.latest_id(rep_path)] += 1
            continue
        quests.setdefault(key, set()).add(ev.quest)
        extra = ""
        if rep_path not in stale:
            extra = reps.setdefault(key, _Rep(ev.title or key)).add(ev.rep, ev.diplomat, ev.diplomat_rank, ev.title)
        if favor_path not in stale and ev.favor > 0:
            favors.setdefault(key, []).append(ev.favor)
        void = "".join(f" ({p.rsplit('.', 1)[1]} before hotfix {ctx.hotfixes.latest_id(p)} ignored)" for p in stale)
        evidence.append(f"{r['t']}: quest {ev.quest} {ev.title} gave {ev.rep} rep{extra}, {ev.favor} Favor{void}")
    for title, key in ONE_TIME.items():
        if key not in quests:
            continue
        qs = sorted(quests[key])
        head = f"{title} (quest {_join(qs)})"
        why = f"measured in game {b}: {head}"
        parts: list[str] = []
        s = reps.get(key)
        if s is not None:
            if s.notes:
                statuses.append("unattributed")
                notes.extend(s.notes)
            bases = sorted(set(s.bases))
            if len(bases) > 1:
                statuses.append("needs you")
                notes.append(f"{title} rep disagrees ({_join(bases)}); check in game, then edit Data/Overrides.lua "
                             f'["Rewards.{key}.rep"] value')
            elif bases:
                statuses.append("pass")
                parts.append(f"{bases[0]} rep" + (" (Diplomat removed)" if s.boosted else ""))
                edits.append(Measured(f"Rewards.{key}.rep", bases[0], f"{why} gave {bases[0]} rep{s.reason()}"))
        fs = sorted(set(favors.get(key, [])))
        if len(fs) > 1:
            statuses.append("needs you")
            notes.append(f"{title} Favor disagrees ({_join(fs)}); check in game, then edit Data/Overrides.lua "
                         f'["Rewards.{key}.favor"] value')
        elif fs:
            statuses.append("pass")
            parts.append(f"{fs[0]} Favor")
            edits.append(Measured(f"Rewards.{key}.favor", fs[0], f"{why} gave {fs[0]} Favor"))
        if len(qs) > 1:
            statuses.append("needs you")
            notes.append(f"{title} was turned in as quests {_join(qs)}; check in game")
        elif current(ctx, f"Rewards.{key}.quest") is not None:
            edits.append(Measured(f"Rewards.{key}.quest", qs[0], f"measured in game {b}: {title} is quest {qs[0]}"))
        if parts:
            notes.append(f"{head}: " + ", ".join(parts))
    if not statuses:
        notes.insert(0, "no turn-in of either quest with its title recorded yet")
    return Verdict(combine(statuses) if statuses else "open", "; ".join(notes + lines), edits=edits,
                   evidence=_ignored(ignored, "quest turn-in") + evidence)


# -- 9.3 AH cut ----------------------------------------------------------------------------------------------

class _Sale:
    def __init__(self, name: str, buyout: int, cons: int, map_: int | None, sub: str | None, faction: str,
                 house: str):
        self.name, self.buyout, self.cons, self.map, self.sub = name, buyout, cons, map_, sub
        self.faction, self.house = faction, house
        self.status: str | None = None
        self.rate: float | None = None

    def matches(self, x: Any) -> bool:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(self.cons - self.buyout * x) < 1

    def whole(self) -> float | None:
        r = round(self.cons / self.buyout, 2)
        return r if self.matches(r) else None

    def where(self) -> str:
        return f"{'?' if self.map is None else self.map} / {self.sub or '?'}"


def _same(a: Any, b: Any) -> bool:
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) < 1e-9


def _rate(ctx: Context, sales: list[_Sale], house: str, disagree: str, note) -> float | None:
    """Rate one house's sales (Task 6 9.3 steps 3-4): the kept rate, or None. Sets each sale's status."""
    large = [s for s in sales if s.buyout >= 1000]
    small = [s for s in sales if s.buyout < 1000]
    rated = []
    for s in large:
        r = s.whole()
        if r is None:
            s.status = "needs you"
            note(f"cut not a whole percent: consignment {s.cons} of buyout {s.buyout}; check in game, then edit "
                 f"tools/hand_data.json fees.{house}.cut")
        else:
            s.rate = r
            rated.append(s)
    rates = sorted({s.rate for s in rated})
    rate = None
    if len(rates) > 1:
        for s in rated:
            s.status, s.rate = "needs you", None
        note(f"{disagree} ({_join(rates)}); check in game, then edit tools/hand_data.json fees.{house}.cut")
    elif rates:
        rate = rates[0]
        for s in rated:
            s.status = "pass"
    else:
        cur = current(ctx, f"Fees.{house}.cut")
        if any(s.matches(cur) for s in small):
            rate = cur
    for s in small:
        if rate is not None and s.matches(rate):
            s.status, s.rate = "pass", rate
        else:
            s.status = "unattributed"
            note("sell for 10s or more")
    return rate


def _row_final_key(ctx: Context, row_id: str, row_map: int, row_subzone: str) -> int | None:
    if not ah_groups(ctx, row_map, row_subzone):
        return row_map
    return final_key(ctx, row_id)


def _settled(ctx: Context, map_: int, sub: str | None) -> bool:
    """A listing's map is settled: its row 5a-5c keeps or rekeys to this map in the same run, or it is a
    non-NEUTRAL_AH ahZones key."""
    zones = ctx.hand["ahZones"]["data"]
    for row_id, row_map, row_subzone in NEUTRAL_AH:
        fk = _row_final_key(ctx, row_id, row_map, row_subzone)
        if map_ == row_map or (fk is not None and map_ == fk) or sub == row_subzone:
            return fk == map_ and (fk != row_map or str(row_map) in zones)
    return (sub not in {s for _, _, s in NEUTRAL_AH} and map_ not in {m for _, m, _ in NEUTRAL_AH}
            and str(map_) in zones)


def _ah_cut(ctx: Context) -> Verdict:
    b = ctx.build
    notes: list[str] = []
    evidence: list[str] = []
    statuses: list[str] = []
    sales: list[_Sale] = []

    def note(text: str) -> None:
        if text not in notes:
            notes.append(text)

    listings: list[dict] = []
    left: dict[str, int] = {}   # listing key -> units not yet sold
    seen_invoice = False
    for r in ctx.of("listing", "invoice"):   # (t, key) order: "earlier" is earlier in this list
        d = r["data"]
        if r["kind"] == "listing":
            qty = d.get("qty")
            left[r["key"]] = 1 if _int(d.get("buyout")) else (qty if _int(qty) and qty > 0 else 1)
            listings.append(r)
            continue
        if d.get("invoiceType") != "seller":
            continue
        seen_invoice = True
        name, buyout, cons = d.get("itemName"), d.get("buyout"), d.get("consignment")
        sender = d.get("sender") or "?"
        if not (isinstance(name, str) and _int(buyout) and _int(cons) and buyout > 0):
            statuses.append("unattributed")
            note(f"invoice {name} at {r['t']}: no item name, buyout or cut")
            continue
        count = d["count"] if _int(d.get("count")) else 1

        def same_price(ld: dict) -> bool:
            return ((_int(ld.get("unitPrice")) and buyout == ld["unitPrice"] * count)
                    or (_int(ld.get("buyout")) and buyout == ld["buyout"]))
        def units(ld: dict) -> int:
            return 1 if _int(ld.get("buyout")) else count
        cands = [x for x in listings if left[x["key"]] >= units(x["data"]) > 0 and x["data"].get("name") == name
                 and same_price(x["data"])]
        if not cands:
            evidence.append(f"sold {name} for {buyout}, cut {cons}, sender {sender}, at map ? / ?")
            statuses.append("unattributed")
            note(f"{name} sold for {buyout}: no matching listing")
            continue
        lst = cands[-1]
        ld = lst["data"]
        map_ = ld.get("map") if _int(ld.get("map")) else None
        sub = ld.get("subZone") if isinstance(ld.get("subZone"), str) and ld.get("subZone") else None
        evidence.append(f"sold {name} for {buyout}, cut {cons}, sender {sender}, at map "
                        f"{'?' if map_ is None else map_} / {sub or '?'}")
        if len({str(x["data"].get("map")) for x in cands}) > 1:
            # ambiguous: no listing is used up, so later sales of this name and price stay ambiguous too
            statuses.append("unattributed")
            note(f"{name} sold for {buyout}: listed at two maps")
            continue
        left[lst["key"]] -= units(ld)   # attributed to one map: used up even if the factions then differ
        faction = lst.get("faction")
        if faction not in _OTHER or r.get("faction") != faction:
            statuses.append("unattributed")
            note(f"{name} sold for {buyout}: invoice and listing factions differ")
            continue
        house = "Neutral" if is_neutral(ctx, map_, sub) else faction
        sales.append(_Sale(name, buyout, cons, map_, sub, faction, house))
    if not seen_invoice:
        return Verdict("open", "no AH sale mailed yet")

    # pass 1: faction sales give each faction's candidate rate
    cand: dict[str, float | None] = {}
    for f in sorted(_OTHER):
        fs = [s for s in sales if s.house == f]
        if fs:
            cand[f] = _rate(ctx, fs, f, f"{f} AH sales disagree", note)

    # pass 2: neutral sales, each against its listing faction's candidate
    pool = []
    for s in (s for s in sales if s.house == "Neutral"):
        rf = cand.get(s.faction)
        if rf is None:
            s.status = "unattributed"
            note(f"sell one item at the {s.faction} AH too: a neutral house is only told apart from a measured "
                 "faction cut")
        elif s.matches(rf):
            s.status = "needs you"
            note(f"sale at map {s.where()} took the {s.faction} cut {rf}: not a neutral house?; check in game, "
                 "then edit tools/hand_data.json ahZones")
        else:
            pool.append(s)
    rn = _rate(ctx, pool, "Neutral", "neutral AH sales disagree", note) if pool else None
    summary: list[str] = []
    edits: list = []
    house_edits: dict[str, Measured] = {}
    if rn is not None:
        rated_n = [s for s in pool if s.status == "pass"]
        summary.append(f"Neutral cut {rn} ({_plural(len(rated_n), 'sale')})")
        edits.append(Measured("Fees.Neutral.cut", rn, f"measured in game {b}: {len(rated_n)} sales at neutral houses"))
        for s in rated_n:
            if s.map is not None and _settled(ctx, s.map, s.sub):
                path = f"AHZones.{s.map}.house"
                if path not in house_edits:
                    house_edits[path] = Measured(path, "Neutral", f"measured in game {b}: sale at map {s.map} took "
                                                                  f"{rn}, the {s.faction} AH took {cand[s.faction]}")
            else:
                note(f"no house edit for the sale at map {s.where()}: its AH location is not settled (rows 5a-5c); "
                     "check in game, then edit tools/hand_data.json ahZones")

    # neutral check: a faction candidate equal to the Neutral cut is dropped
    n_cut = rn if rn is not None else current(ctx, "Fees.Neutral.cut")
    faction_edits = []
    for f, rf in cand.items():
        if rf is None:
            continue
        rated = [s for s in sales if s.house == f and s.status == "pass"]
        if _same(rf, n_cut):
            for s in rated:
                s.status = "needs you"
            note(f"sales at the {f} AH show the Neutral cut {rf}: an unknown neutral house?; check in game, then "
                 "edit tools/hand_data.json ahZones")
            continue
        summary.insert(len(faction_edits), f"{f} cut {rf} ({_plural(len(rated), 'sale')})")
        faction_edits.append(Measured(f"Fees.{f}.cut", rf, f"measured in game {b}: {len(rated)} sales at the {f} AH"))
    edits = faction_edits + edits + list(house_edits.values())
    statuses += [s.status or "unattributed" for s in sales]
    carried = [f"M1 follow-up: {_OTHER[f]} AH cut (one character)" for f in sorted({s.faction for s in sales})]
    return Verdict(combine(statuses), "; ".join(summary + notes), edits=edits, evidence=evidence, carried=carried)


def _signoff(ctx: Context) -> Verdict:
    return Verdict("open", "set by finish")


# -- rows ----------------------------------------------------------------------------------------------------

_PASSIVE = Action("passive")
_AH_TEXT = "Open the AH there (the probe runs by itself); list one item there for row 9.3"

ROWS: tuple[Row, ...] = (
    Row("1", "Load", "/reload with the helper loaded; errors are captured", "A", _PASSIVE, _load),
    Row("2", "Version", "Press Run", "A", Action("slash", args="version"), _version),
    Row("3", "Ore names", "Press Run (press it again after /reload if the names were still loading)", "B",
        Action("slash", args="probe"), _ore_names),
    Row("4", "Ore fill", f"Hold 20 each of {item(11370)} and {item(11099)}, open the fill of {item(ORE_CRATE)}, "
                         "click what filled it", "B",
        Action("answer", questions=(Question(str(ORE_CRATE), item(ORE_CRATE), (
            Choice("only-11370", f"Only {item(11370)} fills it"), Choice("both", f"{item(11099)} fills it too"),
            Choice("only-11099", f"Only {item(11099)} fills it"))),)), _ore_fill),
    Row("5a", "Booty Bay AH", _AH_TEXT, "C", _PASSIVE, _ah_judge(*NEUTRAL_AH[0])),
    Row("5b", "Gadgetzan AH", _AH_TEXT, "C", _PASSIVE, _ah_judge(*NEUTRAL_AH[1])),
    Row("5c", "Everlook AH", _AH_TEXT, "C", _PASSIVE, _ah_judge(*NEUTRAL_AH[2])),
    Row("6", "Faction writs", "Try to accept each writ on this character's faction, click the result", "C",
        Action("answer", questions=tuple(
            Question(str(w), item(w), (Choice("can", "Can accept"), Choice("cannot", "Cannot accept")))
            for w in FACTION_WRITS)), _writs),
    Row("7", "Recipes", "Open each profession window", "D", _PASSIVE, _recipes),
    Row("8", "Leaded Vial", f"Open a vendor that sells {item(3372)}", "D", _PASSIVE, _vial),
    Row("9.3", "AH cut", "List one item for 10s or more at your faction's AH and at each neutral house you reach; "
                         "open the mailbox when they sell", "E", _PASSIVE, _ah_cut),
    Row("9.7", "Crate Favor", "Fill crates and turn them in, one at a time, at least 3 seconds apart; two of each "
                              "tier and colour", "E", _PASSIVE, _crate_favor),
    Row("9.11", "Coin Pouch value", f"Open Coin Pouches ({', '.join(item(p) for p in POUCHES)}) one at a time, at "
                                    "least 3 seconds apart (two or more per tier)", "E", _PASSIVE, _pouch_value),
    Row("9a-a", "Pouch IDs", "Turn in writs (each gives a pouch), one at a time, at least 3 seconds apart", "E",
        _PASSIVE, _pouch_ids),
    Row("9a-b", "Receipt", f"Buy {item(RECEIPT)}, use it on an empty {item(EMPTY_CRATE)} (any empty crate works), "
                           f"turn in {item(CONTAINER)}; at least 3 seconds between steps", "E", _PASSIVE, _receipt),
    Row("9a-c", "First crate", "Not possible on this character", "E", _PASSIVE, _first_crate),
    Row("9a-d", "Names", "Press Read", "E",
        Action("read", reads=(("currency", FAVOR), ("faction", 2586), ("faction", 2587))), _names),
    Row("9a-e", "Writ rep", "Turn in writs of each tier you can, one at a time, at least 3 seconds apart", "E",
        _PASSIVE, _writ_rep),
    Row("9a-f", "One-time quests", "Turn in the one-time quests You're Hired! and Special Deliveries when you reach "
                                   "them, at least 3 seconds apart from anything else", "E", _PASSIVE, _one_time),
    Row("10", "Sign-off", "Review git diff, then commit", "F", _PASSIVE, _signoff),
)


def watch(ctx: Context) -> dict[str, list[int]]:
    """The ids the helper watches (the `watch` of the Checklist.lua schema)."""
    writs = ctx.tables.get("Writs", {})
    rewards = ctx.tables.get("Rewards", {})
    items = set(ctx.tables.get("Crates", {})) | set(SEALED) | set(POUCHES) | {RECEIPT, CONTAINER, LABEL}
    items |= {v["pouchItem"] for v in rewards.values() if isinstance(v, dict) and _int(v.get("pouchItem"))}
    items |= set(writs) | set(FACTION_WRITS)
    items |= {w["item"] for w in writs.values() if isinstance(w, dict) and _int(w.get("item"))}
    return {"items": sorted(items), "currencies": [FAVOR], "factions": [2586, 2587], "spells": [DIPLOMAT, PERFORMANCE],
            "writs": sorted(FACTION_WRITS)}


def finish(ctx: Context, verdicts: dict[str, Verdict]) -> None:
    """After every edit is applied: the 5a-5c house notes and the row 10 sign-off."""
    house_edits = {e.path for e in (verdicts["9.3"].edits if "9.3" in verdicts else ())
                   if isinstance(e, Measured)}
    for row_id, _, _ in NEUTRAL_AH:
        v = verdicts.get(row_id)
        if v is None or v.status not in ("pass", "differs"):
            continue
        map_ = final_key(ctx, row_id)
        if map_ is None:
            continue
        key = str(map_)
        if ctx.label(f"AHZones.{key}.house") == "C" or f"AHZones.{key}.house" in house_edits:
            continue
        _with_note(v, _HOUSE_NOTE)
    ore = verdicts.get("4")
    if ore is not None and f"Crates.{ORE_CRATE}.options: ingest set" in ore.note:   # an Editor conflict
        _with_note(ore, _ORE_REDO)
    excluded = ("6", "9a-c", "9a-f", "10")   # 9a-f: depends on the character's progress
    status = {r.id: (verdicts[r.id].status if r.id in verdicts else "open") for r in ROWS if r.id != "10"}
    k = sum(1 for i, s in status.items() if i not in excluded and s == "needs you")
    n = sum(1 for i, s in status.items() if i not in excluded and s not in ("pass", "differs", "needs you"))
    if all(s != "needs you" for s in status.values()) and \
            all(s in ("pass", "differs") for i, s in status.items() if i not in excluded):
        verdicts["10"] = Verdict("pass", "review git diff, then commit")
    else:
        note = f"{n} open, {k} need you; review git diff, then commit"
        if status.get("6") == "needs you":   # row 6 is not counted in k, but it still blocks the sign-off
            note += "; row 6 needs you"
        verdicts["10"] = Verdict("open", note)

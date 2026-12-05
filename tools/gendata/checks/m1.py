"""M1 checklist rows (docs/checklists/m1.md) and their judges (spec section 5.5).

Judges report what the game showed as `Measured` / `HandValue` edits and return a `Verdict`; the `Editor` decides
whether an edit is a correction. A judge's edits and notes depend only on the records and on data ingest never
writes, so a second run over the same records emits the same edits.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from gendata.ingest.context import Context
from gendata.ingest.edits import DELETE, HandValue, Measured, current
from gendata.ingest.evidence import fn_fields, record_order
from gendata.ingest.model import Action, Choice, Question, Row, Verdict, as_list
from gendata.model import GenError

ORE_CRATE = 248697
M0_P09 = {"11370": "Dark Iron Ore", "11099": "Dark Iron Ore",
          "tip248697": "Waylaid Crate: Artisan Ore / Requires Level 35"}
NEUTRAL_AH = (("5a", 1434, "Booty Bay"), ("5b", 1446, "Gadgetzan"), ("5c", 1452, "Everlook"))
FACTION_WRITS = (264136, 264139, 264156, 264159)
SEALED = range(248765, 248780)
POUCHES = (284584, 284585, 284586)
RECEIPT, CONTAINER, LABEL = 262902, 262917, 280179
FAVOR = 3402
FACTION_IDS = {"Alliance": 2586, "Horde": 2587}
FACTION_NAMES = {2586: "Azeroth Commerce Authority", 2587: "Durotar Supply and Logistics"}
DIPLOMAT = 1225485
REACTIONS = {4: "Neutral", 5: "Friendly", 6: "Honored", 7: "Revered", 8: "Exalted"}

MD_PARENTS = {"9": ("9.3", "9.7", "9.11")}

_OTHER = {"Alliance": "Horde", "Horde": "Alliance"}
_HOUSE_NOTE = "house unconfirmed until a sale here shows the Neutral cut (row 9.3)"
_ORE_EDIT = 'Data/Overrides.lua ["Crates.248697.options"]'


def _latest(recs: list[dict]) -> dict | None:
    return max(recs, key=record_order) if recs else None


def _with_note(v: Verdict, text: str) -> None:
    if text in v.note:
        return
    v.note = f"{v.note}; {text}" if v.note else text


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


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

def _load(ctx: Context) -> Verdict:
    latest = _latest(ctx.all("session"))
    if latest is None:
        return Verdict("open", "no session recorded yet")
    data = latest["data"]
    errors = []
    for r in ctx.all("error"):
        if r["session"] != latest["session"]:
            continue
        text = (str(r["data"].get("msg") or "") + "\n" + str(r["data"].get("stack") or "")).replace("\\", "/")
        if "AddOns/Forevernomics/" in text:
            errors.append(r)
    evidence = [f"helper loaded first: {'yes' if data.get('firstLoaded') else 'no'}"]
    if data.get("fnLoaded") and not errors:
        return Verdict("pass", "no Forevernomics error since load", evidence=evidence)
    if errors:
        first = (str(errors[0]["data"].get("msg") or "").splitlines() or [""])[0]
        note = f"{len(errors)} Forevernomics error(s) since load: {first}"
    else:
        note = "Forevernomics did not load"
    if not data.get("fnLoaded") and errors:
        note = "Forevernomics did not load; " + note
    return Verdict("needs you", note, evidence=evidence)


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
    if c == ctx.build and d == ctx.build:
        return Verdict("pass", f"client {c}, data tables {d}")
    return Verdict("needs you", f"client {c or '?'}, data tables {d or '?'}: rebuild the data for the client build")


def _ore_names(ctx: Context) -> Verdict:
    resolved: list[tuple[dict, str, dict]] = []
    skipped = 0
    for r in ctx.all("probe"):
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
    choices = sorted({str(r["data"].get("choice")) for r in recs})
    if len(choices) > 1:
        return Verdict("needs you", f"answers disagree ({', '.join(choices)}); check in game, then edit {_ORE_EDIT} value")
    path = f"Crates.{ORE_CRATE}.options"
    if path not in ctx.overrides:
        return Verdict("needs you", f"no override {path}; edit {_ORE_EDIT} value")
    cur = as_list(ctx.overrides[path].value)
    base = [o for o in cur if o["item"] != 11099]
    b = ctx.build
    choice = choices[0]
    if choice == "only-11370":
        return Verdict("pass", "only 11370 fills the bundle",
                       edits=[Measured(path, base, f"confirmed in game {b}: only 11370 fills the bundle")])
    if choice == "both":
        return Verdict("pass", "11370 and 11099 both fill the bundle",
                       edits=[Measured(path, base + [{"item": 11099, "qty": 20}],
                                       f"confirmed in game {b}: 11370 and 11099 both fill the bundle")])
    if choice == "only-11099":
        return Verdict("needs you", "only 11099 fills the bundle: record it under Findings and ask before editing "
                                    f"{_ORE_EDIT}")
    return Verdict("needs you", f"unknown answer {choice}; check in game, then edit {_ORE_EDIT} value")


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
    for r in ctx.all("answer"):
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
                            "or the writ is gated (standing, daily, already done); check in game")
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
        status, note = "needs you", "writs " + ", ".join(str(w) for w in conflicts) + " disagree with the listing"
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
            item, price, stack = e["item"], e.get("price"), e.get("stack")
            if e.get("currency") is not None or price == 0:
                continue
            if not (_int(price) and _int(stack)) or stack <= 0 or price % stack != 0:
                malformed.add(item)
                evidence.append(f"{item}: {price} per {stack} not a whole unit price")
                continue
            unit = price // stack
            if item not in best or unit >= best[item][0]:   # records are in (t, key) order: ties keep the latest
                best[item] = (unit, price, stack)
    b = ctx.build
    edits, notes = [], []
    statuses: dict[int, str] = {}
    for item in sorted(set(best) | malformed):
        if item not in best:
            statuses[item] = "unattributed"
            notes.append(f"{item}: no whole unit price")
            continue
        unit, price, stack = best[item]
        path = f"Vendor.{item}.price"
        data = current(ctx, path)
        if not _int(data):
            statuses[item] = "needs you"
            notes.append(f"{item}: {unit} in game, no price in data; edit Data/Overrides.lua [\"{path}\"]")
        elif unit >= data:
            statuses[item] = "pass"
            notes.append(f"{item}: {unit} in game")
            edits.append(Measured(path, unit, f"in game {b}: {price} per {stack}"))
        else:
            statuses[item] = "needs you"
            notes.append(f"{item}: {unit} in game vs {data} in data; possible reputation or PvP-rank discount, "
                         "check at a vendor where you are Neutral or Friendly")
    status = statuses.get(3372, "open")
    if 3372 not in statuses:
        notes.insert(0, "Leaded Vial 3372 not priced at a vendor yet")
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
        return Verdict("pass", f"currency {FAVOR} is {cname}, faction {own} is {fname}", carried=carried,
                       edits=[Measured("Rewards.currency.favorCurrency", FAVOR,
                                       f"read in game {b}: currency {FAVOR} is {cname}"),
                              Measured(f"Rewards.currency.{key}", own, f"read in game {b}: faction {own} is {fname}")])
    return Verdict("needs you", f"read on {f}: currency {FAVOR} is {cname}, faction {own} is {fname}; expected "
                                f"a Favor currency and {FACTION_NAMES.get(own, 'a known faction')}", carried=carried)


def _stub(ctx: Context) -> Verdict:
    return Verdict("open", "not judged yet")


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
    Row("4", "Ore fill", "Hold 20 of each Dark Iron Ore (11370 and 11099), open the Artisan Ore crate's fill, "
                         "click what filled it", "B",
        Action("answer", questions=(Question(str(ORE_CRATE), f"Artisan Ore crate {ORE_CRATE}", (
            Choice("only-11370", "Only 11370 fills it"), Choice("both", "11099 fills it too"),
            Choice("only-11099", "Only 11099 fills it"))),)), _ore_fill),
    Row("5a", "Booty Bay AH", _AH_TEXT, "C", _PASSIVE, _ah_judge(*NEUTRAL_AH[0])),
    Row("5b", "Gadgetzan AH", _AH_TEXT, "C", _PASSIVE, _ah_judge(*NEUTRAL_AH[1])),
    Row("5c", "Everlook AH", _AH_TEXT, "C", _PASSIVE, _ah_judge(*NEUTRAL_AH[2])),
    Row("6", "Faction writs", "Try to accept each writ on this character's faction, click the result", "C",
        Action("answer", questions=tuple(
            Question(str(w), f"Writ {w}", (Choice("can", "Can accept"), Choice("cannot", "Cannot accept")))
            for w in FACTION_WRITS)), _writs),
    Row("7", "Recipes", "Open each profession window", "D", _PASSIVE, _recipes),
    Row("8", "Leaded Vial", "Open a vendor that sells Leaded Vial (3372)", "D", _PASSIVE, _vial),
    Row("9.3", "AH cut", "List one item for 10s or more at your faction's AH and at each neutral house you reach; "
                         "open the mailbox when they sell", "E", _PASSIVE, _stub),
    Row("9.7", "Crate Favor", "Fill crates and turn them in, one at a time, at least 3 seconds apart; two of each "
                              "tier and colour", "E", _PASSIVE, _stub),
    Row("9.11", "Coin Pouch value", "Open Coin Pouches one at a time, at least 3 seconds apart (two or more per "
                                    "tier)", "E", _PASSIVE, _stub),
    Row("9a-a", "Pouch IDs", "Turn in writs (each gives a pouch), one at a time, at least 3 seconds apart", "E",
        _PASSIVE, _stub),
    Row("9a-b", "Receipt", "Buy receipt 262902, use it on an empty crate, turn in the container; at least 3 seconds "
                           "between steps", "E", _PASSIVE, _stub),
    Row("9a-c", "First crate", "Not possible on this character", "E", _PASSIVE, _first_crate),
    Row("9a-d", "Names", "Press Read", "E",
        Action("read", reads=(("currency", FAVOR), ("faction", 2586), ("faction", 2587))), _names),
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
    return {"items": sorted(items), "currencies": [FAVOR], "factions": [2586, 2587], "spells": [DIPLOMAT],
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
    excluded = ("6", "9a-c", "10")
    status = {r.id: (verdicts[r.id].status if r.id in verdicts else "open") for r in ROWS if r.id != "10"}
    k = sum(1 for i, s in status.items() if i not in excluded and s == "needs you")
    n = sum(1 for i, s in status.items() if i not in excluded and s not in ("pass", "differs", "needs you"))
    if all(s != "needs you" for s in status.values()) and \
            all(s in ("pass", "differs") for i, s in status.items() if i not in excluded):
        verdicts["10"] = Verdict("pass", "review git diff, then commit")
    else:
        verdicts["10"] = Verdict("open", f"{n} open, {k} need you; review git diff, then commit")

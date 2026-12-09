"""Change attribution: classify one `change` record (deltas over one change window) into an event.

The helper records bag, money, Favor and reputation deltas over a short window; this module decides which single
game action the window shows (a crate fill, a sealed-crate turn-in, a pouch opening, a writ turn-in, a receipt
purchase or use, a container turn-in, another quest's reward), or that it mixes several (`Mixed`) or touches nothing
measured (`Other`).
It reads only the record and `Ids`; `gendata.checks.m1` builds the `Ids` and judges the events.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from gendata.model import GenError

from .model import _int, as_list, item


@dataclass(frozen=True)
class Fill:
    crate: int
    sealed: int


@dataclass(frozen=True)
class TurnIn:
    sealed: int
    favor: int
    money: int
    performance: int | None = None   # Performance Bonus rank when the window closed; None: not read


@dataclass(frozen=True)
class Pouch:
    item: int
    money: int


@dataclass(frozen=True)
class Writ:
    writ: int
    pouch: int | None                 # None: the writ paid money and gave no pouch
    rep: int
    money: int = 0
    diplomat: bool = False
    diplomat_rank: int | None = None   # Diplomat rank when the window closed; None: not read


@dataclass(frozen=True)
class ReceiptBuy:
    qty: int
    favor: int
    reaction: int | None


@dataclass(frozen=True)
class ReceiptUse:
    pass


@dataclass(frozen=True)
class Container:
    rep: int
    diplomat: bool
    diplomat_rank: int | None = None   # Diplomat rank when the window closed; None: not read


@dataclass(frozen=True)
class QuestReward:
    """The reward of one turned-in quest that is no writ: rep, Favor and at most Sealed Writs."""
    quest: int
    title: str | None
    rep: int
    favor: int
    diplomat: bool
    diplomat_rank: int | None = None   # Diplomat rank when the window closed; None: not read


@dataclass(frozen=True)
class Mixed:
    reason: str


@dataclass(frozen=True)
class Other:
    pass


Event = Fill | TurnIn | Pouch | Writ | ReceiptBuy | ReceiptUse | Container | QuestReward | Mixed | Other


@dataclass(frozen=True)
class Ids:
    crates: frozenset[int]
    sealed: frozenset[int]
    pouches: frozenset[int]
    writs: frozenset[int]
    crate_options: dict[int, frozenset[tuple[int, int]]] = field(default_factory=dict)
    writ_items: dict[int, tuple[int, int]] = field(default_factory=dict)
    writ_quests: dict[int, int] = field(default_factory=dict)
    receipt: int = 0
    container: int = 0
    container_quest: int = 0
    faction_ids: dict[str, int] = field(default_factory=dict)
    diplomat_spell: int = 0
    performance_spell: int = 0
    sealed_writs: frozenset[int] = frozenset()


def _num(v) -> int:
    return v if _int(v) else 0


@dataclass(frozen=True)
class Window:
    """A change record's data, read with the record contract's defaults."""
    items: dict[int, int]
    money: int
    favor: int
    rep: int
    reaction: int | None
    quests: list
    merchant: bool
    diplomat: bool
    talents: dict[int, int] = field(default_factory=dict)   # [spell ID] = Legacy talent rank, read when it closed
    titles: dict[int, str] = field(default_factory=dict)    # [quest ID] = title of a turned-in quest, when known


def _talents(raw) -> dict[int, int]:
    out: dict[int, int] = {}
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        try:
            key = int(k)
        except (TypeError, ValueError):
            continue
        if _int(v) and v >= 0:
            out[key] = v
    return out


def _titles(raw) -> dict[int, str]:
    out: dict[int, str] = {}
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        try:
            key = int(k)
        except (TypeError, ValueError):
            continue
        if isinstance(v, str) and v:
            out[key] = v
    return out


def window(rec: dict, ids: Ids) -> Window:
    data = rec.get("data") or {}
    items: dict[int, int] = {}
    raw = data.get("items")
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        try:
            key = int(k)
        except (TypeError, ValueError):
            continue
        if _int(v) and v != 0:
            items[key] = v
    rep_t = data.get("rep") or {}
    standing = data.get("standing") or {}
    own = ids.faction_ids.get(rec.get("faction"))
    rep = _num(rep_t.get(str(own), 0)) if own is not None and isinstance(rep_t, dict) else 0
    reaction = standing.get(str(own)) if own is not None and isinstance(standing, dict) else None
    try:
        quests = as_list(data.get("quests"))
    except GenError:   # a malformed list: no quest is attributed
        quests = []
    return Window(items, _num(data.get("money", 0)), _num(data.get("favor", 0)), rep,
                  reaction if _int(reaction) else None, quests,
                  bool(data.get("merchant")), bool(data.get("diplomat")), _talents(data.get("talents")),
                  _titles(data.get("titles")))


def _kind(item: int, ids: Ids) -> str | None:
    if item in ids.sealed:
        return "sealed"
    if item in ids.pouches:
        return "pouch"
    if item == ids.receipt:
        return "receipt"
    if item == ids.container:
        return "container"
    return None


def _fill(w: Window, ids: Ids) -> Fill | None:
    if w.money or w.favor:
        return None
    crates = [i for i in w.items if i in ids.crates]
    sealed = [i for i in w.items if i in ids.sealed]
    if len(crates) != 1 or len(sealed) != 1 or w.items[crates[0]] != -1 or w.items[sealed[0]] != 1:
        return None
    crate, s = crates[0], sealed[0]
    rest = [i for i in w.items if i not in (crate, s)]
    if len(rest) > 1:
        return None
    if rest and (rest[0], -w.items[rest[0]]) not in ids.crate_options.get(crate, frozenset()):
        return None
    return Fill(crate, s)


def _writ(w: Window, ids: Ids) -> Writ | Mixed | None:
    qs = [q for q in w.quests if _int(q) and q in ids.writ_quests]
    if len(qs) == 1:
        q = qs[0]
        wid = ids.writ_quests[q]
        for i in sorted(w.items):
            if i in ids.writs and i != wid:
                return Mixed(f"writ {item(i)} does not match quest {q}")
        if w.favor:   # a writ gives no Favor: another turn-in (a one-time quest) closed in the same window
            return Mixed(f"writ quest {q} with {w.favor:+d} Favor: space turn-ins at least 3 seconds apart")
        allowed = {wid: -1}
    elif not w.quests:   # fallback (b): no favor condition
        writs = [i for i in w.items if i in ids.writs]
        if len(writs) != 1 or w.items[writs[0]] != -1:
            return None
        wid = writs[0]
        allowed = {wid: -1}
    else:
        return None
    if wid in ids.writ_items:
        req, qty = ids.writ_items[wid]
        allowed[req] = -qty
    pouches = [i for i in w.items if i in ids.pouches]
    if w.rep <= 0:
        return None
    if pouches:
        if len(pouches) != 1 or w.items[pouches[0]] != 1:
            return None
        pouch: int | None = pouches[0]
    elif w.money > 0:   # paid in money, no pouch (row 9a-a reports it)
        pouch = None
    else:
        return None
    for i, d in w.items.items():
        if i != pouch and allowed.get(i) != d:
            return None
    return Writ(wid, pouch, w.rep, w.money, w.diplomat, w.talents.get(ids.diplomat_spell))


def _quest_reward(w: Window, ids: Ids) -> QuestReward | None:
    """One turned-in quest that is no writ quest, rep gained, and no watched item moved but Sealed Writs gained."""
    if len(w.quests) != 1 or not _int(w.quests[0]) or w.quests[0] in ids.writ_quests or w.rep <= 0:
        return None
    if any(i not in ids.sealed_writs or d < 1 for i, d in w.items.items()):
        return None
    q = w.quests[0]
    return QuestReward(q, w.titles.get(q), w.rep, w.favor, w.diplomat, w.talents.get(ids.diplomat_spell))


def _mixed_reason(w: Window, ids: Ids) -> str | None:
    touched = [(i, _kind(i, ids)) for i in sorted(w.items)]
    touched = [(i, k) for i, k in touched if k is not None]
    if not touched:
        return None
    parts = [f"{k} {item(i)} {w.items[i]:+d}" for i, k in touched]
    burst = max((abs(w.items[i]) for i, k in touched if k in ("sealed", "pouch")), default=0)
    reason = ", ".join(parts)
    if burst >= 2:
        reason += f", {burst} at once: space them at least 3 seconds apart"
    return reason


def classify(rec: dict, ids: Ids) -> Event:
    """The event one `change` record shows (see the Task 6 table in the checklist-automation plan)."""
    w = window(rec, ids)
    items = w.items
    ev = _fill(w, ids)
    if ev is not None:
        return ev
    if len(items) == 1:
        (i, d), = items.items()
        if i in ids.sealed and d == -1 and w.favor > 0 and not w.merchant:
            return TurnIn(i, w.favor, w.money, w.talents.get(ids.performance_spell))
        if i in ids.pouches and d == -1 and w.money > 0 and w.favor == 0:
            return Pouch(i, w.money)
        if i == ids.receipt and d >= 1 and w.favor < 0 and w.merchant:
            return ReceiptBuy(d, w.favor, w.reaction)
        if i == ids.container and d == -1 and w.rep > 0:
            return Container(w.rep, w.diplomat, w.talents.get(ids.diplomat_spell))
    wr = _writ(w, ids)
    if wr is not None:
        return wr
    if len(items) == 3 and items.get(ids.receipt) == -1 and items.get(ids.container) == 1:
        crates = [i for i in items if i in ids.crates]
        if len(crates) == 1 and items[crates[0]] == -1:
            return ReceiptUse()
    if not items and ids.container_quest in w.quests and w.rep > 0 and w.favor == 0:
        return Container(w.rep, w.diplomat, w.talents.get(ids.diplomat_spell))
    qr = _quest_reward(w, ids)
    if qr is not None:
        return qr
    reason = _mixed_reason(w, ids)
    if reason is not None:
        return Mixed(reason)
    return Other()

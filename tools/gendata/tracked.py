"""Tracked-set expansion: crate options and writ turn-ins through crafting recipes."""
from __future__ import annotations

import itertools
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable

from .model import GenError, Recipe

MAX_DEPTH = 4
MAX_ROUTES = 64


@dataclass
class Expansion:
    demand: dict[int, int] = field(default_factory=dict)
    depth: dict[int, int] = field(default_factory=dict)
    cycles: list[tuple[int, int]] = field(default_factory=list)


def recipes_by_item(recipes: Iterable[Recipe]) -> dict[int, list[Recipe]]:
    out: dict[int, list[Recipe]] = {}
    for r in recipes:
        out.setdefault(r.item, []).append(r)
    for variants in out.values():
        variants.sort(key=lambda r: r.spell)
    return out


def closure(roots: Iterable[int], by_item: dict[int, list[Recipe]]) -> set[int]:
    """Spell IDs reachable from `roots` through any variant at any depth."""
    spells: set[int] = set()
    seen: set[int] = set()
    todo = list(roots)
    while todo:
        item = todo.pop()
        if item in seen:
            continue
        seen.add(item)
        for r in by_item.get(item, ()):
            spells.add(r.spell)
            todo.extend(reagent for reagent, _ in r.reagents)
    return spells


def expand_route(root: int, qty: int, choose: dict[int, Recipe], max_depth: int = MAX_DEPTH) -> Expansion:
    depth = {root: 0}
    edges: set[tuple[int, int]] = set()
    stack: set[int] = set()

    def visit(item: int, d: int) -> None:
        r = choose.get(item)
        if r is None or d >= max_depth:
            return
        stack.add(item)
        for reagent, _ in sorted(r.reagents):
            edges.add((item, reagent))
            if reagent in stack:
                continue
            if reagent not in depth or d + 1 < depth[reagent]:
                depth[reagent] = d + 1
                visit(reagent, d + 1)
        stack.discard(item)

    visit(root, 0)

    children: dict[int, list[int]] = {}
    for a, b in edges:
        children.setdefault(a, []).append(b)
    for kids in children.values():
        kids.sort()

    cycles: list[tuple[int, int]] = []
    done: set[int] = set()
    path: set[int] = set()

    def prune(node: int) -> None:
        done.add(node)
        path.add(node)
        for kid in children.get(node, ()):
            if kid in path:
                edges.discard((node, kid))
                cycles.append((node, kid))
            elif kid not in done:
                prune(kid)
        path.discard(node)

    prune(root)

    indeg = {n: 0 for n in depth}
    for _, b in edges:
        indeg[b] += 1
    ready = sorted(n for n, k in indeg.items() if k == 0)
    order: list[int] = []
    while ready:
        n = ready.pop(0)
        order.append(n)
        for kid in children.get(n, ()):
            if (n, kid) in edges:
                indeg[kid] -= 1
                if indeg[kid] == 0:
                    ready.append(kid)
        ready.sort()

    demand = {root: qty}
    for item in order:
        r = choose.get(item)
        if r is None or depth[item] >= max_depth:
            continue
        if r.yield_min < 1:
            raise GenError(f"recipe {r.spell}: yield_min {r.yield_min} is not positive")
        crafts = -(-demand[item] // r.yield_min)
        for reagent, q in r.reagents:
            if (item, reagent) in edges:
                demand[reagent] = demand.get(reagent, 0) + crafts * q
    return Expansion(demand, depth, sorted(cycles))


def _branching_items(root: int, by_item: dict[int, list[Recipe]], max_depth: int) -> list[int]:
    """Multi-variant items a route could expand: shallowest depth over every variant path < max_depth."""
    shallow = {root: 0}
    queue = deque([root])
    while queue:
        item = queue.popleft()
        d = shallow[item]
        if d >= max_depth:
            continue
        for r in by_item.get(item, ()):
            for reagent, _ in r.reagents:
                if reagent not in shallow:
                    shallow[reagent] = d + 1
                    queue.append(reagent)
    return sorted(i for i, d in shallow.items() if d < max_depth and len(by_item.get(i, ())) > 1)


def expand(root: int, qty: int, by_item: dict[int, list[Recipe]], max_depth: int = MAX_DEPTH) -> Expansion:
    branching = _branching_items(root, by_item, max_depth)
    routes = 1
    for item in branching:
        routes *= len(by_item[item])
    if routes > MAX_ROUTES:
        raise GenError(f"item {root}: {routes} recipe routes exceed {MAX_ROUTES}")
    base = {i: v[0] for i, v in by_item.items() if len(v) == 1}
    demand: dict[int, int] = {}
    depth: dict[int, int] = {}
    cycles: set[tuple[int, int]] = set()
    for combo in itertools.product(*(by_item[i] for i in branching)):
        choose = dict(base)
        choose.update(zip(branching, combo))
        e = expand_route(root, qty, choose, max_depth)
        for item, n in e.demand.items():
            if n > demand.get(item, 0):
                demand[item] = n
        for item, d in e.depth.items():
            if item not in depth or d < depth[item]:
                depth[item] = d
        cycles.update(e.cycles)
    return Expansion(demand, depth, sorted(cycles))


def build_tracked(
    crates: dict, writs: dict, sealed_writs: Iterable[int], by_item: dict[int, list[Recipe]]
) -> tuple[dict[int, dict], list[str]]:
    roots: list[tuple[int, int]] = []
    for crate_id in sorted(crates):
        for opt in crates[crate_id]["options"]:
            roots.append((opt["item"], opt["qty"]))
    for writ_id in sorted(writs):
        roots.append((writs[writ_id]["item"], writs[writ_id]["qty"]))

    need: dict[int, int] = {}
    level: dict[int, int] = {}
    cycles: set[tuple[int, int]] = set()
    for item, qty in roots:
        e = expand(item, qty, by_item)
        for i, n in e.demand.items():
            if n > need.get(i, 0):
                need[i] = n
        for i, d in e.depth.items():
            if i not in level or d + 1 < level[i]:
                level[i] = d + 1
        cycles.update(e.cycles)

    tracked = {i: {"maxNeededQty": need[i], "level": level[i]} for i in need}
    for zero_id in itertools.chain(crates, writs, sealed_writs):
        tracked[zero_id] = {"maxNeededQty": 1, "level": 0}

    warnings = [f"cycle: {a} -> {b} (dropped)" for a, b in sorted(cycles)]
    if by_item:
        for writ_id in sorted(writs):
            item = writs[writ_id]["item"]
            if item not in by_item:
                warnings.append(f"writ {writ_id}: item {item} has no recipe (buy only)")
    return dict(sorted(tracked.items())), warnings

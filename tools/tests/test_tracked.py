import pytest

from gendata.model import GenError, Recipe
from gendata.tracked import MAX_ROUTES, build_tracked, closure, expand, recipes_by_item


def R(spell, item, reagents, y=1):
    return Recipe(spell, item, "Test", y, y, tuple(reagents))


def by(*recipes):
    return recipes_by_item(recipes)


def chain(*items):
    return [R(1000 + a, a, [(b, 1)]) for a, b in zip(items, items[1:])]


def test_crafted_solid_shot_needs_200():
    b = by(
        R(3947, 8069, [(4377, 1), (2841, 1)], 200),
        R(3945, 4377, [(2838, 1)]),
        R(2659, 2841, [(2840, 1), (3576, 1)], 2),
        R(2657, 2840, [(2770, 1)]),
        R(3304, 3576, [(2771, 1)]),
    )
    e = expand(8069, 200, b)
    assert e.demand == {8069: 200, 4377: 1, 2841: 1, 2838: 1, 2840: 1, 3576: 1, 2770: 1, 2771: 1}


def test_shared_reagent_counts_once_combined():
    b = by(
        R(1, 100, [(1, 1), (2, 1)]),
        R(2, 1, [(3, 1)]),
        R(3, 2, [(3, 1)]),
        R(4, 3, [(4, 1)], 2),
    )
    e = expand(100, 1, b)
    assert e.demand[3] == 2
    assert e.demand[4] == 1


def test_four_level_limit():
    e = expand(1, 1, by(*chain(1, 2, 3, 4, 5, 6)))
    assert set(e.demand) == {1, 2, 3, 4, 5}
    assert e.depth[5] == 4
    assert 6 not in e.demand


def test_shallowest_depth_wins():
    b = by(R(1, 1, [(2, 1), (5, 1)]), *chain(2, 3, 4, 5, 6))
    e = expand(1, 1, b)
    assert e.depth[5] == 1
    assert 6 in e.demand


def test_cycle_guard():
    b = by(R(1, 100, [(1, 1)]), R(2, 1, [(2, 1)]), R(3, 2, [(1, 1)]))
    e = expand(100, 1, b)
    assert e.demand == {100: 1, 1: 1, 2: 1}
    assert e.cycles == [(2, 1)]


def _18258():
    return [
        R(22813, 18258, [(14048, 2), (8170, 4), (18240, 1), (14341, 1)]),
        R(22815, 18258, [(8170, 4), (14048, 2), (18240, 1), (14341, 1)]),
    ]


def test_variants_take_max_over_routes():
    b = by(*_18258(), R(1, 900, [(18258, 1), (901, 1)]), R(2, 901, [(7, 1)]), R(3, 901, [(7, 3)]))
    e = expand(900, 1, b)
    assert e.demand[8170] == 4
    assert e.demand[7] == 3


def _fan(n, item_base=10):
    recipes = [R(1, 1, [(item_base + i, 1) for i in range(n)])]
    for i in range(n):
        recipes.append(R(100 + 2 * i, item_base + i, [(500 + i, 1)]))
        recipes.append(R(101 + 2 * i, item_base + i, [(600 + i, 1)]))
    return recipes


def test_too_many_routes():
    with pytest.raises(GenError, match="item 1: 128 recipe routes exceed 64"):
        expand(1, 1, by(*_fan(7)))


def test_exactly_max_routes_is_allowed():
    assert MAX_ROUTES == 64
    e = expand(1, 1, by(*_fan(6)))
    assert 500 in e.demand and 605 in e.demand


def test_variant_at_depth_cap_does_not_count_as_route():
    # item 5 sits at depth 4 (never expanded) and has two variants; six more at depth 1 give 64
    recipes = _fan(6)
    recipes[0] = R(1, 1, [(10 + i, 1) for i in range(6)] + [(2, 1)])
    recipes += chain(2, 3, 4, 5)
    recipes += [R(700, 5, [(800, 1)]), R(701, 5, [(801, 1)])]
    e = expand(1, 1, by(*recipes))
    assert e.depth[5] == 4
    assert 800 not in e.demand and 801 not in e.demand


def test_variant_reachable_only_through_other_variant_is_counted():
    # 20 has two variants; one of them reaches 30 (two variants) at depth 2
    recipes = [
        R(1, 1, [(20, 1)] + [(10 + i, 1) for i in range(5)]),
        R(2, 20, [(30, 1)]),
        R(3, 20, [(31, 1)]),
        R(4, 30, [(40, 1)]),
        R(5, 30, [(41, 1)]),
    ]
    for i in range(5):
        recipes += [R(100 + 2 * i, 10 + i, [(500 + i, 1)]), R(101 + 2 * i, 10 + i, [(600 + i, 1)])]
    # 5 branching items at depth 1 (32) * 20 (2) * 30 (2) = 128
    with pytest.raises(GenError, match="exceed 64"):
        expand(1, 1, by(*recipes))


def test_closure_follows_all_variants():
    assert closure([18258], by(*_18258())) == {22813, 22815}


def test_closure_reaches_through_reagents():
    b = by(R(1, 10, [(11, 1)]), R(2, 11, [(12, 1)]), R(3, 12, [(10, 1)]))
    assert closure([10], b) == {1, 2, 3}


def _merged():
    crates = {
        248682: {"options": [{"item": 2449, "qty": 10}, {"item": 8069, "qty": 200}]},
        248697: {"options": [{"item": 3391, "qty": 1}]},
    }
    writs = {
        264011: {"item": 3391, "qty": 1},
        264037: {"item": 8069, "qty": 200},
    }
    return crates, writs


def test_build_tracked_levels_and_max_over_roots():
    crates, writs = _merged()
    b = by(R(1, 3391, [(2449, 1), (3356, 1), (3372, 1)]))
    t, warnings = build_tracked(crates, writs, [262888], b)
    assert t[248682] == {"maxNeededQty": 1, "level": 0}
    assert t[262888]["level"] == 0
    assert t[2449] == {"maxNeededQty": 10, "level": 1}
    assert t[3372] == {"maxNeededQty": 1, "level": 2}
    assert t[8069] == {"maxNeededQty": 200, "level": 1}
    assert warnings == ["writ 264037: item 8069 has no recipe (buy only)"]


def test_build_tracked_without_recipes():
    crates, writs = _merged()
    t, warnings = build_tracked(crates, writs, [262888], {})
    assert all(v["level"] in (0, 1) for v in t.values())
    assert t[8069]["maxNeededQty"] == 200
    assert 3372 not in t
    assert not any("no recipe" in w for w in warnings)


def test_build_tracked_cycle_warnings_sorted():
    b = by(R(1, 100, [(1, 1)]), R(2, 1, [(2, 1)]), R(3, 2, [(1, 1)]))
    t, warnings = build_tracked({1: {"options": [{"item": 100, "qty": 1}]}}, {}, [], b)
    assert warnings == ["cycle: 2 -> 1 (dropped)"]
    assert t[2] == {"maxNeededQty": 1, "level": 3}


def test_level_zero_wins_over_expansion():
    b = by(R(1, 100, [(7, 1)]))
    t, _ = build_tracked({7: {"options": [{"item": 100, "qty": 1}]}}, {}, [], b)
    assert t[7] == {"maxNeededQty": 1, "level": 0}

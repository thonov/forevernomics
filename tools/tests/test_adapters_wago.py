import json
import re
import shutil
from pathlib import Path

import pytest

from gendata.adapters import wago, warlune
from gendata.compare import resolve
from gendata.model import GenError, Recipe
from gendata.sources import Pin
from gendata.tracked import closure, recipes_by_item

FIX = Path(__file__).resolve().parent / "fixtures"
DB2 = FIX / "cache" / "wago" / "1.60.1.fixture"
WARLUNE = FIX / "cache" / "warlune" / "fixture"
ROOTS = [8069, 3391, 10498]


def test_yield_range():
    assert wago.yield_range(200, 0) == (200, 200)
    assert wago.yield_range(3, 2 / 3) == (2, 4)
    assert wago.yield_range(5, 0.5) == (4, 6)
    assert wago.yield_range(5, 0.2) == (5, 6)  # JS Math.round(4.5) == 5; Python's round gives 4


def test_load_recipes_matches_fixture():
    recipes = wago.load_recipes(DB2, {})
    assert len(recipes) == 7
    assert Recipe(2659, 2841, "Mining", 2, 2, ((2840, 1), (3576, 1))) in recipes
    assert Recipe(3947, 8069, "Engineering", 200, 200, ((4377, 1), (2841, 1))) in recipes
    assert 11480 not in {r.spell for r in recipes}


def test_excluded_spells_are_dropped():
    recipes = wago.load_recipes(DB2, {2659: "x"})
    assert 2841 not in {r.item for r in recipes}
    assert len(recipes) == 6


def test_rejects_classic_build():
    pin = Pin("wago", "wago-db2", "1.15.8.1", {}, product="wow_classic_era")
    with pytest.raises(GenError) as e:
        wago.check_forever(pin)
    assert str(e.value) == ("wago: wow_classic_era 1.15.8.1 is not a Forever build; "
                            "Classic recipes are not allowed (design §6)")
    wago.check_forever(Pin("wago", "wago-db2", "1.60.1.71139", {}, product="wowf"))
    with pytest.raises(GenError):
        wago.check_forever(Pin("wago", "wago-db2", "1.15.8.1", {}, product="wowf"))


def test_missing_column_is_named(tmp_path):
    shutil.copytree(DB2, tmp_path / "db2")
    path = tmp_path / "db2" / "SpellEffect.csv"
    lines = path.read_text(encoding="utf-8").split("\n")
    i = lines[0].split(",").index("EffectItemType")
    out = [",".join(c for j, c in enumerate(ln.split(",")) if j != i) if ln else ln for ln in lines]
    path.write_text("\n".join(out), encoding="utf-8", newline="\n")
    with pytest.raises(GenError) as e:
        wago.load_recipes(tmp_path / "db2", {})
    assert str(e.value) == "SpellEffect.csv: missing column EffectItemType"


def test_vendor_price_per_unit():
    rows = wago.read_csv(DB2 / "ItemSparse.csv", ["ID", "BuyPrice", "VendorStackCount"])
    src = wago.vendor_source(rows, frozenset({2880, 3372}))
    assert src.tables["Vendor"] == {2880: {"price": 100}, 3372: {"price": 40}}
    assert 3356 not in src.tables["Vendor"]
    assert wago.vendor_source(rows, frozenset({3356})).tables["Vendor"] == {3356: {"price": 120}}


def test_vendor_price_inexact_is_a_float_and_free_items_are_skipped():
    rows = [{"ID": "5", "BuyPrice": "10", "VendorStackCount": "4"},
            {"ID": "6", "BuyPrice": "0", "VendorStackCount": "1"}]
    assert wago.vendor_source(rows, frozenset({5, 6})).tables["Vendor"] == {5: {"price": 2.5}}


def both_sources():
    w_recipes = wago.load_recipes(DB2, {})
    l_recipes, _ = warlune.load_recipes(WARLUNE, {})
    out = []
    for name, recipes in (("wago", w_recipes), ("warlune", l_recipes)):
        spells = closure(ROOTS, recipes_by_item(recipes))
        out.append(wago.recipes_source(name, recipes, spells))
    return out


def test_warlune_recipes_agree_with_wago():
    res = resolve("Recipes", both_sources(), {})
    assert res.problems == []
    assert sorted(res.records) == [2657, 2659, 3188, 3304, 3945, 3947, 12590]
    assert res.records[2659] == {
        "item": 2841, "profession": "Mining", "yieldMin": 2, "yieldMax": 2,
        "reagents": [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]}


def test_reagent_order_does_not_cause_a_mismatch():
    wago_recipes = [Recipe(3947, 8069, "Engineering", 200, 200, ((4377, 1), (2841, 1)))]
    warlune_recipes = [Recipe(3947, 8069, "Engineering", 200, 200, ((2841, 1), (4377, 1)))]
    sources = [wago.recipes_source("wago", wago_recipes, {3947}),
               wago.recipes_source("warlune", warlune_recipes, {3947})]
    res = resolve("Recipes", sources, {})
    assert res.problems == []
    assert res.records[3947]["reagents"] == [{"item": 2841, "qty": 1}, {"item": 4377, "qty": 1}]


def test_recipes_source_restricts_to_spells():
    recipes = wago.load_recipes(DB2, {})
    assert sorted(wago.recipes_source("wago", recipes, {3947, 99}).tables["Recipes"]) == [3947]


def edited_recipes(tmp_path, edit):
    root = tmp_path / "warlune"
    shutil.copytree(WARLUNE, root)
    path = root / "data" / "recipes.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    edit(doc)
    path.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    return root


def test_warlune_recipes_vendor_source():
    _, vendor = warlune.load_recipes(WARLUNE, {})
    assert vendor.name == "warlune"
    assert vendor.tables["Vendor"] == {3372: {"price": 200}}
    assert vendor.provides == {"Vendor": frozenset({"price"})}


def test_warlune_recipes_drop_excluded_spells():
    recipes, _ = warlune.load_recipes(WARLUNE, {2659: "x"})
    assert len(recipes) == 6
    assert 2659 not in {r.spell for r in recipes}


def test_warlune_recipes_accept_a_list_of_variants(tmp_path):
    def edit(doc):
        doc["recipes"]["2841"] = [doc["recipes"]["2841"], dict(doc["recipes"]["2841"], spellId=77)]

    recipes, _ = warlune.load_recipes(edited_recipes(tmp_path, edit), {})
    assert sorted(r.spell for r in recipes if r.item == 2841) == [77, 2659]


def test_warlune_unknown_profession_names_file_record_and_field(tmp_path):
    def edit(doc):
        doc["recipes"]["2841"]["profession"] = "Cooking"

    with pytest.raises(GenError) as e:
        warlune.load_recipes(edited_recipes(tmp_path, edit), {})
    msg = str(e.value)
    assert "data/recipes.json" in msg
    assert "recipe 2841" in msg
    assert "'profession'" in msg


def test_warlune_missing_field_is_named(tmp_path):
    def edit(doc):
        del doc["recipes"]["2841"]["outputMin"]

    with pytest.raises(GenError, match=re.escape("data/recipes.json: recipe 2841: missing field 'outputMin'")):
        warlune.load_recipes(edited_recipes(tmp_path, edit), {})

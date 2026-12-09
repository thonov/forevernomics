from gendata.checks import m1
from gendata.ingest.changes import (Container, Fill, Mixed, Other, Pouch, QuestReward, ReceiptBuy, ReceiptUse, TurnIn,
                                    Writ, classify, window)
from gendata.ingest.context import Context


def ch(items=None, **kw):
    return dict({"money": 0, "favor": 0, "rep": {}, "items": items or {}, "merchant": False, "diplomat": False}, **kw)


def H(data):
    return {"faction": "Horde", "data": data}


def test_classify_each_kind(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    assert classify(H(ch({"248690": -1, "248767": 1})), ids) == Fill(248690, 248767)
    assert classify(H(ch({"248690": -1, "248767": 1, "3357": -20})), ids) == Fill(248690, 248767)   # 3357 x20 is a 248690 option
    assert classify(H(ch({"248767": -1}, favor=15, money=750)), ids) == TurnIn(248767, 15, 750)
    assert classify(H(ch({"248767": -1}, favor=30, talents={"1225456": 2, "x": 1, "1225485": -1})), ids) ==         TurnIn(248767, 30, 0, 2)
    assert classify(H(ch({"284585": -1}, money=7400)), ids) == Pouch(284585, 7400)
    assert classify(H(ch({"262902": 1}, favor=-15, merchant=True, standing={"2587": 5})), ids) == ReceiptBuy(1, -15, 5)
    assert classify(H(ch({"262917": -1}, rep={"2587": 50})), ids) == Container(50, False)
    assert classify(H(ch(rep={"2587": 50}, quests=[93862])), ids) == Container(50, False)
    assert isinstance(classify(H(ch({"248767": -1, "2840": 3}, favor=15)), ids), Mixed)


def test_classify_writ_by_its_turned_in_quest(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    # fixture writ 264089: Expert, requests 10498 x1, quest 94289
    assert classify(H(ch({"284585": 1, "10498": -1}, rep={"2587": 125}, quests=[94289])), ids) == Writ(264089, 284585, 125)
    assert isinstance(classify(H(ch({"284585": 1, "10498": -1}, rep={"2587": 125})), ids), Mixed)
    assert classify(H(ch({"264089": -1})), ids) == Other()


def test_classify_more_cases(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    # fill with a bundle item at a quantity that is no option of the crate
    assert isinstance(classify(H(ch({"248690": -1, "248767": 1, "3357": -10})), ids), Mixed)
    # the writ fallback (no QUEST_TURNED_IN recorded)
    assert classify(H(ch({"264089": -1, "284585": 1, "10498": -1}, rep={"2587": 125})), ids) == Writ(264089, 284585, 125)
    # the fallback has no favor condition; case (a) needs favor 0
    assert classify(H(ch({"264089": -1, "284585": 1, "10498": -1}, rep={"2587": 125}, favor=5)), ids)         == Writ(264089, 284585, 125)
    assert isinstance(classify(H(ch({"284585": 1}, rep={"2587": 125}, favor=5, quests=[94289])), ids), Mixed)
    # another writ moves in a writ window
    v = classify(H(ch({"284585": 1, "264011": -1}, rep={"2587": 125}, quests=[94289])), ids)
    assert v == Mixed("writ {item:264011} does not match quest 94289")
    assert classify(H(ch({"262902": -1, "248690": -1, "262917": 1})), ids) == ReceiptUse()
    assert classify(H(ch({"262917": -1}, rep={"2587": 50}, diplomat=True)), ids) == Container(50, True)
    assert classify(H(ch({"262917": -1}, rep={"2587": 55}, diplomat=True, talents={"1225485": 5})), ids) ==         Container(55, True, 5)
    # a turn-in at a merchant (the receipt vendor window) is not a turn-in
    assert isinstance(classify(H(ch({"248767": -1}, favor=15, merchant=True)), ids), Mixed)
    # the other faction's rep does not count
    assert isinstance(classify(H(ch({"262917": -1}, rep={"2586": 50})), ids), Mixed)
    assert classify({"faction": "Alliance", "data": ch({"262917": -1}, rep={"2586": 50})}, ids) == Container(50, False)
    assert classify(H(ch(rep={"2587": 10})), ids) == Other()
    assert classify(H(ch(favor=15)), ids) == Other()


def test_items_that_are_not_a_table_count_as_none(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    for bad in ([], "x", 5):
        assert classify(H(dict(ch(), items=bad)), ids) == Other()
    assert classify(H(dict(ch(rep={"2587": 50}, quests=[93862]), items=[])), ids) == Container(50, False)


def test_mixed_reason_names_items_and_bursts(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    v = classify(H(ch({"284585": -2}, money=15000)), ids)
    assert isinstance(v, Mixed)
    assert v.reason == "pouch {item:284585} -2, 2 at once: space them at least 3 seconds apart"
    assert "pouch {item:284585} -2" in v.reason and "2 at once: space them at least 3 seconds apart" in v.reason
    v = classify(H(ch({"248767": -1, "262902": 1}, favor=-15)), ids)
    assert "sealed {item:248767} -1" in v.reason and "receipt {item:262902} +1" in v.reason and "at once" not in v.reason


def test_ids_from_tables(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    assert ids.crates == frozenset({248682, 248690, 248697})
    assert ids.sealed == frozenset(range(248765, 248780))
    assert ids.pouches == frozenset({284584, 284585, 284586})
    assert ids.writs == frozenset({264011, 264037, 264089, 264136, 264139, 264156, 264159})
    assert ids.crate_options[248697] == frozenset({(7911, 10), (10620, 20), (11370, 20)})
    assert ids.writ_items == {264011: (3391, 1), 264037: (8069, 200), 264089: (10498, 1)}
    assert ids.writ_quests == {94004: 264011, 94237: 264037, 94289: 264089}
    assert (ids.receipt, ids.container, ids.container_quest) == (262902, 262917, 93862)
    assert ids.faction_ids == {"Alliance": 2586, "Horde": 2587}


def test_writ_carries_money_and_diplomat(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    base = {"284585": 1, "10498": -1}
    assert classify(H(ch(base, rep={"2587": 229}, money=500, diplomat=True, talents={"1225485": 1},
                         quests=[94289])), ids) == Writ(264089, 284585, 229, 500, True, 1)
    assert classify(H(ch(base, rep={"2587": 225}, diplomat=True, quests=[94289])), ids) ==         Writ(264089, 284585, 225, 0, True, None)


def test_writ_paying_money_without_a_pouch(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    assert classify(H(ch({"10498": -1}, rep={"2587": 225}, money=25000, quests=[94289])), ids) ==         Writ(264089, None, 225, 25000)
    # the no-quest fallback too
    assert classify(H(ch({"264089": -1, "10498": -1}, rep={"2587": 225}, money=25000)), ids) ==         Writ(264089, None, 225, 25000)
    # neither pouch nor money: no writ
    assert classify(H(ch({"10498": -1}, rep={"2587": 225}, quests=[94289])), ids) == Other()
    # an item the writ does not ask for
    assert classify(H(ch({"10498": -1, "3391": -1}, rep={"2587": 225}, money=25000, quests=[94289])), ids) == Other()


def test_writ_window_with_favor_is_mixed(ingest_env):
    # a writ turned in with a one-time quest (it gives Favor) in the same window: never measured as a writ
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    v = classify(H(ch({"10498": -1}, rep={"2587": 3225}, money=25000, favor=25, quests=[94289, 95001])), ids)
    assert isinstance(v, Mixed) and "94289" in v.reason and "Favor" in v.reason


def test_quest_reward(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    data = ch(rep={"2587": 3000}, favor=25, quests=[95001], titles={"95001": "You're Hired!"})
    assert classify(H(data), ids) == QuestReward(95001, "You're Hired!", 3000, 25, False, None)
    # Diplomat, and a Sealed Writ in the bags (were it watched)
    data = ch({"262888": 1}, rep={"2587": 3060}, favor=25, quests=[95001], diplomat=True, talents={"1225485": 1})
    assert classify(H(data), ids) == QuestReward(95001, None, 3060, 25, True, 1)
    # a watched item other than a Sealed Writ: not a quest reward
    assert not isinstance(classify(H(ch({"248690": -1}, rep={"2587": 3000}, favor=25, quests=[95001])), ids),
                          QuestReward)
    assert not isinstance(classify(H(ch({"248767": -1}, rep={"2587": 3000}, favor=25, quests=[95001])), ids),
                          QuestReward)
    # no rep, two quests, a writ quest, the container quest: not a quest reward
    assert classify(H(ch(favor=25, quests=[95001])), ids) == Other()
    assert classify(H(ch(rep={"2587": 7000}, favor=55, quests=[95001, 95002])), ids) == Other()
    assert classify(H(ch(rep={"2587": 50}, quests=[93862])), ids) == Container(50, False)


def test_window_titles(ingest_env):
    ids = m1.ids(Context.load([], ingest_env.data, ingest_env.hand))
    w = window(H(ch(quests=[1, 2], titles={"1": "A", "2": "", "x": "B", "3": 7})), ids)
    assert w.titles == {1: "A"}
    assert window(H(ch(titles="bad")), ids).titles == {}
    assert ids.sealed_writs == frozenset({262888, 262889, 262890})

"""What the coach says about categories that are still close."""

import pytest
from app.agent import CLOSE, WORTH_IT, GMTools
from app.board import board
from test_projections import tools
from test_rosters import against


def test_every_tip_is_about_a_close_category_and_helps_it():
    result = board(tools())
    assert result["advice"]
    for tip in result["advice"]:
        before = result["week"]["chance"][tip["category"]]
        assert CLOSE[0] <= before <= CLOSE[1]
        assert tip["after"]["chance"][tip["category"]] - before >= WORTH_IT - 0.001
        assert tip["gain"] > 0  # the rest of the matchup does not pay for it
    shown = [tip["category"] for tip in result["advice"]]
    assert len(shown) == len(set(shown))


def test_the_closest_category_comes_first():
    result = board(tools())
    distance = [abs(result["week"]["chance"][t["category"]] - 0.5) for t in result["advice"]]
    assert distance == sorted(distance)


def test_nobody_is_dropped_for_a_tip_who_would_not_be_dropped_otherwise():
    t = tools(hurt_since=0)
    scout = t.waiver_scout()
    kept = set(scout["too_good_to_drop"]) | set(scout["held_injured"])
    assert kept and all(tip["drop_name"] not in kept for tip in scout["advice"])


def test_a_decided_category_gets_no_tip(monkeypatch):
    monkeypatch.setattr("app.agent.CLOSE", (0.5, 0.5))
    t = tools()
    assert GMTools(t.status, t.snapshot, t.projections).waiver_scout()["advice"] == []


@pytest.mark.parametrize("opponent", ["b", "c"])
def test_tips_depend_on_the_opponent(opponent):
    result = board(against(opponent))
    assert all(tip["category"] in result["categories"] for tip in result["advice"])


def test_trade_advice_repairs_a_weak_category_and_says_why_they_would_listen():
    result = board(tools(hurt_since=0))
    assert result["trade_advice"]
    teams = len(result["teams"]) + 1
    for tip in result["trade_advice"]:
        better = tip["after"]["chance"][tip["category"]] - tip["before"]["chance"][tip["category"]]
        assert better >= 0.05 and tip["place"] > teams / 2
        assert tip["gain"] > 0 and tip["partner_gain"] >= -0.05
        if tip["partner_category"]:
            assert tip["partner_changes"][tip["partner_category"]] >= WORTH_IT
            assert tip["partner_place"] > teams / 2
    pairs = [(t["leaves"], t["joins"]["id"]) for t in result["trade_advice"]]
    assert len(pairs) == len(set(pairs))


def test_free_agents_marked_by_hand_are_listed_so_that_it_can_be_undone():
    t = tools()
    t.status["setup"]["availability"] = {"free-big": {"status": "out", "back": None}}
    assert board(t)["marked_free"] == [{"id": "free-big", "name": "Free Big"}]

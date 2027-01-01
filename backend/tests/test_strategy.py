"""Giving up a category: what it changes in the advice, and what it never hides."""

import numpy as np
import pytest
from app.agent import ORDER, GMTools
from app.board import board
from app.schemas import LeagueSetup
from fantasy_gm.categories import CATEGORIES
from fantasy_gm.strategy import candidates, fights, follow, outcome
from test_projections import tools

URL = "https://basketball.fantasysports.yahoo.com/nba/210163"


def giving_up(*punt, **options):
    t = tools(**options)
    return GMTools(
        {**t.status, "setup": {**t.status["setup"], "punt": list(punt)}}, t.snapshot, t.projections
    )


def test_a_given_up_category_is_neither_repaired_nor_counted():
    for name in ORDER:
        result = board(giving_up(name, hurt_since=0))
        assert result["punt"] == [name]
        assert all(tip["category"] != name for tip in result["advice"] + result["trade_advice"])
        for move in result["pickups"]:
            change = {
                c: move["after"]["chance"][c] - result["week"]["chance"][c]
                for c in ORDER
                if c != name
            }
            assert move["gain"] == pytest.approx(sum(change.values()), abs=0.002)


def test_the_board_still_shows_the_chance_in_a_given_up_category():
    assert board(giving_up("TO"))["week"]["chance"] == board(tools())["week"]["chance"]


def test_a_trade_partner_is_still_judged_on_all_nine():
    for trade in board(giving_up("TO", hurt_since=0))["trades"]:
        assert trade["partner_gain"] == pytest.approx(
            sum(trade["partner_changes"].values()), abs=0.006
        )
        assert trade["partner_gain"] >= -0.05


def test_strategies_compare_every_plan_on_all_nine_categories():
    result = giving_up("PTS").strategies()
    assert result["status"] == "ready"
    plans = {tuple(p["punt"]): p["expected"] for p in result["plans"]}
    assert () in plans and ("PTS",) in plans
    assert all(0 < value < 9 for value in plans.values())
    assert plans[()] >= result["now"]


def test_strategies_need_the_whole_league():
    t = tools()
    two = GMTools(t.status, t.snapshot.model_copy(update={"complete": False}), t.projections)
    assert two.strategies()["status"] == "blocked"


@pytest.mark.parametrize("punt", [["TO", "TO"], ["TO", "FT%", "AST"], ["DD"]])
def test_only_two_different_categories_can_be_given_up(punt):
    with pytest.raises(ValueError):
        LeagueSetup(league_url=URL, punt=punt)


def test_a_plan_moves_players_without_losing_any():
    rng = np.random.default_rng(0)
    rosters = [rng.uniform(1, 30, (5, 11)) for _ in range(4)]
    free = rng.uniform(1, 30, (6, 11))
    before = np.sort(np.concatenate([*rosters, free]).ravel())
    after = follow(rosters, free, 0, ("TO",))
    assert [len(r) for r in after] == [5] * 4
    assert outcome(after, 0) @ fights(("TO",)) >= outcome(rosters, 0) @ fights(("TO",)) - 0.2
    # The league that was handed in is untouched.
    assert np.array_equal(before, np.sort(np.concatenate([*rosters, free]).ravel()))


def test_nobody_is_told_to_give_up_what_he_wins():
    assert candidates(np.linspace(0.1, 0.9, 9)) == [(c,) for c in CATEGORIES[:4]]
    assert candidates(np.full(9, 0.6)) == []

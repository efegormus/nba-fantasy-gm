"""The season simulation on leagues whose outcome is known."""

import numpy as np
import pytest

from fantasy_gm.categories import CATEGORIES
from fantasy_gm.matchup import ERROR
from fantasy_gm.season import League, bracket, misses, round_robin, simulate

SIZE = np.array([ERROR[c] for c in CATEGORIES])


def league(strength, **options):
    """Team n is strength[n] typical misses better than an average team in every category."""
    weeks = options.pop("weeks", 6)
    teams = len(strength)
    regular = weeks - 3
    settings = {
        "lines": np.tile(np.array(strength)[:, None] * SIZE, (weeks, 1, 1)),
        "pairs": round_robin(teams, regular),
        "record": np.zeros((teams, 3)),
        "playoff_weeks": [[regular], [regular + 1], [regular + 2]],
    }
    return League(**{**settings, **options})


def test_a_schedule_pairs_everybody_once_a_week():
    weeks = round_robin(12, 11)
    assert all(sorted(t for pair in week for t in pair) == list(range(12)) for week in weeks)
    assert len({frozenset(pair) for week in weeks for pair in week}) == 66


def test_best_seeds_meet_late_and_get_the_byes():
    assert bracket(4) == [0, 3, 1, 2]
    assert bracket(6) == [0, 7, 3, 4, 1, 6, 2, 5]


def test_equal_teams_have_equal_chances():
    found = simulate(league([0] * 12), runs=6000)
    assert found["playoffs"] == pytest.approx(np.full(12, 0.5), abs=0.03)
    assert found["champion"] == pytest.approx(np.full(12, 1 / 12), abs=0.02)


def test_chances_add_up():
    found = simulate(league(np.linspace(-1, 1, 12)), runs=3000)
    assert found["playoffs"].sum() == pytest.approx(6)
    assert found["champion"].sum() == pytest.approx(1)
    assert found["wins"].sum() * 2 == pytest.approx(found["played"].sum())
    assert (np.diff(found["champion"]) > -0.02).all()


def test_without_misses_the_best_team_wins_everything():
    found = simulate(league(np.linspace(-1, 1, 12), weeks=14), runs=1, exact=True)
    assert found["champion"].tolist() == [0] * 11 + [1]
    assert found["playoffs"].tolist() == [0] * 6 + [1] * 6
    final = found["bracket"][-1][0]
    assert final["teams"] == (11, 10) and final["winner"] == 11


def test_wins_so_far_count():
    record = np.zeros((12, 3))
    record[:, 1] = 90
    record[0] = (90, 0, 0)
    found = simulate(league([0] * 12, record=record), runs=1000)
    assert found["playoffs"][0] == 1 and found["place"][0] == pytest.approx(1)


def test_a_week_can_count_as_one_win():
    found = simulate(league([0] * 12, each_category=False), runs=500)
    assert set(found["played"]) == {3}


def test_two_playoff_teams_play_only_a_final():
    found = simulate(league([0, 0, 1, 1], playoff_teams=2, playoff_weeks=[[3, 4, 5]]), runs=500)
    assert len(found["bracket"]) == 1 and len(found["bracket"][0]) == 1


def test_misses_have_the_measured_size_and_move_together():
    found = misses((4000, 2, 2), 7, np.random.default_rng(0))[:, 0]
    gap = found[:, 0] - found[:, 1]
    assert gap.std(axis=0) == pytest.approx(SIZE, rel=0.05)
    points, rebounds = CATEGORIES.index("PTS"), CATEGORIES.index("REB")
    assert np.corrcoef(gap[:, points], gap[:, rebounds])[0, 1] == pytest.approx(0.74, abs=0.03)

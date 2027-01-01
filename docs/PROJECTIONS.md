# NBA Fantasy GM

[![Test](https://github.com/efegormus/nba-fantasy-gm/actions/workflows/test.yml/badge.svg)](https://github.com/efegormus/nba-fantasy-gm/actions/workflows/test.yml)

**Should I take this trade in my Yahoo 9-category league?** In a category league, points per game is the wrong question. What matters is how many of the nine categories you win each week. This project projects every player's coming games, turns them into categories, and checks the result against weeks that had not been played yet.

It is the first part of a fantasy basketball assistant. The plan is a language model that answers questions in plain words but takes every number from the code here. See the [roadmap](docs/ROADMAP.md).

## Use it

```
pip install -r requirements.txt
python -m fantasy_gm --refresh rank                # best players over the next 7 days
python -m fantasy_gm rank --days 28 --punt FT% TO  # when you have given up on two categories
python -m fantasy_gm player "Wembanyama"
python -m fantasy_gm trade --give "Jalen Brunson" --get "Wembanyama"
python -m fantasy_gm backtest                      # replays past seasons, about two minutes
pytest
```

```
You give
  Jalen Brunson             14 games, 99% chance to play each
You get
  Victor Wembanyama         12 games, 80% chance to play each

Change in your chance of winning each category in an even week
  FG%     +13%  ++++++
  FT%      -1%
  3PTM     -5%  --
  PTS      -5%  --
  REB     +13%  ++++++
  AST     -14%  -------
  ST       +1%
  BLK     +27%  +++++++++++++
  TO       +5%  ++

In all you gain about 0.34 categories per week over the next four weeks.
Chance that the better side really ends up ahead: 82%.
```

Projected on 1 January 2027, for a league of 12 teams with 13 players each. To match yours, change `TEAMS` and `ROSTER` in `fantasy_gm/categories.py`.

## How it works

**1. Project the stats.** Stats per game × chance to play × games on the schedule.

- **Stats per game**: a game 20 games ago counts half as much as the latest one. Last season's average counts as 10 extra games.
- **Chance to play**: how many of his team's latest games he played. The coming week looks at the last 3 team games. A four-week trade looks at 5 and mixes in last season, so a star with a sore ankle is not worth zero.

**2. Turn stats into categories.** Ten extra rebounds matter less than ten extra blocks, because teams differ by far more rebounds than blocks in a week. I measured that spread on 2025-26 by drawing random leagues. Dividing by it gives the change in your chance of winning a category in an even matchup, and the nine changes add up to categories per week.

**Percentages depend on volume.** A 90% free throw shooter who takes one a game changes nothing. So FG% and FT% count makes above what an average shooter would make from the same attempts.

**Uneven trades** include the best free agent for the roster spot you get back.

## Does it beat the season average?

All settings were chosen on 2025-26. The table is 2026-27, which was not used to choose them: seven weeks from November to December 2026. Each week, 50 random leagues of 12 teams are drawn from the 156 best players, and every team meets every other. The question is who wins each category.

| Categories called right | |
|---|---|
| Coin toss | 50% |
| Season average × games | 66.3% |
| Season average × games × chance to play | 72.1% |
| This projection | 72.7% |

- **Knowing who is playing is most of the gain.** The projection calls 6.4 points more than the season average (95% interval 5.2 to 7.5), and 5.7 of them come from the chance to play.
- **Weighting recent games and last season helps only a little**: 0.6 points (0.4 to 0.9).
- **Some categories are much harder.** Rebounds and assists are called right 79% of the time, FG%, FT% and steals only 66 to 67%.

For a one-for-one trade the tool also gives the chance that the better side really ends up ahead. Over four weeks the higher projection was right for 72% of player pairs. So far the stated chances are a little modest: pairs given 75% were right 82% of the time. The test periods overlap, so this needs a full season to settle.

Everything here is in [`results/backtest.json`](results/backtest.json). The numbers change as the season goes on.

## Limits

- It does not know your roster yet. Every trade is judged for an average team in an even matchup.
- There is no injury report. The tool only sees that a player has stopped playing, not when he will be back.
- Positions, daily lineup limits and opponents are ignored. A bench player's games count in full, which flatters players on busy nights.
- The backtest uses the final schedule, including games that were moved after the week began.

## Data

Box scores and schedules come from [SportsDataverse](https://github.com/sportsdataverse/hoopR-nba-data) (CC BY 4.0), which collects them from ESPN every day.

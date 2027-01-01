# NBA Fantasy GM

[![Test](https://github.com/efegormus/nba-fantasy-gm/actions/workflows/test.yml/badge.svg)](https://github.com/efegormus/nba-fantasy-gm/actions/workflows/test.yml)

**Should I take this trade?** Fantasy sites answer with season averages. This project projects what each player will score over the coming days, and checks those projections against games that had not been played yet.

It is the first part of a fantasy basketball assistant. The plan is a language model that answers questions in plain words but takes every number from the code here. See the [roadmap](docs/ROADMAP.md).

## Use it

```
pip install -r requirements.txt
python -m fantasy_gm --refresh rank          # best players over the next 7 days
python -m fantasy_gm player "Wembanyama"
python -m fantasy_gm trade --give "Jalen Brunson" "OG Anunoby" --get "Jokic"
python -m fantasy_gm backtest                # replays past seasons, about a minute
pytest
```

```
You give
  Jalen Brunson                510 points  (14 games, 99% chance to play each)
  OG Anunoby                   349 points  (14 games, 80% chance to play each)
You get
  Nikola Jokic                 767 points  (15 games, 97% chance to play each)
  1 free agent(s)              286 points
Over four weeks you gain about 194 points.
```

Projected on 1 January 2027. When you give two players for one, you also get an empty roster spot, so the trade counts the best free agent in a league of 10 teams with 13 players each.

## How it works

**projection = points per game × chance to play × games on the schedule**

- **Points per game**: a game 10 games ago counts half as much as the latest one. Last season's average counts as two extra games, which matters in October and fades by December.
- **Chance to play**: how many of his team's latest games he played. The coming week looks at the last 3 team games. A four-week trade looks at 5 and mixes in last season, so a star with a sore ankle is not worth zero.
- **Games**: read from the schedule. Teams play two to four games in most weeks.

Scoring follows ESPN's default for points leagues. To match your league, edit `SCORING` in `fantasy_gm/data.py` and run the backtest again.

## Does it beat the season average?

All settings were chosen on 2025-26. The table is 2026-27, which was not used to choose them: seven weeks from November to December 2026, for the 150 players with the best season average at the start of each week.

| Average miss per player | Points per game | Weekly total |
|---|---|---|
| Season average × games | 7.36 | 38.1 |
| Season average × games × chance to play | 7.36 | 26.9 |
| This projection | 7.18 | 26.5 |

- **Knowing who is playing is most of the gain.** It removes about 30% of the error in weekly totals.
- **Weighting recent games helps only a little.** It takes another 0.4 points off the weekly miss (95% interval 0.2 to 0.7).
- **A single week stays hard to predict.** A miss of 26 points is about the size of one good game.

For a one-for-one trade the tool also gives the chance that the better side really ends up ahead. Over four weeks, the higher projection was right for 75% of player pairs. So far the stated chances are too modest: pairs given 65% were right 75% of the time. The four test periods overlap, so this needs a full season to settle.

Everything here is in [`results/backtest.json`](results/backtest.json). The numbers change as the season goes on.

## Limits

- There is no injury report. The tool only sees that a player has stopped playing, not when he will be back.
- Opponents, back-to-back games and position limits are ignored.
- The backtest uses the final schedule, including games that were moved after the week began.

## Data

Box scores and schedules come from [SportsDataverse](https://github.com/sportsdataverse/hoopR-nba-data) (CC BY 4.0), which collects them from ESPN every day.

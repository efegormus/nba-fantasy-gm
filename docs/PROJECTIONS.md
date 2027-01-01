# Projections

In a category league, points per game is the wrong question. What matters is how many of the nine categories you win each week. This part projects every player's coming games, turns them into categories, and checks the result against weeks that had not been played yet.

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

Everything here is in [`results/backtest.json`](../results/backtest.json). The numbers change as the season goes on.

## Win chances for a real roster

The commands judge a trade for an average team. The GM Workspace knows every roster, so it compares projected team totals and turns each gap into a chance of winning. How far such gaps usually miss was measured on 2025-26 and then checked on 2026-27:

| Chance given | How often it was right |
|---|---|
| 55% | 55% |
| 65% | 66% |
| 75% | 75% |
| 85% | 85% |
| 95% | 94% |

**A week gets clearer as it is played.** The chances in a running matchup use what both rosters already produced, and a miss that shrinks by day. The size was measured on 2025-26. Checked on 2026-27, between random teams:

| Morning of | Mo | Tu | We | Th | Fr | Sa | Su |
|---|---|---|---|---|---|---|---|
| Categories called right | 73% | 77% | 80% | 83% | 86% | 89% | 92% |

## The rest of the season

The league view plays the season 10,000 times. Every team starts from what its roster should produce each week, and misses it the way rosters really do. Two things matter and were measured on 2025-26: categories move together (the misses of points and rebounds correlate at 0.74), and a miss partly stays with a team for weeks, because an injury does not end on Sunday.

Checked on 2024-25, which was not used for any setting, with 160 made-up leagues whose rosters stay together:

| Forecast | Chance given | How often it happened |
|---|---|---|
| Playoffs | 5% | 5% |
| | 37% | 35% |
| | 63% | 62% |
| | 91% | 92% |
| Title | 5% | 7% |
| | 16% | 15% |
| | 33% | 25% |

**Title favourites are still trusted a little too much**, and a champion is hard to name: on average the forecast is only a little better than giving all twelve teams the same chance. Real managers also change their rosters, which no replay can show, so real seasons are less certain than this.

A player who is out without a date is taken to be back after four weeks. Once the playoffs have begun, only the places in each category are shown.

## Giving up a category

Many managers "punt": they give up a category to be stronger in the others. To see whether it pays, made-up teams were followed through two real seasons. Each made its best three moves (trades the partner comes out about even in, or pickups), once with all nine categories in mind and once for each of its four weakest given up. The plan that looked best was compared with the balanced one in what both rosters did over the next eight weeks.

| Season | Teams | Gained when balanced | Gained when giving one up | Difference |
|---|---|---|---|---|
| 2025-26 | 384 | 0.14 | 0.15 | +0.01 (standard error 0.02) |
| 2024-25 | 382 | 0.30 | 0.26 | -0.05 (standard error 0.02) |

Gains are categories a week. **Giving up a category did not win more than staying balanced**, so the coach never recommends it. He shows what it costs and leaves the choice to you. Two things this test cannot show: rosters drafted for a punt from the start, and leagues where only winning the week counts.

**Trades are close to zero-sum.** In a test league drafted from real players, 1.3% of 22,308 one-for-one swaps helped both teams, and the best of them added less than 0.04 categories a week to the side that gained less. The analyzer therefore also lists swaps that cost the partner at most 0.05.

## Limits

- There is no injury report. The tool only sees that a player has stopped playing, not when he will be back.
- Positions, daily lineup limits and opponents are ignored. A bench player's games count in full, which flatters players on busy nights.
- The backtest uses the final schedule, including games that were moved after the week began.

## Data

Box scores and schedules come from [SportsDataverse](https://github.com/sportsdataverse/hoopR-nba-data) (CC BY 4.0), which collects them from ESPN every day.

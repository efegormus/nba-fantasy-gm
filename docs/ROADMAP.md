# Roadmap

The goal is an assistant for Yahoo 9-category leagues that answers "should I take this trade?" in plain words and never makes up a number.

**The rule behind the design:** the language model chooses what to look up and explains the result. Every figure comes from tested code. That makes answers checkable, which is what makes evaluation possible.

## Week 1: numbers worth trusting

- [x] Box scores and schedule, updated daily
- [x] Projections for the stats behind all nine categories
- [x] Value in categories per week, with punting
- [x] Trades, including uneven ones
- [x] A backtest on a season that was not used for tuning
- [ ] Save your roster and your opponent's in a file, and judge trades for your team instead of an average one

**Done when** the projection calls more categories right than the season average on unseen weeks.

## Week 2: an agent that uses them

- [ ] Expose `rank`, `player` and `trade` as tools with typed inputs and clear errors
- [ ] A short agent loop written by hand, before reaching for a framework: call the model, run its tools, stop after a fixed number of steps
- [ ] Any provider with an OpenAI-compatible API, including a local model
- [ ] Save every run as a trace: messages, tool calls, tokens, time

**Done when** it answers "I am losing blocks and steals this week, who should I pick up?" from tool results alone.

## Week 3: evaluation

- [ ] About 60 questions whose right answers are computed from the data: lookups, trades, punting, ambiguous names, and questions it should refuse
- [ ] Automatic checks: right tool, right inputs, right conclusion, and every number in the answer present in a tool result
- [ ] Compare at least two models and two prompts, with intervals, on accuracy, cost and time
- [ ] A small set that runs on every pull request with recorded model replies, so it is free and repeatable

**Done when** a prompt change that makes answers worse fails a check.

## Week 4: ship it

- [ ] Read rosters and matchups from Yahoo instead of a file
- [ ] FastAPI service with streaming replies, and a one-page web app
- [ ] Docker image, request limits, and a cap on spending per day
- [ ] Injury news with retrieval: cited, dated, and measured with the same evaluation
- [ ] Write up what failed and what fixed it

**Done when** someone else in the league can use it from a link.

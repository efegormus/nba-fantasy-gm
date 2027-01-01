# Roadmap

The goal is an assistant that answers "should I take this trade?" in plain words and never makes up a number.

**The rule behind the design:** the language model chooses what to look up and explains the result. Every figure comes from tested code. That makes answers checkable, which is what makes evaluation possible.

## Week 1: numbers worth trusting

- [x] Box scores and schedule, updated daily
- [x] Projections, with a backtest on a season that was not used for tuning
- [x] Trades, including uneven ones
- [ ] Save a roster in a file, so commands know your team and who is free

**Done when** the projection beats the season average on unseen weeks.

## Week 2: an agent that uses them

- [ ] Expose `rank`, `player` and `trade` as tools with typed inputs and clear errors
- [ ] A short agent loop written by hand, before reaching for a framework: call the model, run its tools, stop after a fixed number of steps
- [ ] Any provider with an OpenAI-compatible API, including a local model
- [ ] Save every run as a trace: messages, tool calls, tokens, time

**Done when** it answers a two-step question such as "who should I drop to pick up X?" from tool results alone.

## Week 3: evaluation

- [ ] About 60 questions whose right answers are computed from the data, in four groups: lookup, trade, ambiguous names, and questions it should refuse
- [ ] Automatic checks: right tool, right inputs, right conclusion, and every number in the answer present in a tool result
- [ ] Compare at least two models and two prompts, with intervals, on accuracy, cost and time
- [ ] A small set that runs on every pull request with recorded model replies, so it is free and repeatable

**Done when** a prompt change that makes answers worse fails a check.

## Week 4: ship it

- [ ] FastAPI service with streaming replies, and a one-page web app
- [ ] Docker image, request limits, and a cap on spending per day
- [ ] Injury news with retrieval: cited, dated, and measured with the same evaluation
- [ ] Write up what failed and what fixed it

**Done when** someone else can use it from a link.

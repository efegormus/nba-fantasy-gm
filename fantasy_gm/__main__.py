"""Command line: python -m fantasy_gm rank | player | trade | backtest"""
import argparse
import datetime
import json
import sys

from . import backtest
from .data import load
from .project import project
from .trade import TRADE_DAYS, find, weigh


def show_rank(players, top):
    print(f"{'':>3} {'player':<26}{'team':<6}{'points/game':>11}{'games':>7}{'chance':>8}{'total':>7}")
    for place, p in enumerate(players.head(top).itertuples(), 1):
        print(f"{place:>3} {p.player:<26}{p.team:<6}{p.ppg:>11.1f}{p.games:>7}{p.chance:>8.0%}{p.total:>7.0f}")


def show_player(p, days):
    print(f"{p['player']} ({p['team']}, {p['position']})")
    print(f"  this season   {p['average']:.1f} points per game in {p['played']} games, last played {p['last_played'].date()}")
    print(f"  projection    {p['ppg']:.1f} points per game")
    print(f"  next {days} days   {p['games']} games, {p['chance']:.0%} chance to play each, {p['total']:.0f} points in all")


def show_trade(result):
    for label, side in (("You give", result["giving"]), ("You get", result["getting"])):
        print(label)
        for p in side:
            print(f"  {p['player']:<26}{p['total']:>6.0f} points  ({p['games']} games, {p['chance']:.0%} chance to play each)")
        fillers = result["fillers"] if label == "You get" else -result["fillers"]
        if fillers > 0:
            print(f"  {fillers} free agent(s){'':<11}{fillers * result['free_agent']:>6.0f} points")
    gain = result["gain"]
    print(f"Over four weeks you {'gain' if gain >= 0 else 'lose'} about {abs(gain):.0f} points.")
    if result["confidence"]:
        print(f"Chance that the better side really ends up ahead: {result['confidence']:.0%}.")
    for p in result["giving"] + result["getting"]:
        if p["chance"] < 0.5:
            print(f"Check the injury news on {p['player']}: he has missed most of his team's latest games.")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="fantasy_gm", description="Fantasy basketball projections and trades.")
    today = datetime.date.today()
    parser.add_argument("--date", type=datetime.date.fromisoformat, default=today, help="first day to project, default today")
    parser.add_argument("--refresh", action="store_true", help="download this season's latest games first")
    commands = parser.add_subparsers(dest="command", required=True)
    rank = commands.add_parser("rank", help="best players over the coming days")
    rank.add_argument("--days", type=int, default=7)
    rank.add_argument("--top", type=int, default=20)
    player = commands.add_parser("player", help="one player's projection")
    player.add_argument("name")
    player.add_argument("--days", type=int, default=7)
    trade = commands.add_parser("trade", help="weigh up a trade over four weeks")
    trade.add_argument("--give", nargs="+", required=True, metavar="NAME")
    trade.add_argument("--get", nargs="+", required=True, metavar="NAME")
    commands.add_parser("backtest", help="replay past seasons and write results/backtest.json")
    args = parser.parse_args(argv)

    if args.command == "backtest":
        print(json.dumps(backtest.run(), indent=2))
        return 0
    try:
        games, schedule = load(refresh=args.refresh)
        latest = games["date"].max().date()
        if (args.date - latest).days > 2:
            print(f"The latest game in the data is from {latest}. Add --refresh before the command to update it.", file=sys.stderr)
        if args.command == "trade":
            show_trade(weigh(project(games, schedule, args.date, TRADE_DAYS), args.give, args.get))
        else:
            players = project(games, schedule, args.date, args.days)
            if args.command == "rank":
                show_rank(players, args.top)
            else:
                show_player(find(players, args.name), args.days)
    except (LookupError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Command line: python -m fantasy_gm rank | player | trade | backtest"""

import argparse
import datetime
import json
import sys

from . import backtest
from .categories import CATEGORIES
from .data import load
from .project import project, values
from .trade import TRADE_DAYS, find, weigh


def show_rank(players, table, top):
    shown = [c for c in CATEGORIES if c in table]
    print(
        f"{'':>3} {'player':<26}{'team':<6}{'games':>5}{'chance':>8}{'value':>7}  "
        + "".join(f"{c:>6}" for c in shown)
    )
    for place, (player_id, row) in enumerate(table.head(top).iterrows(), 1):
        p = players.loc[player_id]
        cells = "".join(f"{row[c]:>6.2f}" for c in shown)
        print(
            f"{place:>3} {p['player']:<26}{p['team']:<6}{p['games']:>5}{p['chance']:>8.0%}{row['value']:>7.2f}  {cells}"
        )
    print(
        "\nvalue: categories per week added to an average team. The columns split it by category."
    )


def show_player(p, row, place, days):
    print(f"{p['player']} ({p['team']}, {p['position']}), number {place} over the next {days} days")
    print(
        f"  {p['games']} games, {p['chance']:.0%} chance to play each. Last played {p['last_played'].date()}.\n"
    )
    print(f"  {'':<8}{'season average':>15}{'projection':>12}{'value':>8}")
    made = {"FG%": ("fgm", "fga"), "FT%": ("ftm", "fta")}
    for category in [c for c in CATEGORIES if c in row]:
        if category in made:
            top, bottom = made[category]
            cells = [
                f"{p[top + end] / p[bottom + end]:.1%}" if p[bottom + end] else "-"
                for end in ("_avg", "_pg")
            ]
        else:
            cells = [f"{p[category.lower() + end]:.1f}" for end in ("_avg", "_pg")]
        print(f"  {category:<8}{cells[0]:>15}{cells[1]:>12}{row[category]:>8.2f}")
    print(f"  {'total':<35}{row['value']:>8.2f}")


def show_trade(result):
    for label, side, fillers in (
        ("You give", result["giving"], -result["fillers"]),
        ("You get", result["getting"], result["fillers"]),
    ):
        print(label)
        for p in side:
            print(f"  {p['player']:<26}{p['games']} games, {p['chance']:.0%} chance to play each")
        if fillers > 0:
            print(f"  {fillers} free agent{'s' if fillers > 1 else ''}")
    print("\nChange in your chance of winning each category in an even week")
    for category, change in result["change"].items():
        print(
            f"  {category:<6}{change:>+6.0%}  {('+' if change > 0 else '-') * round(abs(change) * 50)}"
        )
    gain = result["gain"]
    print(
        f"\nIn all you {'gain' if gain >= 0 else 'lose'} about {abs(gain):.2f} categories per week over the next four weeks."
    )
    if result["confidence"]:
        print(f"Chance that the better side really ends up ahead: {result['confidence']:.0%}.")
    for p in result["giving"] + result["getting"]:
        if p["chance"] < 0.5:
            print(
                f"Check the injury news on {p['player']}: he has missed most of his team's latest games."
            )


def category(name):
    wanted = name.upper()
    if wanted not in CATEGORIES:
        raise argparse.ArgumentTypeError(f"{name} is not one of {', '.join(CATEGORIES)}")
    return wanted


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="fantasy_gm", description="Projections and trades for 9-category fantasy basketball."
    )
    today = datetime.date.today()
    parser.add_argument(
        "--date",
        type=datetime.date.fromisoformat,
        default=today,
        help="first day to project, default today",
    )
    parser.add_argument(
        "--refresh", action="store_true", help="download this season's latest games first"
    )
    punting = argparse.ArgumentParser(add_help=False)
    punting.add_argument(
        "--punt",
        nargs="+",
        type=category,
        default=[],
        metavar="CATEGORY",
        help="categories you have given up on",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    rank = commands.add_parser("rank", parents=[punting], help="best players over the coming days")
    rank.add_argument("--days", type=int, default=7)
    rank.add_argument("--top", type=int, default=20)
    player = commands.add_parser(
        "player", parents=[punting], help="one player, category by category"
    )
    player.add_argument("name")
    player.add_argument("--days", type=int, default=7)
    trade = commands.add_parser("trade", parents=[punting], help="weigh up a trade over four weeks")
    trade.add_argument("--give", nargs="+", required=True, metavar="NAME")
    trade.add_argument("--get", nargs="+", required=True, metavar="NAME")
    commands.add_parser("backtest", help="replay past seasons and write results/backtest.json")
    args = parser.parse_args(argv)

    if args.command == "backtest":
        print(json.dumps(backtest.run(), indent=2))
        return 0
    if len(set(args.punt)) == len(CATEGORIES):
        parser.error("you cannot punt every category")
    try:
        games, schedule = load(refresh=args.refresh)
        latest = games["date"].max().date()
        if (args.date - latest).days > 2:
            print(
                f"The latest game in the data is from {latest}. Add --refresh before the command to update it.",
                file=sys.stderr,
            )
        if args.command == "trade":
            show_trade(
                weigh(
                    project(games, schedule, args.date, TRADE_DAYS), args.give, args.get, args.punt
                )
            )
            return 0
        players = project(games, schedule, args.date, args.days)
        table = values(players, args.days, args.punt)
        if args.command == "rank":
            show_rank(players, table, args.top)
        else:
            found = find(players, args.name)
            show_player(
                found, table.loc[found.name], table.index.get_loc(found.name) + 1, args.days
            )
    except (LookupError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

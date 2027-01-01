"""Find players by name and weigh up a trade."""
import difflib
import math
import unicodedata

ROSTERED = 10 * 13  # ESPN's default: 10 teams with 13 players each
TRADE_DAYS = 28  # trades are judged over four weeks
# How fast confidence grows with the gap in a one-for-one trade. Fitted by backtest.py on 2025-26.
GAP_SLOPE = 0.00596


def simplify(name):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return plain.lower().replace(".", "").replace("'", "").replace("-", " ").strip()


def find(players, name):
    """The one player meant by name. Refuses to guess when several fit."""
    names = players["player"].map(simplify)
    wanted = simplify(name)
    hits = players[names == wanted]
    if hits.empty and wanted:
        hits = players[names.map(lambda full: set(wanted.split()) <= set(full.split()))]
    if len(hits) == 1:
        return hits.iloc[0]
    if len(hits) > 1:
        raise LookupError(f"'{name}' could be {', '.join(hits['player'])}")
    close = set(difflib.get_close_matches(wanted, list(names), n=3))
    hint = f" Did you mean {', '.join(players.loc[names.isin(close), 'player'])}?" if close else ""
    raise LookupError(f"nobody called '{name}' has played this season.{hint}")


def weigh(players, give, get):
    """Compare both sides. The side with fewer players fills its empty spots from free agency."""
    giving, getting = [find(players, n) for n in give], [find(players, n) for n in get]
    ids = [p.name for p in giving + getting]
    if len(set(ids)) < len(ids):
        raise LookupError("the same player appears twice in this trade")
    ranked = players["total"].sort_values(ascending=False)
    free_agent = ranked.iloc[min(ROSTERED, len(ranked) - 1)]
    spots = max(len(giving), len(getting))
    sides = [sum(p["total"] for p in side) + (spots - len(side)) * free_agent for side in (giving, getting)]
    gain = sides[1] - sides[0]
    return {
        "giving": giving,
        "getting": getting,
        "free_agent": free_agent,
        "fillers": len(giving) - len(getting),  # positive: you pick up that many free agents
        "gain": gain,
        "confidence": 1 / (1 + math.exp(-GAP_SLOPE * abs(gain))) if spots == 1 else None,
    }

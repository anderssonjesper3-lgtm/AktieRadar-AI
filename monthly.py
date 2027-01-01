"""Forward paper portfolios. Each input must be recorded before its execution."""

from collections import defaultdict
from datetime import date
import math
import json
import sys


def valid(x):
    return isinstance(x, (float, int)) and math.isfinite(x) and x > 0


def order(price, budget, fixed=0, rate=0):
    if not valid(price) or min(budget, fixed, rate) < 0:
        raise ValueError("Ogiltigt belopp")
    units = max(0, math.floor((budget - fixed) / (price * (1 + rate))))
    return units, units * price * (1 + rate) + (fixed if units else 0)


def replay(events, top=5, deposit=1000, fixed=0, rate=0):
    if not valid(deposit) or not isinstance(top, int) or top < 1:
        raise ValueError("Ogiltig strategi")
    shares = defaultdict(float)
    cash = index_units = 0
    history = []
    previous = None
    for event in events:
        snapshot = event["signal"]
        day = date.fromisoformat(event["day"])
        recorded = date.fromisoformat(snapshot["date"])
        if recorded >= day or (day - recorded).days > 31:
            raise ValueError("Beslut måste föregå affär med 1–31 dagar")
        if previous and (
            recorded < previous
            or (day.year - previous.year) * 12 + day.month - previous.month != 1
        ):
            raise ValueError("Kontrollera månadsordning")
        previous = day
        prices = event["sek"]
        benchmark = event["total_index_sek"]
        if not valid(benchmark):
            raise ValueError("Index saknas")
        index_units += deposit / benchmark
        cash += deposit
        trades = {}
        for k, q in list(shares.items()):
            # Net dividend per old share, then split. Explicit treatment of exits.
            factor = event.get("split", {}).get(k, 1)
            if not valid(factor):
                raise ValueError("Felaktig split")
            cash += q * event.get("dividend", {}).get(k, 0)
            shares[k] *= factor
            if k in event.get("exit", {}):
                cash += shares.pop(k) * event["exit"][k]
        picks = snapshot["ranking"][:top]
        if len(set(picks)) != len(picks):
            raise ValueError("Dubbla bolag")
        budget = cash / top
        for k in picks:
            if k in event.get("exit", {}):
                continue
            qty, cost = order(prices[k], budget, fixed, rate)
            if qty:
                shares[k] += qty
                trades[k] = qty
                cash -= cost
        if any(not valid(prices.get(k)) for k in shares):
            raise ValueError("Innehav saknar kurs")
        value = cash + sum(q * prices[k] for k, q in shares.items())
        history.append(
            dict(
                day=event["day"],
                cash=cash,
                value=value,
                index=index_units * benchmark,
                trades=trades,
                shares=dict(shares),
                paid=deposit * (len(history) + 1),
            )
        )
    return history


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        events = json.load(f)
    print(json.dumps(replay(events), indent=2))

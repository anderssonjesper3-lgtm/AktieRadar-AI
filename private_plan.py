"""Offline allocation experiment. Never upload holdings to Actions."""

import json, sys
from monthly import order, valid


def exposures(positions):
    total = {}
    for p in positions:
        if p["value"] < 0:
            raise ValueError("Negativ position")
        weights = p.get("weights", {})
        if any(w < 0 for w in weights.values()) or sum(weights.values()) > 1.000001:
            raise ValueError("Kontrollera vikter")
        for key, w in weights.items():
            total[key] = total.get(key, 0) + p["value"] * w
        total["okänd"] = total.get("okänd", 0) + p["value"] * max(
            0, 1 - sum(weights.values())
        )
    return total


def allocate(positions, deposit, limits):
    """Fill the largest SEK gaps first, respect direct + fund exposure limits."""
    if (
        not valid(deposit)
        or not positions
        or any(not 0 <= p["target"] <= 1 for p in positions)
        or abs(sum(p["target"] for p in positions) - 1) > 1e-6
    ):
        raise ValueError("Kontrollera insättning och målandelar")
    if len(set(p["id"] for p in positions)) != len(positions):
        raise ValueError("Dubblett")
    if any(not 0 <= v <= 1 for v in limits.values()):
        raise ValueError("Felaktig gräns")
    seen = exposures(positions)
    base = sum(p["value"] for p in positions) + deposit
    left = deposit
    buys = {}
    for p in sorted(
        positions, key=lambda p: p["target"] * base - p["value"], reverse=True
    ):
        if p.get("blocked") or p.get("leveraged"):
            continue
        budget = min(left, max(0, p["target"] * base - p["value"]))
        w = p.get("weights", {})
        for issuer, limit in limits.items():
            # Treat unidentified portions as potential exposure to each capped issuer.
            added = w.get(issuer, 0) + max(0, 1 - sum(w.values()))
            if added > 0:
                budget = min(
                    budget,
                    max(
                        0, (limit * base - seen.get(issuer, 0) - seen["okänd"]) / added
                    ),
                )
        if p.get("whole"):
            _, budget = order(p["price"], budget)
        if budget > 0:
            buys[p["id"]] = budget
            left -= budget
            for key, amt in exposures([dict(value=budget, weights=w)]).items():
                seen[key] = seen.get(key, 0) + amt
    return dict(
        purchases=buys, cash=left, weights={k: v / base for k, v in seen.items()}
    )


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        print(json.dumps(allocate(**json.load(f)), indent=2))


def commodity(near, far, days, stock, last_stock, production, demand, fee):
    """Annualised curve slope, physical supply gap and inventory change."""
    if (
        not all(
            valid(x) for x in (near, far, days, stock, last_stock, production, demand)
        )
        or not 0 <= fee < 1
    ):
        raise ValueError("Kontrollera enhet och giltighet")
    return dict(
        curve=(far / near) ** (365 / days) - 1,
        inventory=stock / last_stock - 1,
        balance=production / demand - 1,
        annual_fee=fee,
    )

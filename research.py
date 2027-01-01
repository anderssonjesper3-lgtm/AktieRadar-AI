"""Public research layer, no personal data."""

from statistics import median
import datetime as dt
from evidence import evidence
import peers
from valuation import scenario, pct


def compare(folder, name, a, parse):
    output = {}
    for symbol in peers.PEERS.get(name, []):
        try:
            rows, meta = parse(
                peers.file(folder, symbol).read_text(), peers.path(symbol)
            )
            period = dt.datetime.strptime(meta["lastTrailingDate"], "%b %d, %Y").date()
            delta = (dt.date.fromisoformat(max(a["quarters"])) - period).days
            if abs(delta) > 100 or period > dt.date.today():
                continue
            output[symbol] = dict(
                roi=rows["TTM"]["roic"], period=str(period), url=peers.url(symbol)
            )
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return output


def moat(rows):
    if len(rows) < 5 or any(r.get("revenue", 0) <= 0 for r in rows):
        return {}
    margins = [r["gp"] / r["revenue"] for r in rows if "gp" in r]
    if len(margins) < 5 or min(margins) >= 1:
        return {}
    return dict(range=max(margins) - min(margins), change=margins[-1] - margins[0])


def stress(a):
    v = a["valuation"]
    if "blocked" in v:
        return {}
    # Scenario range on the equity component only, not a measured risk premium.
    w = v["wacc"]
    bridge = a["metrics"]["ev"] / a["metrics"]["marketcap"]
    growth = a["review"].get("test_growth")
    if growth is None:
        return {}
    penalty = 0.02 * (1 - v["debt_weight"])
    values = [
        scenario(v["fcff_yield"], bridge, r, growth)["value_price"]
        for r in [w, w + penalty]
    ]
    return dict(wacc_shift=penalty, base=values[0], higher=values[1])


def analyse(folder, result, parse, factors):
    eligible = [n for n, a in result.items() if "score" in a]
    for n, a in result.items():
        if "sector" in a:
            continue
        d = a["research"] = dict(evidence=evidence(n, a), peer={}, moat={}, stress={})
        if "blocked" in a["review"]:
            continue
        d["moat"] = moat([a["annual"][k] for k in sorted(a["annual"])[-5:]])
        d["peer"] = compare(folder, n, a, parse)
        d["stress"] = stress(a)
        if len(d["peer"]) >= 2 and a["metrics"].get("roic") is not None:
            d["gap"] = a["metrics"]["roic"] - median(
                x["roi"] for x in d["peer"].values()
            )
    for name in eligible:
        a = result[name]
        a["research"]["ranks"] = {}
        for omit in factors:

            def points(n):
                return sum(
                    (result[n]["metrics"][k] > result[o]["metrics"][k])
                    + 0.5 * (result[n]["metrics"][k] == result[o]["metrics"][k])
                    for k in factors
                    if k != omit
                    for o in eligible
                    if o != n
                )

            ordered = sorted(eligible, key=lambda n: (-points(n), n))
            a["research"]["ranks"][omit] = ordered.index(name) + 1


def section(result):
    lines = [
        "",
        "## Konkurrenskraft och känslighet",
        "",
        "ROIC jämförs med två utvalda bolag. Marginalspann avser bruttomarginal under fem år. Platsintervallet visar effekten av att utelämna ett urvalsmått i taget. Högre avkastningskrav avser +2 procentenheter på eget kapital, allt annat lika. Värden anges per 100 i pris.",
        "",
        "|Bolag|ROIC mot jämförelsegrupp|Marginalspann|Platsintervall|Bas → högre krav|",
        "|---|---:|---:|---:|---:|",
    ]
    notes = []
    for n, a in result.items():
        if "research" not in a:
            continue
        d = a["research"]
        x = d["stress"]
        ranks = list(d.get("ranks", {}).values())
        spread = lambda v: "–" if v is None else f"{100*v:.1f} pp"
        lines.append(
            "|"
            + "|".join(
                [
                    n,
                    spread(d.get("gap")),
                    spread(d["moat"].get("range")),
                    f"{min(ranks)}–{max(ranks)}" if ranks else "–",
                    f"{100*x['base']:.0f} → {100*x['higher']:.0f}" if x else "–",
                ]
            )
            + "|"
        )
        notes += ["", f"### {n}", ""] + ["- " + v for v in d["evidence"]]
        if d["peer"]:
            notes += [
                "- ROIC · "
                + pct(a["metrics"].get("roic"))
                + " jämfört med "
                + ", ".join(
                    f"[{k}]({v['url']}) {pct(v['roi'])} ({v['period']})"
                    for k, v in d["peer"].items()
                )
            ]
    return (
        lines
        + [
            "",
            "Rapportnoteringarna nedan är manuellt källgranskade för angivna perioder. De påverkar inte urvalspoängen.",
        ]
        + notes
    )

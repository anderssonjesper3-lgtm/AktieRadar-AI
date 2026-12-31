"""Research only. Enterprise flows in reporting currency, equity priced at 1."""
from statistics import median
from datetime import datetime


CASES = {"Stress": (-.05, .02), "Bas": (.05, 0), "Stark": (.12, -.01)}
TERMINAL = .02


def multiple(g, rate, terminal=TERMINAL):
    if not (-1 < g and rate > terminal >= 0):
        raise ValueError("Ogiltig tillväxt eller ränta")
    x = (1 + g) / (1 + rate)
    residual = x**5 * (1 + terminal) / (rate - terminal)
    total = sum(x**t for t in range(1, 6)) + residual
    return total, residual / total


def implied(y, wacc):
    lo, hi = -.8, 1.
    if not y * multiple(lo, wacc)[0] <= 1 <= y * multiple(hi, wacc)[0]:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if y * multiple(mid, wacc)[0] > 1:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def scenario(y, ev_to_equity, rate, growth):
    factor, share = multiple(growth, rate)
    # Current EV/equity includes the market's existing bridge (cash, debt etc).
    relative = 1 + (y * factor - 1) * ev_to_equity
    return dict(value_price=relative, terminal_share=share, wacc=rate,
                margin=1 - 1 / relative if relative > 0 else None,
                growth=growth)


def assess(a):
    if "sector" in a:
        return {"blocked": "Separat sektormodell, se 8.3"}
    if a["kind"] == "bank" and a["metrics"].get("pb") and a["metrics"]["pb"]>0:
        return {"blocked":"Kontrollera CET1, kreditförluster och uthållig ROE",
                "required_roe": TERMINAL + a["metrics"]["pb"]*(.10-TERMINAL)}
    if a["issues"]:
        return {"blocked": ", ".join(a["issues"])}
    try:
        return calculate(a)
    except (ValueError, KeyError, ZeroDivisionError, TypeError) as e:
        return {"blocked": str(e)}


def calculate(a):
    if a["kind"] != "standard":
        raise ValueError("Sektormodell krävs")
    t, m = a["ttm"], a["metrics"]
    periods = [datetime.strptime(a["source"][k]["lastTrailingDate"], "%b %d, %Y").date()
               for k in ("income-statement", "balance-sheet", "cash-flow-statement", "ratios")]
    if len(set(periods)) != 1 or str(periods[0]) != max(a["quarters"]):
        raise ValueError("Olika rapportperioder")
    if min(t["ebit"], t["unleveredFCF"], m["evebit"], m["ev"], m["marketcap"]) <= 0:
        raise ValueError("Ej positivt rörelseresultat, företagsvärde eller FCFF")
    # Translate EV via its own multiple, never mix listing and reporting currencies.
    ev = t["ebit"] * m["evebit"]
    bridge = m["ev"] / m["marketcap"]
    equity = ev / bridge
    debt = t["debt"]
    tax = t["taxrate"]
    if debt < 0 or not 0 <= tax <= .5:
        raise ValueError("Kontrollera skatt/skuld")
    kd = abs(t["interestExpense"]) / debt if debt else 0
    if kd > .20 or (debt and not kd):
        raise ValueError("Kontrollera skuldräntan")
    weight = debt / (debt + equity)
    ke = .10
    wacc = (1 - weight) * ke + weight * kd * (1 - tax)
    if wacc <= TERMINAL + .015:
        raise ValueError("För liten räntemarginal")
    hist = [a["annual"][d] for d in sorted(a["annual"], reverse=True)[:5]]
    if len(hist) < 5:
        raise ValueError("Behöver fem år")
    profits = sum(r["netinc"] for r in hist)
    cash = sum(r["ncfo"] for r in hist)
    yields = [r["unleveredFCF"]/r["ebit"] for r in hist if r["ebit"] > 0]
    if len(yields) < 3:
        raise ValueError("Otillräcklig historik med positiv EBIT")
    normalized = median(yields) / m["evebit"]
    y = t["unleveredFCF"] / ev
    if normalized <= 0 or not .33 <= y/normalized <= 3:
        raise ValueError("Avvikande FCFF/EBIT mot femårshistoriken. Granska investeringar och rörelsekapital")
    cases = {k: scenario(y, bridge, wacc + delta, g) for k,(g,delta) in CASES.items()}
    alt = scenario(normalized, bridge, wacc, .05) if normalized > 0 else None
    checks = []
    if profits <= 0 or cash < profits:
        checks.append("Granska resultatomvandling till kassa")
    if not alt or (alt["value_price"]-1)*(cases["Bas"]["value_price"]-1) < 0:
        checks.append("Känslig för kassaflödesbas")
    if cases["Bas"]["terminal_share"] > .75:
        checks.append("Över 75 % terminalvärde")
    if t["ebit"] < 3 * (abs(t.get("interestExpense",0)) + .02*debt):
        checks.append("Räntetäckning under 3 vid +2 procentenheter")
    # Separate price paths on equity FCF, no reinvested distributions.
    prices = {}
    if m.get("pfcf") and m["pfcf"] > 0:
        exit_multiple = median([m["pfcf"], 1/(ke-TERMINAL)*(1+TERMINAL)])
        for k,(g,_) in CASES.items():
            prices[k] = {}
            for h in (3,5,10):
                end = (1+g)**min(h,5)*(1+TERMINAL)**max(0,h-5)
                prices[k][h] = (end*exit_multiple/m["pfcf"])**(1/h)-1
    return dict(period=str(periods[0]), wacc=wacc, cost_equity=ke, cost_debt=kd,
                debt_weight=weight, cash_conversion=cash/profits if profits>0 else None,
                fcff_yield=y, normalized_yield=normalized, normalized=alt, required_growth=implied(y,wacc),
                scenarios=cases, price_cagr=prices, checks=checks)


def pct(v):
    return "–" if v is None else f"{100*v:.1f} %".replace(".",",")


def section(result):
    lines = ["", "## 8.1 · Stresstest av priset", "",
             "Värde per 100 i marknadspris. Krav är årlig FCFF-tillväxt under fem år för att motivera priset. Historik använder femårsmedianen för kassaflöde per EBIT i basfallet.",
             "", "|Bolag|WACC|Stress|Bas|Stark|Historik|Krav|Säkerhetsmarginal i bas|",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    notes = []
    def val(case):
        if not case:return "–"
        return str(round(case["value_price"]*100)) if case["value_price"]>0 else "≤0"
    for name,a in result.items():
        v = a['valuation']
        if 'blocked' in v:
            notes.append(f"- {name} · {v['blocked']}")
            if "required_roe" in v:
                notes.append("- Bankens indikativa ROE-krav vid 10 % avkastningskrav och 2 % tillväxt är "+pct(v["required_roe"])+". Bokförd ROE är "+pct(a["metrics"].get("roe"))+".")
            continue
        cases = v["scenarios"]
        lines.append("|"+"|".join([name,pct(v["wacc"]),*[val(c) for c in cases.values()],
            val(v["normalized"]),pct(v["required_growth"]),pct(cases["Bas"]["margin"])])+"|")
        if v['checks']: notes.append("- "+name+" · "+", ".join(v["checks"]))
    lines += ["","### Illustrativa årliga kursförändringar i basfallet","","Separat P/FCF-test utan utdelning eller valutaeffekt. Se antagandena i README.","","|Bolag|3 år|5 år|10 år|","|---|---:|---:|---:|"]
    for name,a in result.items():
        path=a["valuation"].get("price_cagr",{}).get("Bas")
        if path:
            lines.append("|"+name+"|"+"|".join(pct(path[h]) for h in (3,5,10))+"|")
    return lines+["","### Kontrollpunkter",""]+notes

"""Secondary research checks. Never add correlated inputs to the screen score."""
from statistics import median
from valuation import scenario, pct


def capital(row):
    return row["equity"] + row["debt"] - row["cashneq"]


def incremental(rows):
    # Compare two-year averages, to limit the effect of a single exceptional year.
    try:
        base = sum(map(capital, rows[:2]))
        end = sum(map(capital, rows[-2:]))
        change = end - base
        if base <= 0 or change <= .10 * base:
            return None
        return .75 * (sum(r["ebit"] for r in rows[-2:]) -
                      sum(r["ebit"] for r in rows[:2])) / change
    except KeyError:
        return None


def coverage(t):
    try:
        if t["revenue"] <= 0 or t["debt"] < 0:
            return None
        cost = abs(t["interestExpense"]) + .02 * t["debt"]
        stressed = .9 * (t["ebit"] - .03 * t["revenue"])
        return stressed / cost if cost > 0 else None
    except KeyError:
        return None


def resilience(a):
    blockers = [i for i in a["issues"] if i not in ("saknar yield_fcf", "saknar yield_ebit")]
    if blockers:
        return {"blocked": ", ".join(a["issues"])}
    dates = sorted(a["annual"])[-5:]
    rows = [a["annual"][d] for d in dates]
    if len(rows) < 5 or any(r.get("revenue", 0) <= 0 or "ebit" not in r for r in rows):
        return {"blocked": "Fem fullständiga årsresultat saknas"}
    margins = [r["ebit"]/r["revenue"] for r in rows]
    low = min(margins)
    change = margins[-1] - median(margins[:-1])
    growth = (rows[-1]["revenue"]/rows[0]["revenue"])**.25 - 1
    rnd = rows[-1].get("rnd")
    roi = incremental(rows)
    cover = coverage(a["ttm"])
    v = a["valuation"]
    notes = []
    review = dict(years=dates, sales_cagr=growth, margin_floor=low,
                  margin_change=change, incremental_return=roi, coverage=cover,
                  research_share=None if rnd is None else rnd/rows[-1]["revenue"],
                  questions=notes)
    if change < -.02:
        notes.append("Marginalen ligger mer än två procentenheter under tidigare median. Kontrollera kostnader och prispress.")
    if change > .05:
        notes.append("Marginalen ligger mer än fem procentenheter över tidigare median. Hur mycket är tillfälligt?")
    if roi is None:
        notes.append("Kapitalökningen är liten, negativ eller okänd. Kontrollera återköp och förvärv.")
    elif v.get("wacc") is not None and roi < v["wacc"]:
        notes.append("Avkastningen på tillkommande kapital understiger modellens kapitalkostnad. Granska förvärv och investeringsbehov.")
    if cover is None:
        notes.append("Ränteunderlag saknas eller är otillräckligt.")
    elif cover < 3:
        notes.append("Räntetäckningen faller under 3 gånger i stress. Kontrollera förfall och räntesäkringar.")
    if rnd is None:
        notes.append("Separat FoU-post saknas. Kontrollera även aktiverad utveckling.")
    else:
        notes.append("Vilka nya produkter har bidragit till försäljningen i förhållande till FoU-kostnaden?")
    if "blocked" in v:
        notes.append(v["blocked"])
        return review
    # Change one input at a time, then combine conservative assumptions.
    rate = v["wacc"]
    bridge = a["metrics"]["ev"]/a["metrics"]["marketcap"]
    y = v["fcff_yield"]
    g = min(.12, max(-.05, growth))
    base = scenario(y, bridge, rate, g)
    high = scenario(y, bridge, rate+.02, g)
    review.update(test_growth=g, historical_path=base, higher_rate=high)
    if v["normalized"]:
        normal_y = v["normalized_yield"]
        conservative = scenario(min(normal_y,y), bridge, rate+.02, min(.05,g))
        review['conservative'] = conservative
        if conservative['value_price'] < 1:
            notes.append("Försiktig kalkyl understiger priset. Kontrollera uthålligt fritt kassaflöde.")
    return review


def section(result):
    lines = ["", "## 8.2 · Kapital, motargument och stresstest", "",
             "De två första värdekolumnerna visar modellvärde per 100 i pris. Endast räntan ändras mellan dem. Streck betyder otillräckligt underlag.",
             "", "|Bolag|Omsättning/år|Lägsta EBIT-marginal|Avkastning på nytt kapital¹|FoU/omsättning|Räntetäckning i stress|Testtillväxt|Värde|+2 procentenheter|Försiktigt|",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    notes = ["", "¹ Uppskattning baserad på förändring i redovisat kapital och rörelseresultat. Se README för antaganden.",
             "", "### Frågor inför granskning", ""]
    for name,a in result.items():
        r = a["review"]
        if "sector" in a:
            continue
        if "blocked" in r:
            notes.append(f"- **{name}** · Analys spärrad. {r['blocked']}")
            continue
        vals = [pct(r[k]) for k in ("sales_cagr","margin_floor","incremental_return","research_share")]
        vals.append("–" if r["coverage"] is None else f"{r['coverage']:.1f}×".replace(".",","))
        vals.append(pct(r.get("test_growth")))
        for key in ["historical_path","higher_rate","conservative"]:
            vals.append(f"{100*r[key]['value_price']:.1f}".replace(".",",") if key in r else "–")
        lines.append("|"+"|".join([name]+vals)+"|")
        notes.append(f"- **{name}** · "+" ".join(r["questions"]))
    return lines+notes

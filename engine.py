"""Public monthly research. Run in a new directory each time."""

import datetime as dt
import html
from concurrent.futures import ThreadPoolExecutor
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

import radar
import entry
import margin

radar.PILOT.update({
    "Coca-Cola": ("stocks/ko", "standard", 21344),
    "Essity B": ("quote/sto/ESSITY.B", "standard", 0),
    "ASSA ABLOY B": ("quote/sto/ASSA.B", "standard", 0),
    **{symbol.upper(): ("stocks/"+symbol, "standard", 0)
       for symbol in "pep cl pg wdfc chd v ma cost mcd".split()}
})

CORE = radar.PILOT.copy()
LISTS = {"SE": "nasdaq-stockholm", "US": "nasdaq-100-stocks"}
LIMIT = 15
MARGIN = 0.20


def universe(page, region):
    names = set()
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        link = re.search(r'href="/(quote/sto/[A-Z0-9.]+|stocks/[a-z0-9]+)/"', row)
        label = re.search(r'<td class="slw[^"]*">([^<]+)</td>', row)
        if not link or not label:
            continue
        path = link[1]
        name = html.unescape(label[1])
        if path.startswith("stocks/") != (region == "US") or name in names:
            continue
        names.add(name)
        if path in {v[0] for v in CORE.values()} or path in {
            "quote/sto/" + x for x in ("AZN", "SHB.B", "INVE.B", "ATCO.B", "TEL2.A")
        }:
            continue
        yield path, name


def screen(page, path):
    rows, meta = radar.parse(page, path)
    if radar.stale(dt.datetime.strptime(meta["lastTradingDay"], "%b %d, %Y").date()):
        raise ValueError("gammal kurs")
    r = rows["TTM"]
    history = [rows[k]["roic"] for k in sorted(set(rows) - {"TTM"})[-3:]]
    if (
        len(history) < 3
        or min(history) <= 0
        or r["roic"] <= 0
        or r["netdebtebitda"] > 3
    ):
        return None
    if min(r["evebit"], r["pfcf"], r["pe"]) <= 0:
        return None
    # Cap outliers and require persistent capital returns.
    return (
        min(0.3, r["roic"], median(history))
        + min(0.15, 1 / r["evebit"])
        + min(0.15, 1 / r["pfcf"])
    )


def get(url):
    p = subprocess.run(
        [
            "curl",
            "-fsSL",
            "--max-time",
            "15",
            "-A",
            "AktieRadar research github.com/anderssonjesper3-lgtm/AktieRadar-AI",
            url,
        ],
        capture_output=True,
    )
    time.sleep(1)
    if p.returncode:
        raise OSError("curl " + str(p.returncode))
    return p.stdout.decode()


def quick(pair):
    path, name = pair
    record = dict(path=path, name=name)
    if re.search(
        r"bank|insurance|fastighet|realty|reit\b|investment ab|investmentbolag|financial|properties|kredit",
        name,
        re.I,
    ):
        record["error"] = "separat sektormodell krävs"
        return record
    try:
        record["score"] = screen(get(radar.urls(path, 0)["ratios"]), path)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as e:
        record["error"] = str(e)[:100]
    return record


def expand(folder, cap=None):
    audit = {}
    selected = {}
    for region, slug in LISTS.items():
        url = "https://stockanalysis.com/list/" + slug + "/"
        log = audit[region] = dict(url=url, rows=[], selected=[])
        try:
            pairs = list(universe(get(url), region))
        except OSError:
            pairs = []
        log["listed_after_exclusions"] = len(pairs)
        candidates = []
        with ThreadPoolExecutor(2) as pool:
            for record in pool.map(quick, pairs[:cap]):
                log["rows"].append(record)
                if record.get("score") is not None:
                    candidates.append((record["score"], record["path"]))
        for _, path in sorted(candidates, reverse=True)[:LIMIT]:
            key = region + "-" + path.split("/")[-1].upper()
            log["selected"].append(key)
            selected[key] = (path, "standard", 0)
    (folder / "coverage.json").write_text(json.dumps(audit, ensure_ascii=False))
    return selected


def assess(a):
    v, r = a["valuation"], a["review"]
    if a["issues"] or "blocked" in v or "score" not in a:
        return None
    try:
        day, price = a["close"]
        stamp = dt.datetime.strptime(
            a["source"]["ratios"]["lastTradingDay"], "%b %d, %Y"
        ).date()
        if (
            str(stamp) != day
            or radar.stale(stamp)
            or not math.isfinite(price)
            or price <= 0
        ):
            return None
        values = [v["scenarios"][k]["value_price"] for k in ("Stress", "Bas", "Stark")]
        low = min(values[1], v["normalized"]["value_price"])
        if low <= 0 or not all(map(math.isfinite, values + [low])):
            return None
        checks = list(v["checks"])
        guard = a.get("margin_check", {})
        checks.extend(guard.get("flags", []))
        if "basis" in guard:
            if max(low*price, guard["basis"])/min(low*price, guard["basis"]) > 1.35:
                checks.append("Modellerna skiljer över 35 %")
            low = min(low, guard["basis"]/price)
        gap = 1 - 1 / low
        if (r["coverage"] or 0) < 3 or r["margin_floor"] <= 0:
            checks.append("svag eller okänd motståndskraft")
        if a["metrics"]["roic"] <= v["wacc"]:
            checks.append("ROIC understiger eller motsvarar WACC")
        if r["conservative"]["value_price"] < 1:
            checks.append("försiktigt värde under kurs")
        return dict(
            day=day,
            price=price,
            values=[round(price * x, 2) for x in values],
            margin=gap,
            threshold=math.floor(price * low * (1 - MARGIN)*100+1e-8)/100,
            checks=checks,
            passes=gap + 1e-10 >= MARGIN and not checks,
            quality=a["score"],
        )
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return None


def shortlist(rows):
    cards = {n: c for n, a in rows.items() if (c := assess(a))}
    return dict(
        sorted(
            cards.items(),
            key=lambda x: (
                not x[1]["passes"],
                -x[1]["margin"],
                len(x[1]["checks"]),
                -x[1]["quality"],
                x[0],
            ),
        )[:5]
    )


def total_cagr(price_cagr, initial_yield, years, reinvest=False):
    """Annual DPS held flat, paid at year end. Smooth unadjusted price path."""
    if price_cagr <= -1 or initial_yield < 0 or years < 1:
        raise ValueError("Invalid scenario")
    units, cash = 1.0, 0.0
    for t in range(1, years + 1):
        price = (1 + price_cagr) ** t
        cash += units * initial_yield
        if reinvest:
            units += cash / price
            cash = 0
    return (units * price + cash) ** (1 / years) - 1


def dividend_case(a, quote):
    t = a.get("ttm", {})
    dps = t.get("dps")
    notes = []
    out = dict(currency=a.get("currency"), notes=notes, scenarios={})
    if dps is None or dps < 0:
        notes.append("Uppgift saknas, ej bekräftad nollutdelning")
        return out
    out["dps"] = dps
    dates = sorted(a["annual"])[-5:]
    series = [a["annual"][d].get("dps") for d in dates]
    if len(series) == 5 and all(x and x > 0 for x in series) and all(
        350 <= (dt.date.fromisoformat(y)-dt.date.fromisoformat(x)).days <= 380
        for x,y in zip(dates, dates[1:])
    ):
        out["growth"] = (series[-1]/series[0])**.25 - 1
        if any(y < x for x,y in zip(series,series[1:])):
            notes.append("Historisk sänkning")
    for field,key in [("epsdil","profit"),("fcfps","fcf")]:
        if key == "fcf" and a["kind"] != "standard":
            continue
        base = t.get(field)
        if base and base > 0:
            out[key] = dps/base
            if dps > base:
                notes.append("Över " + ("vinst" if key=="profit" else "FCF"))
        elif dps:
            notes.append("Kontrollera " + field)
    if quote != out["currency"]:
        notes.append("Verifiera valuta och aktiekvot")
        return out
    day, price = a.get("close") or (None,None)
    if not day or not price or price <= 0 or radar.stale(dt.date.fromisoformat(day)):
        notes.append("Aktuell kurs saknas")
        return out
    out.update(day=day,price=price)
    out["yield"] = dps/price
    if notes or a["issues"] or not assess(a):
        return out
    for case, path in a["valuation"].get("price_cagr",{}).items():
        out["scenarios"][case] = {
            str(h):dict(price=g, cash=total_cagr(g,dps/price,int(h)),
                        reinvested=total_cagr(g,dps/price,int(h),True))
            for h,g in path.items() if g > -1
        }
    return out


def dividend_section(rows, cards):
    lines = ["", "## Utdelning och totalavkastning", "",
        "Senaste tolv rapporterade månaderna. Kontrollera extrautdelningar, beslut och aktieslag separat. Tillväxt per år över fyra intervall. Streck betyder otillräckligt underlag eller spärr.",
        "", "Basfallet visar årlig kursförändring och totalavkastning med årlig återinvestering över fem år. Konstant utdelning per aktie, jämn kursbana, före skatt, avgifter och valutaeffekt. Räkneexempel. Ingen utdelning läggs till DCF-värdet eller justerade kurser.",
        "", "|Bolag|Per aktie|Kursdatum|Direktavk.|Tillväxt|Andel vinst|Andel FCF|Kurs/år|Totalt/år|Kontroll|",
        "|---|---|---|---|---|---|---|---|---|---|"]
    for n in dict.fromkeys([*cards,*rows]):
        a = rows[n]
        path = radar.PILOT[n][0]
        quote = "USD" if path.startswith("stocks/") else ("DKK" if "/cph/" in path else "SEK")
        d = a["dividends"] = dividend_case(a,quote)
        base = d["scenarios"].get("Bas",{}).get("5",{})
        vals = [d.get(k) for k in ("yield","growth","profit","fcf")]
        vals.extend([base.get("price"),base.get("reinvested")])
        amount = f"{d['dps']:g} {d['currency']}" if "dps" in d else "–"
        lines.append("|"+"|".join([n,amount,d.get("day","–"),
            *map(radar.valuation.pct,vals),", ".join(d["notes"]) or "–"])+"|")
    return lines


def entry_section(rows):
    lines = ["", "## Oberoende kontroll av köpgränsen", "",
             "Median av tre helårs fria kassaflöden per utspädd aktie. Tio år med 5 % tillväxt, 9 % avkastningskrav och 2 % därefter. Alternativet sänker kravet till 7 %. Ingen extra utdelning adderas. Avvikelse mot huvudmodellen kräver granskning av engångsposter och antaganden. Detta test är separat från rangordningen.",
             "", "|Bolag|Kurs|Basvärde|Marginal|Limit 20 %|Limit vid 7 % krav|",
             "|---|---|---|---|---|---|"]
    for n,a in rows.items():
        path = radar.PILOT[n][0]
        quote = "USD" if path.startswith("stocks/") else ("DKK" if "/cph/" in path else "SEK")
        try:
            day, price = a["close"]
            if radar.stale(dt.date.fromisoformat(day)) or price<=0 or a["issues"]:
                raise ValueError()
            values = entry.crosscheck(a,quote)
            base = values["Bas"]
            a["entry_check"] = values
            lines.append(f"|{n}|{price:.2f} {quote}|{base:.2f}|{1-price/base:.1%}|{base*(1-MARGIN):.2f}|{values['Lägre krav']*(1-MARGIN):.2f}|")
        except (ValueError, KeyError, TypeError, ArithmeticError):
            lines.append(f"|{n}|Kontroll krävs|–|–|–|–|")
    return lines


def finish(folder):
    rows = json.loads((folder / "analysis.json").read_text())["companies"]
    audit = json.loads((folder / "coverage.json").read_text())
    diagnostics = margin.apply(rows,radar.PILOT,dt.date.today(),MARGIN)
    cards = shortlist(rows)
    day = str(dt.date.today())
    signal = dict(
        date=day, ranking=[n for n, c in cards.items() if c["passes"]], watch=cards
    )
    (folder / "signal.txt").write_text(json.dumps(signal, ensure_ascii=False, indent=2))
    lines = [
        "# Månadens analys · " + day,
        "",
        "För gemensam granskning. Prisfilter kräver minst 20 % marginal mot lägsta värdet i huvudmodell och kompletterande kontroll samt godkända stresstester. Modellantaganden, ingen köporder.",
        "",
        f"{len(rows)} fördjupningar inklusive grundurvalet. {len(signal['ranking'])} klarar prisfiltret.",
        "",
    ]
    for region, d in audit.items():
        ok = sum("score" in item for item in d["rows"])
        lines.append(
            f"- [{region}]({d['url']}) · {ok}/{len(d['rows'])} läsbara förtester efter urval. {len(d['selected'])} vidare. Ofullständig täckning möjlig."
        )
    lines += [
        "",
        "|Bolag|Kontroll|Kurs och datum|Huvudmodell stress / bas / stark|Samlad marginal|Pris vid 20 %|",
        "|---|---|---|---|---|---|",
    ]
    names = {
        item["path"]: re.sub(r"[^\w .&()-]", "", item["name"])
        for d in audit.values()
        for item in d["rows"]
    }
    for n, c in cards.items():
        path = radar.PILOT[n][0]
        currency = (
            "USD"
            if path.startswith("stocks/")
            else ("DKK" if "/cph/" in path else "SEK")
        )
        status = "Prisfilter godkänt" if c["passes"] else "Bevaka"
        lines.append(
            f"|[{names.get(path,n)}]({rows[n]['urls']['prices']})|{status}|{c['price']:.2f} {currency} {c['day']}|"
            + " / ".join(f"{x:.2f}" if x > 0 else "≤0" for x in c["values"])
            + f"|{c['margin']:.1%}|{c['threshold']:.2f}|"
        )
    if not cards:
        lines.append(
            "\nIngen verifierbar kandidat. Kontrollera datakällor och spärrar."
        )
    lines += [
        "",
        "## Före beslut",
        "",
        "Verifiera senaste rapport och nyheter, kundernas investeringar, leverantörer, konkurrenter, räntor, valuta och motargument. Kontrollera sektor och rätt notering. US-noterad AstraZeneca är inte en SEK-kurs.",
    ]
    for n, c in cards.items():
        a = rows[n]
        growth = radar.valuation.pct(
            a["metrics"].get("quarter_sales_factor") - 1
            if a["metrics"].get("quarter_sales_factor") is not None
            else None
        )
        lines.append(
            f"- [{n}]({a['urls']['income-statement']}) · senaste kvartalets försäljning mot föregående år {growth}. "
            + " · ".join(c["checks"] + a["flags"] + a["review"]["questions"])
        )
    lines.extend(diagnostics)
    lines.extend(entry_section(rows))
    lines.extend(dividend_section(rows, cards))
    analysis = folder / "analysis.json"
    payload = json.loads(analysis.read_text())
    payload["companies"] = rows
    analysis.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2))
    report = folder / "report.md"
    report.write_text(
        "\n".join(lines)
        + "\n\n---\n\n"
        + report.read_text().replace(
            "Fem för granskning:", "Separat faktorrankning före värderingskontroll:"
        )
    )
    return signal


def run(folder):
    folder.mkdir(exist_ok=False)
    extra = expand(folder)
    print("Fördjupning", list(extra), flush=True)
    radar.PILOT.update(extra)
    (folder / "universe.json").write_text(json.dumps(radar.PILOT))
    # Keep raw downloads separate so the preliminary screen cannot overwrite them.
    data = folder / "data"
    data.mkdir()

    def fetch_company(item):
        name, (path, _, cik) = item
        for key, url in radar.urls(path, cik).items():
            try:
                (data / (name + "-" + key)).write_text(get(url))
            except OSError as e:
                print(name, key, e, flush=True)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(fetch_company, radar.PILOT.items()))
    radar.peers.fetch(data)
    radar.context_data.fetch(data)
    try:
        radar.report(data)
    except SystemExit as exc:
        if exc.code != 2:
            raise
    for name in ("analysis.json", "report.md"):
        (data / name).rename(folder / name)
    signal = finish(folder)
    if not signal["watch"] or any(
        not any(n.startswith(region + "-") for n in extra) for region in LISTS
    ):
        raise SystemExit("Otillräcklig täckning. Se research.")


if __name__ == "__main__":
    run(Path(sys.argv[1]))

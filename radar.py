"""AktieRadar · samlad pilot — read-only research pilot. Python 3.11+ and curl."""

import datetime as dt
import valuation
import review
import sectors, peers, research, context_data
import json, math, re, subprocess, time, sys
from pathlib import Path
from statistics import median

PILOT = {
    "Investor": ("quote/sto/INVE.A", "investment", 0),
    "Handelsbanken": ("quote/sto/SHB.A", "bank", 0),
    "Tele2": ("quote/sto/TEL2.B", "standard", 0),
    "NKT": ("quote/cph/NKT", "standard", 0),
    "Atlas Copco": ("quote/sto/ATCO.A", "standard", 0),
    "AstraZeneca": ("stocks/azn", "standard", 901832),
    "Novo Nordisk": ("stocks/nvo", "standard", 353278),
    "ASML": ("stocks/asml", "standard", 937966),
    "Microsoft": ("stocks/msft", "standard", 789019),
    "Nvidia": ("stocks/nvda", "standard", 1045810),
}
PAGES = ["income-statement", "balance-sheet", "cash-flow-statement", "ratios"]


def urls(path, cik):
    links = {p: f"https://stockanalysis.com/{path}/financials/{p}/" for p in PAGES}
    links.update({"q" + p: links[p] + "?p=quarterly" for p in PAGES[:3]})
    links["prices"] = f"https://stockanalysis.com/{path}/history/"
    if cik:
        links["sec"] = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
    if path in sectors.SOURCES:
        links["release"] = sectors.SOURCES[path][1]
    return links


def download(folder):
    folder.mkdir(parents=True, exist_ok=False)
    for name, (path, _, cik) in PILOT.items():
        for key, url in urls(path, cik).items():
            file = folder / (name + "-" + key)
            p = subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--max-time",
                    "35",
                    "-A",
                    "AktieRadar research github.com/anderssonjesper3-lgtm/AktieRadar-AI",
                    url,
                ],
                capture_output=True,
            )
            if p.returncode == 0:
                file.write_bytes(p.stdout)
            else:
                print(name, key, p.stderr.decode()[:100])
            time.sleep(1)


if __name__ == "__main__" and sys.argv[1:2] == ["fetch"]:
    download(Path(sys.argv[2]))
    peers.fetch(Path(sys.argv[2]))
    context_data.fetch(Path(sys.argv[2]))
    sys.exit()


def parse(s, path):
    symbol = path.replace("quote/", "").replace("stocks/", "").replace("/", "-").upper()
    if re.findall('ticker:"([^"]+)', s)[-1:] != [symbol]:
        raise ValueError("fel instrument")
    block = s[s.rindex("datekey:[") :].split("},map:")[0].split("full_count")[0]
    rows = {}
    for key, arr in re.findall(r"(\w+):(\[[^\[\]]*\])", block):
        try:
            rows.setdefault(
                key,
                json.loads(
                    re.sub(r"(?<!\d)\.(?=\d)", "0.", arr.replace("void 0", "null"))
                ),
            )
        except ValueError:
            continue
    dates = rows.pop("datekey")
    if len(set(dates)) != len(dates):
        raise ValueError("dubbla perioder")
    meta = {}
    for key in ["lastTradingDay", "lastTrailingDate", "lastUpdated"]:
        matches = re.findall(key + ':"([^"]+)', s)
        if matches:
            meta[key] = matches[-1]
    result = {}
    for i, date in enumerate(dates):
        if date != "TTM":
            dt.date.fromisoformat(date)
        result[date] = {
            k: v[i]
            for k, v in rows.items()
            if len(v) == len(dates)
            and type(v[i]) in (int, float)
            and math.isfinite(v[i])
        }
    return result, meta


def sec_check(file, cik, ccy, date, values):
    d = json.loads(file.read_text())
    if int(d["cik"]) != cik:
        raise ValueError("fel CIK")
    out = {}
    for k, tags in dict(
        assets="Assets",
        revenue="Revenues RevenueFromContractWithCustomerExcludingAssessedTax Revenue",
        gp="GrossProfit",
    ).items():
        facts = [
            f
            for ns in d["facts"].values()
            for t in tags.split()
            for f in ns.get(t, {}).get("units", {}).get(ccy, [])
            if f["end"] == date
            and f["form"] in ("10-K", "20-F", "10-K/A", "20-F/A")
            and f["filed"] <= dt.date.today().isoformat()
            and (
                k == "assets"
                or 350
                <= (
                    dt.date.fromisoformat(date) - dt.date.fromisoformat(f["start"])
                ).days
                <= 380
            )
        ]
        if k in values and facts:
            f = max(facts, key=lambda a: a["filed"])
            out[k] = dict(
                value=f["val"],
                filed=f["filed"],
                id=f["accn"],
                match=math.isclose(values[k], f["val"], rel_tol=0.005),
            )
    return out


def ratio(a, b):
    if a is not None and b is not None and b > 0:
        return a / b


def signals(a, b, c):
    def chk(fn):
        try:
            return bool(fn())
        except (KeyError, TypeError, ZeroDivisionError):
            return None

    def roa(x, y):
        return ratio(x["netinc"], y["assets"])

    def lev(x, y):
        return ratio(x["debtnc"], (x["assets"] + y["assets"]) / 2)

    return dict(
        profit=chk(lambda: a["netinc"] > 0),
        cash=chk(lambda: a["ncfo"] > 0),
        roa=chk(lambda: roa(a, b) > roa(b, c)),
        accrual=chk(lambda: a["ncfo"] > a["netinc"]),
        leverage=chk(lambda: lev(a, b) < lev(b, c)),
        liquidity=chk(
            lambda: ratio(a["assetsc"], a["currentLiabilities"])
            > ratio(b["assetsc"], b["currentLiabilities"])
        ),
        issuance=chk(lambda: a["commonIssued"] == 0),
        margin=chk(lambda: ratio(a["gp"], a["revenue"]) > ratio(b["gp"], b["revenue"])),
        turnover=chk(
            lambda: ratio(a["revenue"], b["assets"]) > ratio(b["revenue"], c["assets"])
        ),
    )


def pv(g, r, terminal=0.02):
    if r <= terminal or g <= -1:
        raise ValueError("ogiltigt DCF-antagande")
    x = (1 + g) / (1 + r)
    return sum(x**i for i in range(1, 6)) + x**5 * (1 + terminal) / (r - terminal)


def scenarios(y):
    if not y or y <= 0:
        return {}
    lo, hi = -0.8, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        if pv(m, 0.10) * y < 1:
            lo = m
        else:
            hi = m
    return dict(
        required_growth=m if -0.79999 < m < 0.99999 else None,
        value_to_price={str(g): pv(g, 0.10) * y for g in [-0.05, 0.05, 0.15]},
    )


def stale(day):
    return not 0 <= (dt.date.today() - day).days <= 7


def analyse(name, folder):
    path, kind, cik = PILOT[name]
    out = dict(
        kind=kind,
        urls=urls(path, cik),
        issues=[],
        source={},
        annual={},
        sec={},
        metrics={},
        flags=[],
    )
    issues = out["issues"]
    pages = {}
    currencies = set()
    for k in PAGES:
        file = folder / (name + "-" + k)
        try:
            s = file.read_text()
            rows, meta = parse(s, path)
            if k != "ratios":
                cur = re.search(r"millions ([A-Z]{3})\b", s)
                if not cur:
                    raise ValueError("valuta saknas")
                currencies.add(cur[1])
            pages[k] = rows
            out["source"][k] = dict(
                meta,
                retrieved=dt.datetime.fromtimestamp(
                    file.stat().st_mtime, dt.timezone.utc
                ).isoformat(),
            )
        except (OSError, ValueError, KeyError) as e:
            issues.append(k + " " + str(e))
    if len(currencies) != 1:
        issues.append("valutafel")
        return out
    out["currency"] = currencies.pop()
    annual = out["annual"]
    for k in PAGES[:3]:
        for date, row in pages.get(k, {}).items():
            if date != "TTM" and date <= dt.date.today().isoformat():
                annual.setdefault(date, {}).update(row)
    dates = sorted(annual, reverse=True)
    if len(dates) < 3:
        issues.append("för få år")
        return out
    out["period"] = dates[0]
    a, b, c = [annual[d] for d in dates[:3]]
    if any(
        not 350 <= (dt.date.fromisoformat(x) - dt.date.fromisoformat(y)).days <= 380
        for x, y in zip(dates, dates[1:])
    ):
        issues.append("lucka i årsserien")
        return out
    if cik:
        try:
            out["sec"] = sec_check(
                folder / (name + "-sec"), cik, out["currency"], dates[0], a
            )
            if any(not f["match"] for f in out["sec"].values()):
                issues.append("SEC-avvikelse")
            if len(out["sec"]) < 3:
                issues.append("saknar SEC-träff")
        except (OSError, KeyError, ValueError) as e:
            issues.append(str(e))
    else:
        out["flags"].append("Ingen SEC-kontroll")
    metrics = out["metrics"]
    out["ttm"] = {k:v for page in PAGES[:3] for k,v in pages.get(page,{}).get("TTM",{}).items()}
    market = pages.get("ratios", {}).get("TTM", {})
    meta = out["source"].get("ratios", {})
    try:
        price_date = dt.datetime.strptime(meta["lastTradingDay"], "%b %d, %Y").date()
        if stale(price_date):
            issues.append("inaktiv kurs")
    except (KeyError, ValueError):
        issues.append("kursdatum saknas")
    for k in ["pe", "pb", "roe", "roic", "evebit", "ev", "marketcap", "pegRatio", "pfcf", "netdebtebitda"]:
        metrics[k] = market.get(k)
    if kind != "standard":
        return out
    sig = signals(a, b, c)
    out["signals"] = sig
    metrics["F_proxy"] = sum(sig.values()) if None not in sig.values() else None
    metrics["gross_assets"] = ratio(a.get("gp"), a.get("assets"))
    metrics["yield_ebit"] = ratio(1, market.get("evebit"))
    metrics["yield_fcf"] = ratio(1, market.get("pfcf"))
    metrics["capital_return_proxy"] = (
        ratio(a.get("ebit"), a["netPPE"] + a["workingcapital"])
        if "netPPE" in a and "workingcapital" in a
        else None
    )
    metrics["sales_factor"] = ratio(a.get("revenue"), b.get("revenue"))
    metrics["cash_years"] = (
        sum(row["fcf"] > 0 for row in annual.values())
        if all("fcf" in row for row in annual.values())
        else None
    )
    out["sensitivity"] = scenarios(metrics["yield_fcf"])
    if sig["margin"] == False:
        out["flags"].append("Bruttomarginalen steg inte")
    if sig["accrual"] == False:
        out["flags"].append("Kassaflöde ej över vinst")
    if market.get("netdebtebitda", 0) > 3:
        out["flags"].append("Nettoskuld över 3 × EBITDA")
    for k in FACTORS:
        if metrics.get(k) is None:
            issues.append("saknar " + k)
    return out


FACTORS = ["gross_assets", "roic", "yield_ebit", "yield_fcf", "sales_factor"]


def extra(name, folder, out):
    path = PILOT[name][0]
    quarters = {}
    out["quarters"] = quarters
    for k in PAGES[:3]:
        try:
            file = folder / (name + "-q" + k)
            s = file.read_text()
            if "millions " + out.get("currency", "?") not in s:
                raise ValueError()
            rows, meta = parse(s, path)
            if "TTM" in rows:
                raise ValueError()
            out["source"]["q" + k] = dict(meta, retrieved=file.stat().st_mtime)
            for d, row in rows.items():
                if d <= dt.date.today().isoformat():
                    quarters.setdefault(d, {}).update(row)
        except (ValueError, OSError, KeyError):
            out["flags"].append("Kvartalsdata saknas " + k)
    latest = sorted(quarters, reverse=True)
    if len(latest) >= 5:
        now, prev = [quarters[latest[i]] for i in [0, 4]]
        if (
            350
            <= (
                dt.date.fromisoformat(latest[0]) - dt.date.fromisoformat(latest[4])
            ).days
            <= 380
        ):
            out["metrics"]["quarter_sales_factor"] = ratio(
                now.get("revenue"), prev.get("revenue")
            )
            if (
                out["kind"] == "standard"
                and now.get("inventory")
                and prev.get("inventory")
                and now.get("revenue")
                and prev.get("revenue")
            ):
                if (
                    now["inventory"] / prev["inventory"]
                    > now["revenue"] / prev["revenue"]
                ):
                    out["flags"].append("Lager växer snabbare än försäljning")
    try:
        file = folder / (name + "-prices")
        s = file.read_text()
        symbol = (
            path.replace("quote/", "").replace("stocks/", "").replace("/", "-").upper()
        )
        if 'ticker:"' + symbol + '"' not in s:
            raise ValueError()
        data = []
        closes = {}
        for row in re.findall("<tr[^>]*>(.*?)</tr>", s, re.S):
            v = re.findall("<td[^>]*>(.*?)</td>", row, re.S)
            if len(v) != 8:
                continue
            d = dt.datetime.strptime(v[0], "%b %d, %Y").date()
            if d <= dt.date.today():
                closes[str(d)] = float(v[4].replace(",", ""))
                data.append((str(d), float(v[5].replace(",", ""))))
        if len(data) < 21 or data != sorted(data, reverse=True):
            raise ValueError()
        out["source"]["prices"] = {"retrieved": file.stat().st_mtime}
        if ">Close</th>" in s:
            out["close"] = (data[0][0], closes[data[0][0]])
        out["adjusted_prices"] = data
        out["metrics"]["return20"] = data[0][1] / data[20][1] - 1
    except (ValueError, OSError, ZeroDivisionError):
        out["flags"].append("20-dagarsmomentum saknas")


def rank(all_rows):
    eligible = [
        n
        for n, a in all_rows.items()
        if not a["issues"] and all(a["metrics"].get(k) != None for k in FACTORS)
    ]
    if len(eligible) < 5:
        return []
    for n in eligible:
        a = all_rows[n]
        scores = []
        for k in FACTORS:
            v = a["metrics"][k]
            others = [all_rows[o]["metrics"][k] for o in eligible if o != n]
            scores.append(sum((v > x) + 0.5 * (v == x) for x in others) / len(others))
        a["score"] = round(100 * sum(scores) / len(scores), 2)
    return sorted(eligible, key=lambda n: (-all_rows[n]["score"], n))[:5]


def report(folder):
    result = {}
    for name in PILOT:
        a = analyse(name, folder)
        extra(name, folder, a)
        if len(a["annual"]) < 5 or len(a["quarters"]) < 20:
            a["issues"].append("kort historik")
        if (
            a["quarters"]
            and (dt.date.today() - dt.date.fromisoformat(max(a["quarters"]))).days > 180
        ):
            a["issues"].append("gammal kvartalsrapport")
        path = PILOT[name][0]
        if path in sectors.SOURCES:
            a["sector"] = sectors.run(a, folder/(name+"-release"), path, dt.date.today())
            a["issues"].append("Separat sektormodell, se 8.3")
        if a["issues"]:
            a.pop("sensitivity", None)
        a["valuation"] = valuation.assess(a)
        a["review"] = review.resilience(a)
        result[name] = a
    top = rank(result)
    research.analyse(folder,result,parse,FACTORS)
    lines = [
        "# AktieRadar · forskningspilot " + str(dt.date.today()),
        "",
        "Urval för granskning, ej köpråd. Ofullständig validering.",
        "",
        "Fem för granskning: " + (", ".join(top) or "för litet underlag"),
        "",
        "|Bolag|Helår|Kvartal|SEC träffar|F-proxy|Poäng|Spärr / observation|",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for n, a in result.items():
        lines.append(
            "|".join(
                [
                    "",
                    n,
                    str(len(a["annual"])),
                    str(len(a["quarters"])),
                    (
                        str(sum(f["match"] for f in a["sec"].values()))
                        + "/"
                        + str(len(a["sec"]))
                        if a["sec"]
                        else "–"
                    ),
                    str(
                        a["metrics"].get("F_proxy")
                        if a["metrics"].get("F_proxy") != None
                        else "–"
                    ),
                    str(a.get("score", "–")),
                    ", ".join(a["issues"] + a["flags"]) or "–",
                    "",
                ]
            )
        )
    lines += [
        "",
        "## Underlag för jämförelsen",
        "",
        "Alla värden i procent. Tillväxt avser senaste helåret. 20 handelsdagar visas separat.",
        "",
        "|Bolag|Bruttovinst/tillgångar|ROIC|EBIT/EV|FCF/pris|Omsättningstillväxt|20 dagar|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for n in top:
        m = result[n]["metrics"]
        lines.append(
            "|"
            + n
            + "|"
            + "|".join(
                "–" if m.get(k) is None else f"{100*(m[k]-(k=='sales_factor')):.2f}"
                for k in FACTORS + ["return20"]
            )
            + "|"
        )
    lines += [
        "",
        "## Manuell kontroll före beslut",
        "",
        "Granska kundberoende, konkurrenter, kapitalbehov, ledningens prognoshistorik, räntestress och vad som skulle kullkasta tesen. Inga kvalitativa poäng har antagits.",
    ]
    lines.extend(research.section(result))
    lines.extend(context_data.section(folder))
    lines.extend(valuation.section(result))
    lines.extend(review.section(result))
    lines.extend(sectors.section(result))
    print("\n".join(lines))
    (folder / "report.md").write_text("\n".join(lines))
    (folder / "analysis.json").write_text(
        json.dumps(
            dict(top=top, companies=result),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
    )
    if top:
        signal = dict(date=str(dt.date.today()), ranking=top)
        file=folder/"signal.txt"
        if not file.exists():
            with file.open("x") as f:json.dump(signal,f)
        elif json.loads(file.read_text())!=signal:
            raise ValueError("Avvikande tidigare signal. Använd ny katalog.")
    if not top:
        sys.exit(2)


if __name__ == "__main__":
    report(Path(sys.argv[2]))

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
        gap = 1 - 1 / low
        checks = list(v["checks"])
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
            threshold=price * low * (1 - MARGIN),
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


def finish(folder):
    rows = json.loads((folder / "analysis.json").read_text())["companies"]
    audit = json.loads((folder / "coverage.json").read_text())
    cards = shortlist(rows)
    day = str(dt.date.today())
    signal = dict(
        date=day, ranking=[n for n, c in cards.items() if c["passes"]], watch=cards
    )
    (folder / "signal.txt").write_text(json.dumps(signal, ensure_ascii=False, indent=2))
    lines = [
        "# Månadens analys · " + day,
        "",
        "För gemensam granskning. Prisfilter kräver minst 20 % marginal mot det lägre av bas och normaliserat värde samt godkända stresstester. Modellantaganden, ingen köporder.",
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
        "|Bolag|Kontroll|Kurs och datum|Stress / bas / stark|Marginal|Pris vid 20 %|",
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

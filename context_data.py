"""Public context only. No trades inferred from filing counts."""

from datetime import date
import csv, json, subprocess, time, math

CODES = {
    "DGS10": "Amerikansk tioårsränta (%)",
    "BAA10Y": "Baa-spread (procentenheter)",
    "VIXCLS": "VIX (index)",
}
CIK = {"Nvidia": 1045810, "Microsoft": 789019}


def fetch(folder):
    tasks = {
        "macro-" + k: "https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + k
        for k in CODES
    }
    tasks.update(
        {
            f"filings-{n:010d}": f"https://data.sec.gov/submissions/CIK{n:010d}.json"
            for n in CIK.values()
        }
    )
    for filename, url in tasks.items():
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
        if not p.returncode:
            (folder / filename).write_bytes(p.stdout)
        time.sleep(1)


def macro(file, code, today):
    with file.open() as f:
        rows = csv.reader(f)
        if next(rows)[1] != code:
            raise ValueError("fel serie")
        points = sorted(
            (date.fromisoformat(d), float(x))
            for d, x in rows
            if x not in ("", ".", "NaN") and d <= str(today)
        )
    if (
        len(points) < 21
        or (today - points[-1][0]).days > 7
        or not all(math.isfinite(x) for _, x in points)
    ):
        raise ValueError("otillräcklig serie")
    return str(points[-1][0]), points[-1][1], points[-1][1] - points[-21][1]


def filings(data, cik, today):
    if int(data["cik"]) != cik:
        raise ValueError("fel bolag")
    r = data["filings"]["recent"]
    if (today - date.fromisoformat(max(r["filingDate"]))).days > 30:
        raise ValueError("gammal källa")
    return sorted(
        [
            (
                d,
                f"https://www.sec.gov/Archives/edgar/data/{cik}/{a.replace('-','')}/{a}-index.htm",
            )
            for d, kind, a in zip(
                r["filingDate"], r["form"], r["accessionNumber"], strict=True
            )
            if kind in ("4", "4/A") and 0 <= (today - date.fromisoformat(d)).days < 30
        ],
        reverse=True,
    )


def section(folder):
    lines = [
        "",
        "## Omvärld och rapportbevakning",
        "",
        "Förändring sedan 20 observationer. Amerikanska indikatorer, ingen svensk räntemodell.",
        "",
    ]
    for k, label in CODES.items():
        try:
            d, x, dx = macro(folder / ("macro-" + k), k, date.today())
            lines.append(
                f"- [{label}](https://fred.stlouisfed.org/series/{k}) · {x:.2f} ({dx:+.2f}) den {d}"
            )
        except (ValueError, IndexError, OSError, StopIteration):
            lines.append("- " + label + " · underlag saknas")
    lines += [
        "",
        "Form 4 inklusive rättelser under 30 dagar. Antalet avser anmälningar och anger ingen handelsriktning.",
        "",
    ]
    for n, cik in CIK.items():
        try:
            rows = filings(
                json.loads((folder / f"filings-{cik:010d}").read_text()),
                cik,
                date.today(),
            )
            lines.append(
                f"- {n} · {len(rows)} st. "
                + (f"[Senaste anmälan {rows[0][0]}]({rows[0][1]})" if rows else "")
            )
        except (ValueError, OSError, KeyError, TypeError):
            lines.append("- " + n + " · underlag saknas")
    return lines

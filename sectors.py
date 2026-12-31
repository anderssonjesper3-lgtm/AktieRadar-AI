"""Versioned adapters for two Swedish issuer reports. Fail closed on format change."""
import datetime as dt
import html
import re

SOURCES = {
    "quote/sto/INVE.A": ("2026-10-16", "https://www.investorab.com/sv/press/delarsredogorelse-januari-september-2026-2488318"),
    "quote/sto/SHB.A": ("2026-10-21", "https://news.cision.com/se/handelsbanken/r/handelsbankens-delarsrapport-januari---september-2026,c4412589"),
}
PERIOD = "2026-09-30"


def read_release(kind, raw):
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.I | re.S)
    s = " ".join(html.unescape(re.sub("<[^>]+>", " ", body)).split())

    def number(pattern):
        match = re.search(pattern, s, re.I)
        if not match:
            raise ValueError("Rapportfält saknas eller har bytt format")
        return float(match[1].replace(",", "."))

    if kind == "investment" and "2026-10-16" in s and "Investor AB" in s:
        nav = number(r"justerade substansvärdet uppgick till [\d ,]+mdr kr \(([\d,]+) kr per aktie\) per den 30 september 2026")
        leverage = number(r"Nettoskuldsättningsgraden uppgick till ([\d,]+) procent per den 30 september 2026")
        if nav <= 0:
            raise ValueError("Felaktig substans")
        return dict(nav_sek=nav, leverage_pp=leverage)
    if kind != "bank" or "Handelsbankens" not in s or "okt 21, 2026" not in s:
        raise ValueError("Okänd rapport")
    cet = number(r"Kärnprimärkapitalrelationen uppgick till ([\d,]+)%")
    buffer = number(r"([\d,]+) procentenheter över myndighetskravet")
    minimum = number(r"över myndighetskravet, som .*? till ([\d,]+)%")
    if abs(cet - minimum - buffer) > .11:
        raise ValueError("Kapitalbuffert stämmer inte")
    s = s.split("tredje kvartalet 2026 (andra kvartalet 2026)")[1].split("Januari")[0]
    return dict(cet_pp=cet, buffer_pp=buffer, requirement_pp=minimum,
                loss_pp=number(r"Kreditförlustnivån uppgick till ([-\d,]+)%"),
                roe_pp=number(r"Räntabiliteten på eget kapital .*? till ([\d,]+)%"))


def compute(kind, facts, close, pb):
    if close <= 0:
        raise ValueError("Ogiltig kurs")
    if kind == "investment":
        nav = facts["nav_sek"]
        return dict(breakeven=close/nav-1, premium={
            str(i):close/(nav*(1+i/100))-1 for i in [-10, 0, 10]})
    if not pb or pb <= 0:
        raise ValueError("P/B saknas")
    return dict(remaining_pp=facts["buffer_pp"]-2,
                required_roe={str(k):.02+pb*(k/100-.02) for k in (8,10,12)})


def run(a, file, path, today):
    pub, url = SOURCES[path]
    result = dict(period=PERIOD, published=pub, url=url)
    try:
        day, close = a["close"]
        date = dt.date.fromisoformat(day)
        if not pub <= day <= str(today) or (today-date).days > 7:
            raise ValueError("Kursen är för gammal eller från fel period")
        if (today-dt.date.fromisoformat(PERIOD)).days > 125:
            raise ValueError("Ny rapport krävs")
        if not a["quarters"] or max(a["quarters"]) != PERIOD:
            raise ValueError("Kontrollera senaste rapportperiod")
        if a["currency"] != "SEK" or a["issues"]:
            raise ValueError("Grunddata behöver kontrolleras")
        meta = a["source"]["ratios"]
        if dt.datetime.strptime(meta["lastTradingDay"], "%b %d, %Y").date() != date:
            raise ValueError("Olika kursdatum")
        raw = file.read_text()
        facts = read_release(a["kind"], raw)
        result.update(compute(a["kind"], facts, close, a["metrics"].get("pb")),
                      facts=facts, close=close, day=day)
    except (OSError, KeyError, ValueError, IndexError, TypeError) as e:
        result["blocked"] = "Rapportfil saknas" if isinstance(e,OSError) else str(e)
    return result


def section(rows):
    lines = ["", "## 8.3 · Separata sektormodeller", "",
             "Dessa bolag ingår inte i industrirankningen. Scenarierna är räkneexempel."]
    for name,a in rows.items():
        if "sector" not in a:
            continue
        r = a["sector"]
        lines += ["", f"### {name}", "", f"[Rapport {r['period']}]({r['url']}) publicerad {r['published']}."]
        if "blocked" in r:
            lines.append("Spärrad · "+r["blocked"])
            continue
        f = r["facts"]
        lines += [f"A-aktien stängde på {r['close']:.2f} kr den {r['day']}.", ""]
        if "premium" in r:
            lines += [f"Justerad substans {f['nav_sek']:g} kr per aktie. Nettoskuldsättningsgrad {f['leverage_pp']:.1f} %. För att motsvara kursen behöver substansen ha ändrats {r['breakeven']:+.1%} sedan rapportdagen.",
                      "", "|Antagen ändring av substans|Premie (+) eller rabatt (−)|","|---|---:|"]
            lines += [f"|{k} %|{v:+.1%}|" for k,v in r["premium"].items()]
            lines += ["", "Kontrollera noterade innehav, utdelningar och värdering av onoterat innan dagens rabatt bedöms."]
        else:
            lines += [f"Kärnprimärkapital {f['cet_pp']:.1f} % mot krav {f['requirement_pp']:.1f} %. Bufferten {f['buffer_pp']:.1f} procentenheter blir {r['remaining_pp']:.1f} om kapitalrelationen faller två procentenheter vid samma krav.",
                      "", f"Kvartalets kreditförlustnivå var {f['loss_pp']:.2f} % och rapporterad räntabilitet {f['roe_pp']:.1f} %. Kontrollera uthålligheten över en kreditcykel.",
                      "", "|Avkastningskrav|Uthållig ROE som P/B förutsätter vid 2 % tillväxt|","|---|---:|"]
            lines += [f"|{k} %|{v:.1%}|" for k,v in r["required_roe"].items()]
    return [re.sub(r"(?<=\d)\.(?=\d)", ",", line) if not line.startswith(("#","[")) else line for line in lines]

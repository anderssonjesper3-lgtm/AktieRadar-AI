"""Conservative monthly cross-check. No retroactive application to historical signals."""
from statistics import median
from datetime import date
from math import isfinite, floor
from entry import intrinsic

SOURCE = "https://investors.coca-colacompany.com/_assets/_bcea421fac5742dd57475f37460cb830/cocacolacompany/db/861/11143/pdf/Q3%2726_IR_Overview_Presentation.pdf#page=51"
# Verified FY FCF and amount to add back, USD millions. Prospective use only.
EVENTS = {
    ("stocks/ko","2024-12-31"): (4741,6041,"IRS-deposition"),
    ("stocks/ko","2025-12-31"): (5296,6069,"fairlife"),
}


def evaluate(path,a,asof,margin):
    day,price=a["close"]
    quote="USD" if path.startswith("stocks/") else "SEK" if path.startswith("quote/sto/") else "DKK"
    if a["kind"]!="standard" or a["currency"]!=quote:
        raise ValueError("Sektor eller valuta kräver separat kontroll")
    if not 0 <= (asof-date.fromisoformat(day)).days <= 7 or price<=0:
        raise ValueError("Kontrollera kursdatum")
    years=sorted(a["annual"])[-5:]
    dates=list(map(date.fromisoformat,years))
    if len(years)!=5 or not 0 <= (asof-dates[-1]).days <= 550 or any(
        not 350 <= (b-c).days <= 380 for c,b in zip(dates,dates[1:])):
        raise ValueError("Kontrollera årsserien")
    raw,normalized,earnings,sales,events,flags=[],[],[],[],[],[]
    for y in years:
        r=a["annual"][y]
        shares=r["sharesDiluted"]
        if shares<=0 or r["revenue"]<=0:
            raise ValueError("Orimliga aktier eller intäkter")
        sales.append(r["revenue"]/shares)
        if y not in years[-3:]:
            continue
        cash=r["fcf"]
        raw.append(cash/shares)
        event=EVENTS.get((path,y))
        if event and asof>=date(2027,1,1):
            expected,amount,name=event
            if abs(cash-expected*1e6)>500000:
                raise ValueError("Engångspost matchar inte rapporterat FCF")
            cash+=amount*1e6
            events.append(f"{y[:4]} {name} +{amount} MUSD")
        normalized.append(cash/shares)
        earnings.append(r["netinc"]/shares)
    if min(median(earnings),median(raw),median(normalized))<=0:
        raise ValueError("Ej positivt medianresultat eller kassaflöde")
    # Cap extrapolation. This is a risk scenario, not a measured cost of equity.
    growth=max(-.03,min(.05,(sales[-1]/sales[0])**.25-1))
    debt=a["metrics"].get("netdebtebitda")
    if debt is None:
        flags.append("Skuldmått saknas")
    rate=.09 + (.01 if debt is None or debt>2 else 0)
    if min(normalized)<.6*median(normalized) or max(normalized)>1.6*median(normalized):
        flags.append("Ojämna kassaflöden")
    if events:
        flags.append("Verifiera engångsposter och framtida kostnader")
    def value(flow,g=growth,r=rate):
        return intrinsic(flow,g,r,.02)
    reported=value(median(raw))
    adjusted=value(median(normalized))
    profit=value(median(earnings))
    if max(adjusted,profit)/min(adjusted,profit)>1.35:
        flags.append("Vinst och kassaflöde skiljer över 35 %")
    if a["issues"]:
        flags.append("Grunddata spärrade")
    # Never increase an eligible limit via addbacks.
    basis=min(reported,adjusted,profit)
    if not all(map(isfinite,[reported,adjusted,profit,price])):
        raise ValueError("Ogiltigt tal")
    return dict(currency=quote,rate=rate,growth=growth,reported=reported,
                adjusted=adjusted,profit=profit,flags=flags,events=events,
                source=SOURCE if events else None,basis=basis,
                stress_rate=value(median(normalized),r=rate+.01),
                slower=value(median(normalized),g=growth-.02),
                limit=floor(basis*(1-margin)*100)/100)


def apply(rows,universe,today,margin):
    lines=["","## Kompletterande värdering per aktie","",
           "Tre års median. Tio års tillväxt från omsättning per aktie över fyra år, begränsad till −3 … +5 %, därefter 2 %. Avkastningskrav 9 %, höjt till 10 % vid nettoskuld/EBITDA över 2 eller saknat mått. Testantaganden.",
           "", "Stresskolumnerna ändrar en faktor i justerat värde. Kontrollgränsen bygger på lägsta av rapporterat FCF, justerat FCF och vinst som förenklad jämförelse. Huvudmodellen kan sänka gränsen ytterligare. Varningar kräver manuell granskning.",
           "", "|Bolag|Tillväxt|Krav|FCF|Justerat|Vinst|Krav +1 pp|Tillväxt −2 pp|Kontrollgräns|Kontroll|",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for n,a in rows.items():
        try:
            v=evaluate(universe[n][0],a,today,margin)
        except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
            v={"flags":["Kontroll krävs · "+str(exc)]}
        a["margin_check"]=v
        fields=["–"]*8
        if "basis" in v:
            fields=[f"{v['growth']:.1%}",f"{v['rate']:.0%}"]+[f"{v[k]:.2f}" for k in
                ("reported","adjusted","profit","stress_rate","slower","limit")]
        notes=v["flags"][:]
        if v.get("events"):
            notes.append("["+", ".join(v["events"])+"]("+SOURCE+")")
        lines.append("|"+"|".join([n+" "+v.get("currency",""),*fields,", ".join(notes) or "–"])+"|")
    return lines

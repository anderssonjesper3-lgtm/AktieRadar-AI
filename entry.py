"""KO 2022–26. Input: SEC Companyfacts 21344, Yahoo daily chart KO and SEK=X."""
from datetime import datetime, timezone
from statistics import median
import json
from pathlib import Path

CASES = {"Bas": (.05,.09,.02), "Lägre krav": (.05,.07,.02),
         "Mellanscenario": (.06,.07,.025), "Optimistisk": (.07,.07,.03), "Stress": (.02,.10,.02)}


def intrinsic(flow, growth, rate, terminal):
    if rate <= terminal or flow <= 0:
        raise ValueError("Invalid cash flow or rate")
    x = (1 + growth)/(1 + rate)
    return flow*(sum(x**i for i in range(1,11))+x**10*(1+terminal)/(rate-terminal))


def reports(data):
    assert int(data["cik"]) == 21344
    facts = data["facts"]["us-gaap"]
    out = []
    for year in range(2018,2026):
        vals = []
        dates = []
        for tag in ("NetCashProvidedByUsedInOperatingActivities",
                    "PaymentsToAcquirePropertyPlantAndEquipment",
                    "WeightedAverageNumberOfDilutedSharesOutstanding","NetIncomeLoss"):
            unit = "shares" if "Shares" in tag else "USD"
            rows = facts[tag]["units"][unit]
            match = min((r for r in rows if r["form"]=="10-K" and
                         r.get("start")==f"{year}-01-01" and r["end"]==f"{year}-12-31"),
                        key=lambda r:r["filed"])
            dates.append(match["filed"])
            vals.append(match["val"])
        cf, capex, shares, net = vals
        out.append((max(dates), year, (cf-capex)/shares, net/shares, *vals))
    return out


def chart(data, symbol):
    c = data["chart"]["result"][0]
    assert c["meta"]["symbol"] == symbol
    def day(t):
        return datetime.fromtimestamp(t,timezone.utc).date().isoformat()
    q = c["indicators"]["quote"][0]
    prices = {day(t):(o,l,p) for t,o,l,p in zip(c["timestamp"],q["open"],q["low"],q["close"],strict=True)
              if p and o and l}
    dividends = {day(v["date"]):v["amount"] for v in c.get("events",{}).get("dividends",{}).values()}
    return prices, dividends


def simulate(sec, stocks, rates, budget, case, margin=.20):
    hist = reports(sec)
    prices, div = chart(stocks,"KO")
    fx,_ = chart(rates,"SEK=X")
    days = sorted(d for d in prices if "2022"<=d[:4]<="2026")
    assert days[-1]=="2026-12-31" and len(set(d[:7] for d in days))==60
    daily, trades, paid = [], [], []
    last = ""
    units = 0
    for d in days:
        available = [r for r in hist if r[0]<d][-3:]
        assert len(available)==3
        fcf, eps = [median(r[i] for r in available) for i in (2,3)]
        fair = intrinsic(fcf,*CASES[case])
        limit = int(fair*(1-margin)*100)/100
        opening,low,close = prices[d]
        fxday = max(k for k in fx if k<d)
        rate = fx[fxday][2]
        if d in div and units:
            paid.append((d,units,div[d],units*div[d],rate,units*div[d]*rate))
        qty = 0
        if round(low,2)<=limit and last != d[:7]:
            fill = min(round(opening,2),limit)
            qty = int(budget/(fill*rate))
            if qty:
                last = d[:7]
                units += qty
                trades.append((d,qty,fill,rate,qty*fill*rate,fair,1-fill/fair))
        daily.append((d,available[-1][0],fcf,eps,opening,low,close,fair,limit,
                      1-close/fair,1-low/fair,1-low/intrinsic(eps,*CASES[case]),qty,rate))
    cost = sum(x[4] for x in trades)
    income = sum(x[-1] for x in paid)
    final = units*prices[days[-1]][2]*fx[days[-1]][2]
    return daily,trades,paid,(len(trades),units,cost,income,final,final+income-cost)


if __name__=="__main__":
    import sys
    inputs = [json.loads(Path(p).read_text()) for p in sys.argv[1:4]]
    for case in CASES:
        daily,trades,paid,result = simulate(*inputs,float(sys.argv[4]),case)
        best = max(daily,key=lambda x:x[10])
        print(case,result,best[0],best[10],max(r[11] for r in daily))
        print([t[0] for t in trades])


def crosscheck(a, quote):
    """Independent diagnostic. Keep separate from enterprise valuation."""
    if a["kind"] != "standard" or quote != a.get("currency"):
        raise ValueError("Sektor eller valuta kräver separat kontroll")
    annual = a["annual"]
    years = sorted(annual)[-3:]
    if len(years)!=3 or any(int(y[:4])-int(x[:4])!=1 for x,y in zip(years,years[1:])):
        raise ValueError("Ofullständig historik")
    flows = [annual[y]["fcf"]/annual[y]["sharesDiluted"] for y in years]
    if min(flows)<=0:
        raise ValueError("Negativt eller noll kassaflöde")
    return {k:intrinsic(median(flows),*v) for k,v in CASES.items()}

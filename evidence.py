"""Public disclosures, explicitly dated and manually reviewed."""

NOTES = {
    "Nvidia": (
        "2026-10-25",
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm",
        "Två direktkunder motsvarade 18 respektive 17 % av kundfordringarna. Det är ingen uppgift om andel av försäljningen.",
        "Följ kundfordringar mot försäljning, kundernas egna chip, exportvillkor och eventuellt längre kredittider.",
    ),
    "Microsoft": (
        "2026-09-30",
        "https://www.microsoft.com/en-us/Investor/events/fy-2027/earnings-fy-2027-q1",
        "Ledningen rapporterade 48 % tillväxt i Azure.",
        "Jämför kassaflöde efter datacenterinvesteringar med molnintäkter. Kan kunder flytta arbetslaster till billigare plattformar?",
    ),
    "ASML": (
        "2026-09-27",
        "https://www.investor.asml.com/news-releases/news-release-details/asml-reports-eu11.7-billion-total-net-sales-and-eu5.0-billion-net-income-q3-2026",
        "Bolaget redovisade cirka 11,7 miljarder euro i kvartalsomsättning.",
        "Pröva om exportbegränsningar eller senarelagda kundinvesteringar försvagar efterfrågan trots tekniskt försprång.",
    ),
    "Atlas Copco": (
        "2026-09-30",
        "https://www.atlascopcogroup.com/en/media/press-releases/2026/2026-q3",
        "Orderingången steg organiskt 25 %. Ledningen förväntade oförändrad kundaktivitet på kort sikt.",
        "Skilj serviceintäkter från utrustningsförsäljning och granska kundaktiviteten i nästa rapport.",
    ),
    "NKT": (
        "2026-09-30",
        "https://investors.nkt.com/files/Financial_reports/2026/nkt-q1-q3-2026--webcast.pdf",
        "Grid Solutions & Accessories rapporterade negativ organisk tillväxt om 7 % mot ett starkt jämförelsekvartal.",
        "Skilj enskilda reparationer från återkommande efterfrågan. Kontrollera rörelsekapital och projektförskott.",
    ),
    "AstraZeneca": (
        "2026-09-30",
        "https://www.astrazeneca.com/media-centre/press-releases/2026/9m-and-q3-2026-results.html",
        "Bolaget rapporterade tolv positiva fas III-utfall hittills under året.",
        "Jämför nya produktintäkter med patentutgångar och förseningar. Positiva studier garanterar inte försäljning.",
    ),
    "Tele2": (
        "2026-09-30",
        "https://www.tele2.com/investors/reports-and-presentations/tele2-reports-third-quarter-2026-results-record-high-cash-flow/",
        "Tele2 beskrev rekordhögt kassaflöde till ägarna under kvartalet.",
        "Skilj prishöjningar från kundtapp och kontrollera om uppskjutna nätinvesteringar tillfälligt lyfter kassan.",
    ),
    "Novo Nordisk": (
        "2026-09-30",
        "https://www.novonordisk.com/content/dam/nncorp/global/en/investors/pdfs/financial-results/2026/Q3-2026-full-presentation.pdf",
        "Justerad kvartalsförsäljning uppgick till cirka 79,2 miljarder danska kronor.",
        "Granska nettopriser, ersättningsvillkor och konkurrens innan ett marknadsandelsantagande görs.",
    ),
}
GUIDE = "https://investor.asml.com/news-releases/news-release-details/q2-2026-financial-results"


def evidence(n, a):
    period = max(a["quarters"], default=None)
    if n not in NOTES or NOTES[n][0] != period:
        return ["Ingen granskad notering för aktuell period."]
    _, url, fact, risk = NOTES[n]
    text = [f"[Rapport {period}]({url}) · {fact}", risk]
    if n == "ASML" and a.get("currency") == "EUR":
        actual = a["quarters"][period].get("revenue")
        if actual:
            status = "inom" if 11e9 <= actual <= 12e9 else "utanför"
            text.append(
                f"[Tidigare prognos]({GUIDE}) · Utfallet {actual/1e9:.2f} miljarder euro låg {status} intervallet 11–12. En observation räcker inte för att betygsätta ledningen."
            )
    return text

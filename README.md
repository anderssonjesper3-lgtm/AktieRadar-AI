# AktieRadar · månadsanalys

[Samlad testkörning](SAMTEST.md) · [Metod och testplan](TESTPLAN.md)

[Äldre pilotrapport · 8.3](PILOT83.md)
[Föregående pilotrapport · 8.2](PILOT82.md)
[Första körningen](PILOT.md) · [Metodstudie](FAS-1.md)

GitHub Actions kör **AktieRadar månadsanalys** den 21:a varje månad kl. 04.17 UTC. Manuellt startas samma flöde med **Run workflow**. Kodändringar kör tester och en ändring märkt `[full-run]` kör hela kedjan. Inga order läggs. Lokalt krävs Python 3.11+, curl, engelska månadsnamn och en ny katalog.

```sh
python3 -m unittest -v
python3 engine.py raw
```

## Läs rapporten

Öppna körningens sammanfattning eller hämta artefakten **research** (90 dagar). Spara underlagen för längre uppföljning. Schemat och webbkällorna kan fallera. Kontrollera datum, status och faktisk täckning varje gång.

1. `coverage.json` visar vilka rader som gick att testa från de synliga listorna hos Stock Analysis över Stockholm och Nasdaq-100. Urvalet kan inkludera mindre bolag. Dubbletter tas bort efter namn inom respektive lista. Sektorspärren använder namn och kräver manuell kontroll.
2. Förtestet kräver positiv ROIC i tre år och i nuläget, positiv P/E, P/FCF och EV/EBIT samt nettoskuld/EBITDA på högst 3. Poängen summerar lägsta av aktuell ROIC, treårsmedianen och 30 %, plus EBIT/EV och FCF/pris begränsade till 15 % vardera. Högst 15 per lista går vidare utöver tio fasta bolag. Det kan missgynna investeringsintensiva bolag. Se `universe.json`.
3. `analysis.json` innehåller beräkningar och källor. `report.md` visar högst fem fall med giltig modell och matchande kursdatum. Faktorrankningen längre ned är ett separat jämförelsemått.
4. `signal.txt` har en granskningslista i watch. ranking är den del som dessutom har minst 20 % marginal mot det lägre av basvärde och normaliserat värde och klarar kontrollerna i engine.assess. Godkända fall visas först, sedan sorteras varje grupp på marginal, färre varningar och faktorpoäng. Tom ranking är ett giltigt utfall. Marginalen är 1 − pris/värde. Den kan bli lägre än −100 % och är ingen prognos för kursförlust. Gränserna är experimentella.
5. Kontrollera rapporter, nyheter, konjunktur, sektormodell, konkurrenter och investeringskedjor separat före beslut. De två svenska specialmodellerna måste uppdateras vid nya rapporter. Privata portföljer och beslutsdagböcker ska hållas utanför GitHub.

## Vad beräknas?

Stock Analysis ger rapportdata i rapportvaluta och färdiga multiplar. För fem emittenter matchas senaste helårets omsättning, tillgångar och bruttovinst mot [SEC Companyfacts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) inom 0,5 procent. Övriga får en varning. USA-noteringarna används för AZN, NVO och ASML. Prisutveckling i noteringsvaluta. Ingen SEK-avkastning.

En experimentell jämförelse mellan godkända bolag ger lika vikt åt fem mått. För varje mått räknas hur många procent av övriga bolag som har lägre värde. Lika får halv poäng. Medelvärdet avrundas till två decimaler. Högre är bättre. Måtten är bruttovinst/tillgångar och omsättningstillväxt senaste helåret samt källans aktuella ROIC, 1/(EV/EBIT) och 1/(P/FCF). Endast positiva nämnare. Poängen är urvalsberoende och säger inget om sannolikhet. Bank och investmentbolag kräver egna modeller. En jämförelse över branscher kan gynna kapitalsnåla företag.

Separat visas 20 handelsdagars justerad kursförändring och en Piotroski-variant där bl.a. kassainflöde från emission är en approximation. Alla nio signaler krävs för summa. Flera andra mått finns i JSON, inklusive förenklad Greenblatt-kapitalavkastning med redovisat rörelsekapital. Lager, marginaler, kassaflöde och belåning granskas med enkla flaggor.

Känslighetsanalysen använder FCF/pris som förenklad ägarkassaflödesproxy, 10 procent avkastningskrav, fem år med −5, 5 eller 15 procent tillväxt, därefter 2 procent. Omvänd beräkning söker den tillväxt som motsvarar priset. Ingen fullständig WACC- eller FCFE-modell. Dessa antaganden används inte för rangordning.

## Återstår före investeringsbruk

Kvalitativ rapportläsning, ledning och konkurrensfördelar, makro, estimatrevideringar, nyheter, sektorspecifik värdering, full QMJ, historiska publiceringstidpunkter, valutor, utdelningar och validering mot index är öppna frågor. Fem års aktuella serier kan innehålla efterhandskorrigeringar. Använd dem inte som historiskt blindtest. Ingen privat ekonomisk information ska läggas in här.

## [8.1 · Fördjupning och resultat](PILOT81.md)

Det nya stresstestet ligger efter det ursprungliga urvalet. Ett högt urvalsresultat kan sammanfalla med en spärrad värdering. De äldre beräkningarna under sensitivity finns kvar som jämförelse. Se valuation i analysis.json för den nya modellen.

- FCFF kommer från leverantörens unleveredFCF. För att undvika att blanda valutor härleds EV i rapportvaluta via EBIT gånger EV/EBIT. Kvoten EV/börsvärde används för att räkna om till eget kapital. EV-bryggan antas oförändrad.
- Förenklad WACC väger 10 % antaget eget avkastningskrav med aktuell bokförd skuld till historisk räntekostnad/skuld efter effektiv skatt. Individuella riskpremier och marknadsräntor saknas. Fem års stress, bas och starkt scenario har −5, +5 och +12 % årlig FCFF-tillväxt och WACC-justering +2, 0 och −1 procentenhet. Evig tillväxt 2 %. Ingen sannolikhetsviktning.
- Säkerhetsmarginal = 1 − pris/värde. Negativa tal är inte prognoser om kursfall. Omvänd DCF söker tillväxt mellan −80 och +100 %. Historik testar median FCFF/EBIT från positiva EBIT-år med dagens EBIT. Utanför 0,33–3 gånger medianen spärras värderingen. Gränser är arbetshypoteser.
- Separat kursövning för 3, 5 och 10 år antar samma tillväxt för FCF per aktie som i scenarierna, därefter 2 %. Slutlig P/FCF antas halvvägs mellan dagens multipel och 12,75. Detta är varken totalavkastning eller prognos.
- För bank beräknas indikativt uthålligt ROE-krav som g + P/B × (avkastningskrav − g). Inget köpbetyg. Investmentbolag inväntar verifierat substansvärde per aktie.
- Förutom tidigare kontroller granskas periodmatchning, summan operativt kassaflöde mot summan nettovinst, terminalandel och hypotetisk ränteökning. Avvikande siffror kräver primärkällor. Rapporten är ett forskningsunderlag.

## 8.2 · Pröva vad som kan kullkasta tesen

Den första rangordningen är oförändrad. Granska kontrollpunkterna för varje bolag innan poängen tolkas. Analysen i review.py är en fristående kontroll. I analysis.json finns resultat per bolag under review.

- Fem helår ger fyra tillväxtintervall. Vi jämför senaste EBIT-marginal med föregående fyra års median. En ökning över fem eller minskning över två procentenheter utlöser en fråga om uthållighet. Redovisad FoU divideras med omsättningen. Det mäter insats, inte innovationsförmåga.
- Avkastning på tillkommande kapital uppskattas som förändringen i EBIT efter 25 % schablonskatt dividerad med förändringen i kapital (eget kapital plus skuld minus kassa). Vi jämför de två senaste årens medel med de två första årens. Vid icke-positiv start eller högst 10 % kapitalökning utelämnas måttet. Förvärv och återköp kan förvränga resultatet.
- Räntetäckning stresstestas separat med 10 % omsättningstapp, tre procentenheter lägre EBIT-marginal och två procentenheter högre ränta på hela skulden. Färre än tre gånger utlöser kontroll av finansieringen. Saknad FCF-avkastning hindrar värdering men inte denna beräkning.
- I ett räkneexempel växer FCFF i historisk omsättningstakt begränsad till −5 till +12 % i fem år. Nästa kolumn ändrar endast WACC med +2 procentenheter. Försiktigt fall använder dessutom högst 5 % tillväxt och den lägre av aktuell och normaliserad kassaflödesbas. Negativt modellvärde innebär att beräknat företagsvärde inte täcker bryggan till eget kapital.
- Trösklarna är oprövade hypoteser. Räntestress är en simulering. Kundkoncentration, produktframgångar, ledning och konkurrensfördelar kräver fortsatt källgranskning. Ingen automatiserad handel eller ändring av portföljen.

## 8.3 · Sektorsanalys

Två versionsbundna läsare hämtar Investors och Handelsbankens rapportmeddelanden för tredje kvartalet 2026 under fetch. Kör med en ny katalog. Äldre lokala underlag utan rapportfiler ger spärr. Resultaten finns i rapporten och i sector i analysis.json. Bolagen står utanför den generella poänglistan.

- Investor A jämförs med justerad substans per aktie vid kvartalsslutet i tre scenarier. Premie = ojusterad stängningskurs / antagen substans − 1. Ingen uppdaterad portföljvärdering mellan kvartalen.
- Handelsbanken A jämförs med uthållighetskravet g + P/B × (avkastningskrav − g) vid konstant tillväxt 2 %. P/B kommer från Stock Analysis. Kvartalets räntabilitet är en separat observation. Kapitalstressen drar två procentenheter från CET1 vid oförändrat krav.
- Rapportlänkar och läsare i sectors.py måste granskas och uppdateras varje kvartal. Ny rapportperiod, underlag äldre än 125 dagar, inkonsekventa kursdatum och oförenliga kapitaluppgifter stoppar beräkningarna. Källformat kan ändras. Ingen automatisk hämtning av nya rapportlänkar.

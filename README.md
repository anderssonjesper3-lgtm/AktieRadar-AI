# AktieRadar 8 · pilot för bolagsanalys

[Första körningen](PILOT.md) · [Metodstudie](FAS-1.md)

I GitHub Actions väljer du **AktieRadar pilot → Run workflow** för att hämta nya data och visa rapporten under Summary. En push kör endast tester. Ingen timer eller handel. Kör lokalt för att behålla hela underlaget (Python 3.11+, curl, engelska månadsnamn).

```sh
python3 -m unittest -v
python3 radar.py fetch raw
python3 radar.py report raw
```

Använd en ny katalog varje gång. Rapporten och analysis.json innehåller utfall, källadresser, bolag, års- och kvartalsserier, SEC-kontroller och antagandebaserade scenarier. Spara katalogen privat för revision. Actions sparar endast sammanfattning och körlogg. Dagens datum avgör färskhet. Felkod 2 betyder för få godkända bolag. Externa webbformat kan ändras. Kontrollera datavillkor innan schemaläggning eller större urval.

## Vad beräknas?

Stock Analysis ger rapportdata i rapportvaluta och färdiga multiplar. För fem emittenter matchas senaste helårets omsättning, tillgångar och bruttovinst mot [SEC Companyfacts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) inom 0,5 procent. Övriga får en varning. USA-noteringarna används för AZN, NVO och ASML. Prisutveckling i noteringsvaluta. Ingen SEK-avkastning.

En experimentell jämförelse mellan godkända bolag ger lika vikt åt fem mått. För varje mått räknas hur många procent av övriga bolag som har lägre värde. Lika får halv poäng. Medelvärdet avrundas till två decimaler. Högre är bättre. Måtten är bruttovinst/tillgångar och omsättningstillväxt senaste helåret samt källans aktuella ROIC, 1/(EV/EBIT) och 1/(P/FCF). Endast positiva nämnare. Poängen är urvalsberoende och säger inget om sannolikhet. Bank och investmentbolag kräver egna modeller. En jämförelse över branscher kan gynna kapitalsnåla företag.

Separat visas 20 handelsdagars justerad kursförändring och en Piotroski-variant där bl.a. kassainflöde från emission är en approximation. Alla nio signaler krävs för summa. Flera andra mått finns i JSON, inklusive förenklad Greenblatt-kapitalavkastning med redovisat rörelsekapital. Lager, marginaler, kassaflöde och belåning granskas med enkla flaggor.

Känslighetsanalysen använder FCF/pris som förenklad ägarkassaflödesproxy, 10 procent avkastningskrav, fem år med −5, 5 eller 15 procent tillväxt, därefter 2 procent. Omvänd beräkning söker den tillväxt som motsvarar priset. Ingen fullständig WACC- eller FCFE-modell. Dessa antaganden används inte för rangordning.

## Återstår före investeringsbruk

Kvalitativ rapportläsning, ledning och konkurrensfördelar, makro, estimatrevideringar, nyheter, sektorspecifik värdering, full QMJ, historiska publiceringstidpunkter, valutor, utdelningar och validering mot index är öppna frågor. Fem års aktuella serier kan innehålla efterhandskorrigeringar. Använd dem inte som historiskt blindtest. Ingen privat ekonomisk information ska läggas in här.

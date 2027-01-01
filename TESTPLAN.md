# AktieRadar · samlad testomgång

[Provkörning](SAMTEST.md) · [Första daterade urvalet](urval-2027-01-01.txt)

Frys modellen under testet. Granska hela listan även när en värdering saknas. Ingen individuell rekommendation, automatisk handel eller åtkomst till bankkonto. Ingen privat ekonomisk information i GitHub.

## Vad ska vi kontrollera?

1. Följ skillnaden mellan fundamentalt urval och värdering. De fem befintliga faktorerna i README har oförändrade vikter. Testa om ordningen ändras när ett mått i taget utelämnas. En spärrad värdering ska synas även vid hög placering.
2. Jämför avkastning på kapital (ROIC) med medianen för två utvalda jämförelsebolag med högst 100 dagars skillnad i periodslut. Se peers.py och källänkar i rapporten. Bolagen har olika produktmix. Starka marginaler eller hög relativ ROIC är skäl att granska kundlojalitet och byteskostnader, inte bevis för konkurrensskydd.
3. Redovisa skillnaden mellan högsta och lägsta bruttomarginal under fem år. Granska om pris, volym, valuta eller kostnad styrt utvecklingen. Högre avkastningskrav lägger två procentenheter på eget kapital och behåller finansieringsmixen. Det är en känslighetsanalys utan skattad bolagsspecifik riskpremie.
4. Rapportnoteringarna i evidence.py har källor och gäller bara den granskade perioden. ASML har en kontroll av tidigare guidning. Ny rapport kräver ny granskning. Vid ändrade förutsättningar dokumenteras skäl både för och emot fortsatt ägande.
5. FRED-data visas i ursprungliga enheter med högst sju dagars fördröjning. SEC Form 4 och 4/A räknas för Nvidia och Microsoft. Kontrollera transaktionskod, belopp, ersättningsprogram och datum innan någon slutsats dras. Inga notiser skickas.
6. Den sparade pilotrapporten använder samma bokslutsunderlag och kurser som tidigare körning för jämförbarhet, kompletterade med jämförelsebolag och omvärld. Alla bolag är inte verifierade mot officiella rapporter. Inga rader med saknade värden ersätts med branschsnitt.

## Reproducerbarhet

Kör kommandona i README med en ny lokal katalog per körning. Spara hela den katalogen privat för revision. Nya webbhämtningar kan ge andra siffror. GitHub Actions kör tester vid kodändring. Manuell körning ger rapport och signal i artefakten research. Ingen schemaläggning. Arkivera signalen innan nästa steg.

## Virtuell utvärdering i SEK

Kör python3 monthly.py private/events.json med en tidsordnad lista. Varje post kräver signal (innehåll från signal.txt), day (nästa observerade handelsdatum inom 31 dagar), sek (objekt med verklig ojusterad kurs omräknad till SEK för varje valt eller ägt instrument) och total_index_sek (samma dags globala totalavkastningsindex i SEK). Använd samma börsnotering över tid. dividend är nettoutdelning i SEK per gammal aktie, split en multiplikator och exit slutbetalning i SEK per ny aktie vid utträde. Dessa är valfria objekt per bolag. Kontrollera handelsdagar, valutakurser, avnoteringar och utdelningar externt.

Standardexperimentet fördelar 1 000 kr och tidigare kassa i fem lika budgetar för hela aktier. Oanvänd kassa rullas vidare. Index köps fraktionellt. Inga automatiska försäljningar. Kör replay med fixed och rate för avgifter, annars noll. Det är en mekanisk kontrollgrupp, inte en instruktion att dela riktiga småköp i fem. Ingen verklig avkastning har hittills mätts. Historiska tester kräver då kända rapportversioner och även avnoterade bolag. Ändra inte vikter på grundval av pilotresultatet.

## Privat planering utanför GitHub

python3 private_plan.py private/plan.json läser deposit i SEK, limits som högsta vikt per emittent samt positions som lista med id, value i SEK, target som andel och weights med underliggande emittentvikter (direktaktie får 1 för sin emittent). Ange whole och price i SEK för heltalsköp. blocked och leveraged utesluter påfyllning. Målandelar ska summera till ett. Oidentifierade andelar räknas försiktigt mot varje gräns. Funktionen fyller de största underskotten först och säljer aldrig. Den kräver uppdaterade målvikter och fondinnehav. Den verkliga portföljen är inte importerad.

commodity i private_plan.py räknar terminskurvans annualiserade lutning, lagerförändring och utbudsbalans från manuella jämförbara indata. Avgiften visas separat. Lutningen är inte faktisk rullavkastning. Inget råvaruflöde är anslutet.

## Kvar innan skarp drift

Bredare marknadstäckning, återkommande granskning av nya rapporter och bolagshändelser, kvalitetssäkrade fond- och råvarudata, längre historik med publiceringstidpunkter samt oberoende utvärdering. Inga självlärande vikter aktiveras innan det finns tillräckligt med data.

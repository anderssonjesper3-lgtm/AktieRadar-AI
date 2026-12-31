# AktieRadar · forskningspilot 2026-12-31

Urval för granskning, ej köpråd. Ofullständig validering.

Fem för granskning: Nvidia, AstraZeneca, ASML, Microsoft, Tele2

|Bolag|Helår|Kvartal|SEC träffar|F-proxy|Poäng|Spärr / observation|
|---|---:|---:|---:|---:|---:|---|
|Investor|5|20|–|–|–|kräver substansvärde och substansrabatt, Ingen oberoende kontroll|
|Handelsbanken|5|20|–|–|–|kräver CET1 och kreditförluster, Ingen oberoende kontroll|
|Tele2|5|20|–|–|36.0|Ingen oberoende kontroll, Lager växer snabbare än försäljning|
|NKT|5|20|–|–|–|saknar yield_fcf, Ingen oberoende kontroll, Lager växer snabbare än försäljning|
|Atlas Copco|5|20|–|5|28.0|Ingen oberoende kontroll|
|AstraZeneca|5|20|3/3|7|52.0|Bruttomarginalen steg inte|
|Novo Nordisk|5|20|2/3|–|–|SEC-avvikelse, Bruttomarginalen steg inte, Lager växer snabbare än försäljning|
|ASML|5|20|3/3|6|48.0|–|
|Microsoft|5|20|3/3|5|40.0|Bruttomarginalen steg inte, Lager växer snabbare än försäljning|
|Nvidia|5|20|3/3|3|96.0|Bruttomarginalen steg inte, Kassaflöde ej över vinst|

## Underlag för jämförelsen

Alla värden i procent. Tillväxt avser senaste helåret. 20 handelsdagar visas separat.

|Bolag|Bruttovinst/tillgångar|ROIC|EBIT/EV|FCF/pris|Omsättningstillväxt|20 dagar|
|---|---:|---:|---:|---:|---:|---:|
|Nvidia|74.21|134.17|7.36|4.52|65.47|-12.63|
|AstraZeneca|42.07|18.00|5.40|3.74|8.63|-3.20|
|ASML|34.13|91.00|3.39|4.29|15.58|2.64|
|Microsoft|29.73|28.45|4.66|1.75|17.79|-2.80|
|Tele2|20.73|13.62|5.22|7.94|1.04|3.80|

## Manuell kontroll före beslut

Granska kundberoende, konkurrenter, kapitalbehov, ledningens prognoshistorik, räntestress och vad som skulle kullkasta tesen. Inga kvalitativa poäng har antagits.

## 8.1 · Stresstest av priset

Värde per 100 i marknadspris. Krav är årlig FCFF-tillväxt under fem år för att motivera priset. Historik använder femårsmedianen för kassaflöde per EBIT i basfallet.

|Bolag|WACC|Stress|Bas|Stark|Historik|Krav|Säkerhetsmarginal i bas|
|---|---:|---:|---:|---:|---:|---:|---:|
|Tele2|8,5 %|47|115|196|90|2,2 %|13,3 %|
|Atlas Copco|9,7 %|21|42|66|41|26,4 %|-135,7 %|
|AstraZeneca|9,3 %|10|28|49|58|32,9 %|-255,7 %|
|ASML|10,0 %|20|35|53|38|33,5 %|-184,2 %|
|Nvidia|9,9 %|19|36|54|66|32,4 %|-179,3 %|

### Illustrativa årliga kursförändringar i basfallet

Separat P/FCF-test utan utdelning eller valutaeffekt. Se antagandena i README.

|Bolag|3 år|5 år|10 år|
|---|---:|---:|---:|
|Tele2|5,2 %|5,1 %|3,6 %|
|Atlas Copco|-6,8 %|-2,2 %|-0,1 %|
|AstraZeneca|-5,1 %|-1,2 %|0,4 %|
|ASML|-3,6 %|-0,3 %|0,9 %|
|Nvidia|-3,0 %|0,1 %|1,1 %|

### Kontrollpunkter

- Investor · kräver substansvärde och substansrabatt
- Handelsbanken · Kontrollera CET1, kreditförluster och uthållig ROE
- Bankens indikativa ROE-krav vid 10 % avkastningskrav och 2 % tillväxt är 15,2 %. Bokförd ROE är 12,1 %.
- Tele2 · Känslig för kassaflödesbas
- NKT · saknar yield_fcf
- Novo Nordisk · SEC-avvikelse
- Microsoft · Avvikande FCFF/EBIT mot femårshistoriken. Granska investeringar och rörelsekapital
- Nvidia · Granska resultatomvandling till kassa

## 8.2 · Kapital, motargument och stresstest

De två första värdekolumnerna visar modellvärde per 100 i pris. Endast räntan ändras mellan dem. Streck betyder otillräckligt underlag.

|Bolag|Omsättning/år|Lägsta EBIT-marginal|Avkastning på nytt kapital¹|FoU/omsättning|Räntetäckning i stress|Testtillväxt|Värde|+2 procentenheter|Försiktigt|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|Tele2|2,8 %|18,1 %|–|–|3,6×|2,8 %|102,9|73,6|56,0|
|NKT|18,2 %|1,3 %|–|–|7,0×|–|–|–|–|
|Atlas Copco|11,0 %|20,9 %|18,0 %|4,1 %|16,9×|11,0 %|54,7|42,6|32,1|
|AstraZeneca|11,9 %|7,7 %|–|23,6 %|6,0×|11,9 %|40,4|29,3|19,9|
|ASML|15,1 %|30,7 %|68,1 %|14,4 %|80,2×|12,0 %|46,1|36,9|28,5|
|Microsoft|13,7 %|41,8 %|17,0 %|10,7 %|23,2×|–|–|–|–|
|Nvidia|68,3 %|20,7 %|85,7 %|8,6 %|130,4×|12,0 %|47,3|37,5|28,7|

¹ Uppskattning baserad på förändring i redovisat kapital och rörelseresultat. Se README för antaganden.

### Frågor inför granskning

- **Investor** · Analys spärrad. kräver substansvärde och substansrabatt
- **Handelsbanken** · Analys spärrad. kräver CET1 och kreditförluster
- **Tele2** · Marginalen ligger mer än fem procentenheter över tidigare median. Hur mycket är tillfälligt? Kapitalökningen är liten, negativ eller okänd. Kontrollera återköp och förvärv. Separat FoU-post saknas. Kontrollera även aktiverad utveckling. Försiktig kalkyl understiger priset. Kontrollera uthålligt fritt kassaflöde.
- **NKT** · Kapitalökningen är liten, negativ eller okänd. Kontrollera återköp och förvärv. Separat FoU-post saknas. Kontrollera även aktiverad utveckling. saknar yield_fcf
- **Atlas Copco** · Vilka nya produkter har bidragit till försäljningen i förhållande till FoU-kostnaden? Försiktig kalkyl understiger priset. Kontrollera uthålligt fritt kassaflöde.
- **AstraZeneca** · Kapitalökningen är liten, negativ eller okänd. Kontrollera återköp och förvärv. Vilka nya produkter har bidragit till försäljningen i förhållande till FoU-kostnaden? Försiktig kalkyl understiger priset. Kontrollera uthålligt fritt kassaflöde.
- **Novo Nordisk** · Analys spärrad. SEC-avvikelse
- **ASML** · Vilka nya produkter har bidragit till försäljningen i förhållande till FoU-kostnaden? Försiktig kalkyl understiger priset. Kontrollera uthålligt fritt kassaflöde.
- **Microsoft** · Vilka nya produkter har bidragit till försäljningen i förhållande till FoU-kostnaden? Avvikande FCFF/EBIT mot femårshistoriken. Granska investeringar och rörelsekapital
- **Nvidia** · Marginalen ligger mer än fem procentenheter över tidigare median. Hur mycket är tillfälligt? Vilka nya produkter har bidragit till försäljningen i förhållande till FoU-kostnaden? Försiktig kalkyl understiger priset. Kontrollera uthålligt fritt kassaflöde.

# Automatická kontrola PM2,5 a vlastní zkouška

Příklady se spouštějí ze složky analysis. Pro kontrolu jednoho CSV stačí Python, pandas a NumPy. Pro celou analýzu jsou závislosti v requirements.txt. Příklady nepoužívají databázi ani síť.

```powershell
python interval_quality.py fixtures/pm25/faults.csv --control fixtures/pm25/clean.csv --labels fixtures/pm25/labels.csv --out vysledek.csv
python interval_quality.py fixtures/pm25/single/ramp.csv --control fixtures/pm25/clean.csv --labels fixtures/pm25/single/ramp_labels.csv --out zmena.csv
python interval_quality.py moje.csv --out moje_vysledky.csv
python interval_quality.py --generate nova_sada
python -m unittest discover -s . -p "test*.py"
```

Generátor používá počáteční hodnotu 42. Vytvoří čistý průběh, jeho kopii se šesti změnami, popis změn a šest samostatných dvojic v adresáři single. Cílová složka musí být prázdná. Výstup --out smí přepsat starší výsledkový soubor.

## Vlastní vstup

Nejjednodušší je zkopírovat clean.csv a na jedné stanici přepsat vybrané hodnoty. Zachovejte pořadí časů, kódy stanic a okamžiky začátku a konce. Řádky lze seřadit i podle stanice. Při vlastní sadě uvádějte nejméně sloupce time,station,pm25. Například začátek souboru může vypadat takto.

```csv
time,station,pm25,status
2026-01-01T00:00:00Z,001,19.82,OK
2026-01-01T00:00:10Z,001,20.05,OK
2026-01-01T00:00:20Z,001,,Timeout
```

Použijte celé desetiminutové intervaly od 00. do 590. sekundy. Čas je v UTC s krokem 10 s. Čas bez zóny se chápe jako UTC. Pro chybějící hodnotu na hranici ponechte časový řádek a prázdnou koncentraci. Uvnitř se mezery doplní jako chybějící hodnoty. Dvojici čas a stanice nelze opakovat. Koncentrace se uvádí v µg/m³ s desetinnou tečkou. Za platné se považují nezáporné konečné hodnoty se stavem OK, None nebo bez stavu. Pro porovnání stanic použijte přesně tři stanice umístěné vedle sebe. Před změnou ponechte alespoň hodinu bez vložené poruchy a za ní hodinu pro sledování návratu.

Pro vyhodnocení konkrétní poruchy přidejte samostatný soubor šablonou podle labels.csv. Jeho časy musí ležet na mřížce a uvnitř dat. Konec se do poruchy nezapočítá.

```csv
type,station,start,end,expected
moje_spicka,001,2026-01-01T01:01:10Z,2026-01-01T01:01:20Z,HampelOutlier
```

```powershell
python interval_quality.py moje.csv --control fixtures/pm25/clean.csv --labels moje_chyby.csv --out vlastni_test.csv
```

Volba --control vyžaduje stejnou mřížku a kódy stanic. Vrátí pouze nová označení dané kontroly oproti nezměněné řadě. Bez kontroly se posuzuje překryv, který sám neprokazuje účinek vložené chyby. Bez popisu chyb skript jen vypíše varování. Překryv je na úrovni intervalu, neumí určit přesnou pozici poruchy.

| Změna | Očekávaná kontrola | Podmínka |
|---|---|---|
| spike | HampelOutlier | Odchylka od mediánu předchozích 31 pozic při alespoň 16 hodnotách přes 6,05násobek robustní škály |
| freeze | SampleFlatline | 30 po sobě jdoucích shodných platných hodnot |
| noise | ExcessiveNoise | Medián alespoň 45 absolutních diferencí v intervalu nad 3 µg/m³ i nad 20 % mediánu |
| shift, ramp | CrossStationDeviation | Odchylka logaritmu poměru vůči skupině nad šestinásobek škály a rozdíl přes 5 µg/m³ |
| weak | none | V kontrolním příkladu se při zvýšení o 0,05 µg/m³ neočekává hlášení |

Škála je 1,4826násobek MAD. Dolní mez u špičky je větší z 0,5 µg/m³ a 5 % mediánu. Mezistaniční test vyžaduje čtyři hodnoty každé stanice za minutu, alespoň 30 platných poměrů z předchozích 60 minut a používá dolní mez škály 0,03. Poměr je podíl minutového mediánu cílové stanice a mediánu tří minutových mediánů po přičtení 1 µg/m³ k čitateli i jmenovateli.

Výsledek pass znamená očekávaný nález nebo úspěšnou negativní kontrolu. Miss označuje chybějící očekávaný zásah, unexpected nečekanou reakci a unknown nedostatek podkladů. NA ve výstupu znamená, že danou kontrolu nebylo možné vyhodnotit. Čas time je začátek a end_utc konec intervalu. Server ukládá ke konci intervalu. Číslo valid_samples se týká vstupu s vloženou poruchou. Vzorová společná sada dává pět záchytů, splněnou negativní kontrolu a dva další označené intervaly po skončení změn. Čistá sada nemá varování.

## Provozní nastavení

V BE určuje Quality__CoLocatedStations tři kódy oddělené čárkou. Výchozí skupina zahrnuje meteostanice-001, meteostanice-002, meteostanice-003. Použijte ji pouze při společném umístění a po přesunu konfiguraci změňte. Chybějící skupina vyřadí jen vzájemné porovnání. Příznak StatisticalCoverage má informační závažnost. Vypnutá pravidla se neukládají. Monitor stáří vzorků na GET /api/stations/availability se obnovuje po 30 s, mez je přes 120 s. Kontrola D7 zpětně používá přes 60 s. Výpadek sítě a dobíhající frontu samotné stáří měření nerozliší.

Automatické výsledky se vztahují k novým nebo opravovaným agregátům. Dříve uložené úplné intervaly se při změně kódu či prahů samy nepřepočítají. Obnova hledá chybějící agregát nebo jiný počet vzorků. Neodhalí dodatečnou změnu hodnoty v databázi se stejným počtem řádků. GET /api/analysis spouští samostatnou zpětnou analýzu včetně hodinového CUSUM pro PM2,5 (D5). Výsledky se neukládají a nejsou pokynem k mazání vzorků.


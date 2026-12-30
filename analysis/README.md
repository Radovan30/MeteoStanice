# Analytická část

## Trénink modelů PM2,5

[Spuštění, vstupní data, složky modelů a metriky](TRENOVANI.md). Spouštěč `Train-Models.ps1` nabízí volby `tree`, `iforest` a `both`. Pro libovolné časové období použijte `train_models.py`.

## Společný experiment D1–D7

Ze složky analysis po instalaci requirements.txt spusť oba příkazy nad stejným exportem:

```powershell
python anomaly_detection.py "C:\cesta\data_20.12.2026" vysledky_20261220 --from 2026-11-18T19:40:00
python anomaly_detection.py "C:\cesta\data_20.12.2026" vysledky_20261220 --from 2026-11-18T19:40:00 --simulate --seed 20261220
python test_hodnoceni.py
```

Simulace pro tři stanice se uloží do podadresáře SIMULACE_20261220, včetně komprimovaného CSV a referenčních intervalů.
Pro porovnání používej Tabulky/test_*.csv, nikoli souhrn za celý záznam včetně tréninku.
Viz [metodika, definice skóre a omezení](docs/metody/hodnoceni.md).

| Skript | Účel |
|---|---|
| `prepare_db_export.py` | převod exportu tabulek z databáze (CSV bez hlavičky) na čitelný soubor se záhlavím; označí vzorky z doby podpětí |
| `quality_stats.py` | kontrola kvality (úplnost, mezery, události, zpoždění) a popisná statistika, denní chod, korelace, volba okna |
| `reference_station.py` | porovnání stanic při kolokaci a výběr referenční stanice |
| `anomaly_detection.py` | celý běh detekce anomálií: všechny metody D1–D7, epizody, vyhodnocení proti anotacím, grafy |
| `detekce/` | jednotlivé metody detekce, každá ve vlastním modulu a spustitelná samostatně (`python -m detekce.d2_hampel …`); popis metod v [`docs/metody/`](docs/metody/README.md) |
| `detekce/model_export.py`, `model_vyhodnoceni.py` | uložený model D6 (ONNX + joblib) pro použití v Pythonu nebo v backendu, jeho vyhodnocení a křivky ([popis](docs/metody/D6_model.md)) |
| `semisyntetika.py` | semisyntetický experiment: poruchy vložené do kopie reálných dat, více seedů, recall podle typu poruchy ([popis](docs/metody/semisynteticka_data.md)) |
| `generate_demo_data.py` | simulovaná data pro test (nepatří do práce) |

`quality_stats.py` a `anomaly_detection.py` čtou přímo složku s exporty tabulek (`SensorSamples*`, `Stations*`, `DeviceEvents*`, volitelně `StationAnnotations*`):

```powershell
python quality_stats.py "C:\cesta\Databaze_csv" vysledky\Kvalita_a_statistika --from 2026-11-18T19:40:00
python anomaly_detection.py "C:\cesta\Databaze_csv" vysledky\Detekce_anomalii --from 2026-11-18T19:40:00
```

Parametry detektorů jsou ve slovníku `PARAMS` v `detekce/parametry.py` a zapisují se do `vysledky.json`. Princip, vzorce, parametry a omezení každé metody popisuje [`docs/metody/`](docs/metody/README.md). Pro pravidla rozdělení senzorových a provozních referencí, příkazy a výsledky viz [revize experimentu](docs/metody/revize_20261220.md).

## Porovnání stanic a výběr referenční stanice

Skript `reference_station.py` vyhodnotí souběžné měření stanic umístěných vedle sebe (kolokace) a seřadí stanice podle kritérií stanovených předem. Vstupem je export surových 10s vzorků z API. Původní data nemění, výstup ukládá do nové složky s časem běhu.

## Instalace

```powershell
cd analysis
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Data

**Export tabulek z databáze** (CSV bez hlavičky, např. z pgAdmin: `SensorSamples`, `Stations`, `DeviceEvents`) se nejdřív převede:

```powershell
python prepare_db_export.py "C:\cesta\Databaze_csv" data\vzorky.csv
```

Převod doplní kód stanice a sloupec `ExcludedReason`. Hodnota `undervoltage` označí vzorky, kdy napětí článku kleslo pod 3,2 V (souvislé úseky, mezery do 60 s sloučené, plus 60 s po obnovení napětí); při podpětí SPS30 dává nesmyslné hodnoty, přestože hlásí stav OK. Označené vzorky se z porovnání stanic a statistiky vynechají, ale nemažou; detekce anomálií s nimi pracuje, protože je má zachytit.

**Nebo export z API** za období kolokace (UTC, `to` je bez posledního okamžiku):

```
http://192.168.0.102:32778/api/samples/export.csv?from=2026-11-20T00:00:00Z&to=2026-11-27T00:00:00Z
```

Soubor ulož do `analysis/data/` (složka není ve verzování). Do deníku `StationAnnotations` zapiš začátek a konec kolokace (kategorie `Colocation`).

## Spuštění

```powershell
python reference_station.py data\vzorky.csv --out vysledky
python reference_station.py data\vzorky.csv --from 2026-11-20 --to 2026-11-27 --main Pm25 --steps 60,600,3600
```

Test na simulovaných datech (nejsou to naměřená data, do práce nepatří):

```powershell
python generate_demo_data.py --out data\demo_vzorky_SIMULACE.csv
python reference_station.py data\demo_vzorky_SIMULACE.csv --out vysledky_demo
```

## Co skript dělá

1. **Integrita:** duplicity, časy mimo mřížku 10 s, úplnost, mezery delší než 1 min, opakovaně přijaté vzorky, podíl platných vzorků podle stavu senzorů (`integrita.csv`).
2. **Platné vzorky:** veličina se použije jen tehdy, když její senzor hlásí `None` (bez chyby). SPS30 ve stavu `Timeout` (WAIT) se vynechá.
3. **Společné časové kroky:** 1 min, 10 min a 1 h (citlivost na délku okna). Krok s méně než 75 % očekávaných vzorků se vynechá.
4. **Virtuální reference:** každá stanice se porovná s mediánem *ostatních* stanic (bez sebe sama).
5. **Metriky** (`metriky.csv`): bias, MAE, RMSE, Pearson, Spearman, R², Linův koeficient shody (CCC), Demingova regrese, Blandova–Altmanova odchylka a meze shody, šum z 10s dat, drift (Theilův–Senův trend rozdílu za den). U biasu a regrese jsou 95% intervaly spolehlivosti z blokového bootstrapu (bloky 1 h, resp. 6 h), protože sousední hodnoty časové řady nejsou nezávislé.
6. **Pořadí** (`poradi_stanic.csv`): součet pořadí v kritériích šum přepočtený na měřítko reference (šum ÷ Demingova směrnice), korelace, |drift reziduí| po odečtení lineárního vztahu a podíl platných vzorků; při shodě rozhoduje CCC. Souhrn upozorní na prakticky shodné stanice (šum do 5 %, korelace do 0,005, úplnost do 0,5 p. b., rozdíl driftu za období pod 2 % úrovně).
7. **Grafy** (SVG a PNG, české popisky): časové řady, bodové grafy proti mediánu ostatních s Demingovou přímkou, Blandovy–Altmanovy grafy a rozdíl proti ostatním v čase.

## Proč pořadí nestojí na biasu

Bez referenčního přístroje nejde určit, která stanice má správnou úroveň. Medián ostatních vždy zvýhodní stanici, která leží „uprostřed“, i když je nejhlučnější. Ukázal to test na simulovaných datech: stanice s největším šumem a driftem vyšla podle CCC a biasu jako nejlepší, protože ležela mezi přesnou stanicí a stanicí se zesílením +15 %. Systematickou odchylku lze navíc později korigovat, šum a drift ne. Pořadí proto stojí na přesnosti a stabilitě, bias a CCC se jen vykazují.

Dvě stanice, které se liší jen zesílením nebo posunem, skript bez reference nerozliší a vypíše, že je jejich pořadí v mezích nejistoty. To je správný výsledek, ne chyba. Rozhodnout mezi nimi může jen externí reference (ČHMÚ) nebo výměna senzorů.

Výsledkem je **vzájemné sjednocení stanic, ne absolutní kalibrace**. Platí jen pro stanice umístěné vedle sebe.

## Délka kolokace

Skript upozorní, když je souběžných dat méně než 5 dní nebo nejsou pokryté všechny hodiny dne, a vypíše rozsah PM2,5 (P5–P95). Kromě počtu dní je důležitá pestrost podmínek: nízké i vyšší koncentrace, den i noc, vyšší vlhkost. Pět dní stabilního počasí s nízkým znečištěním dá méně spolehlivý výsledek než týden se změnou počasí.

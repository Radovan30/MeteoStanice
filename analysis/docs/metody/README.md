# Detekce anomálií – přehled metod

Detekce pracuje se surovými 10s vzorky (tabulka `SensorSamples`) a hodnotí každou stanici zvlášť. Hlavní veličinou je koncentrace PM2,5. Každá metoda je v samostatném modulu balíčku [`detekce/`](../../detekce) a lze ji spustit samostatně. Skript [`anomaly_detection.py`](../../anomaly_detection.py) spustí všechny metody najednou, sestaví epizody, vyhodnotí metody proti anotacím a vykreslí grafy.

| Kód | Metoda | Modul | Typ | Co hledá | Dokumentace |
|---|---|---|---|---|---|
| D1 | Kontrola rozsahu | `d1_rozsah.py` | pravidlová | hodnota mimo měřicí rozsah senzoru | [D1_rozsah.md](D1_rozsah.md) |
| D2 | Hampelův filtr | `d2_hampel.py` | statistická (robustní) | krátké špičky a skoky v řadě jedné stanice | [D2_hampel.md](D2_hampel.md) |
| D3 | Porovnání mezi stanicemi | `d3_mezi_stanicemi.py` | statistická (prostorová) | stanice se odchýlí od ostatních | [D3_mezi_stanicemi.md](D3_mezi_stanicemi.md) |
| D4 | Zamrzlá hodnota | `d4_zamrzla_hodnota.py` | pravidlová | stejná hodnota po dlouhou dobu | [D4_zamrzla_hodnota.md](D4_zamrzla_hodnota.md) |
| D5 | CUSUM | `d5_cusum.py` | statistická (sekvenční) | drift, trvalá změna úrovně stanice | [D5_cusum.md](D5_cusum.md) |
| D6 | Isolation Forest | `d6_isolation_forest.py` | strojové učení bez učitele | neobvyklá kombinace příznaků 10min intervalu | [D6_isolation_forest.md](D6_isolation_forest.md), uložený model: [D6_model.md](D6_model.md) |
| D7 | Výpadky a zpoždění | `d7_vypadky.py` | pravidlová (časová) | chybějící vzorky, pozdní doručení | [D7_vypadky.md](D7_vypadky.md) |

Společné části:

- [data_a_anotace.md](data_a_anotace.md): načtení exportů, 10s mřížka, referenční anomálie;
- [segmenty_a_epizody.md](segmenty_a_epizody.md): převod příznaků na segmenty, klasifikace segmentů D2, epizody;
- [hodnoceni.md](hodnoceni.md): recall, podíl segmentů na známých anomáliích, zpoždění detekce.
- [semisynteticka_data.md](semisynteticka_data.md): poruchy vložené do kopie reálných dat, 20 opakování, výsledky podle typu poruchy.

## Struktura balíčku

```
analysis/
├── anomaly_detection.py        # celý běh: všechny metody, epizody, hodnocení, grafy
├── prepare_db_export.py        # čtení exportů tabulek, pravidlo podpětí (používá i detekce)
└── detekce/
    ├── parametry.py            # PARAMS – všechny parametry na jednom místě
    ├── data.py                 # načtení dat, referenční anotace, 10s mřížka
    ├── d1_rozsah.py … d7_vypadky.py
    ├── segmenty.py             # segmenty, klasifikace, epizody
    ├── hodnoceni.py            # vyhodnocení proti anotacím
    ├── grafy.py                # grafy (SVG + PNG 300 dpi)
    └── samostatne.py           # společná kostra pro samostatný běh jedné metody
```

## Spuštění

Ze složky `analysis` (Python 3.10+, knihovny z `requirements.txt`):

```powershell
# všechny metody
python anomaly_detection.py "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\Detekce_anomalii --from 2026-11-18T19:40:00

# jen jedna metoda (výsledek je totožný s odpovídající částí celkového běhu)
python -m detekce.d2_hampel "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D2 --from 2026-11-18T19:40:00
python -m detekce.d6_isolation_forest "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D6 --from 2026-11-18T19:40:00
```

`--from` a `--to` jsou časy v UTC; `--to` je bez posledního okamžiku. Samostatný běh uloží `<kód>_segmenty.csv` a `<kód>.json` (parametry, počet segmentů, vyhodnocení). D5 ukládá místo segmentů `cusum_hodinove.csv` a `cusum.json`, D6 navíc `isolation_forest_10min.csv`.

## Parametry

Všechny parametry jsou ve slovníku `PARAMS` v [`detekce/parametry.py`](../../detekce/parametry.py) a celý slovník se zapisuje do `vysledky.json`, takže je každý běh zpětně dohledatelný. Hodnoty byly zvoleny před vyhodnocením a citlivost na délku okna Hamplova filtru se ověřuje zvlášť (`citlivost_hampel.csv`).

| Parametr | Hodnota | Metoda | Význam |
|---|---|---|---|
| `rozsah_pm` | (0, 1000) µg/m³ | D1 | měřicí rozsah hmotnostní koncentrace SPS30 |
| `hampel_okno_vzorku` | 31 | D2 | délka centrovaného okna (31 × 10 s ≈ 5 min) |
| `hampel_k` | 4 | D2 | násobek robustní směrodatné odchylky |
| `hampel_min_sum` | 0,5 µg/m³ | D2 | dolní mez škály (při čistém vzduchu je MAD ≈ 0) |
| `hampel_min_sum_rel` | 0,05 | D2 | dolní mez škály jako 5 % klouzavého mediánu |
| `mezi_stanicemi_zaklad` | 6 h | D3 | okno klouzavého základu log-poměru |
| `mezi_stanicemi_k` | 6 | D3 | násobek robustní směrodatné odchylky log-poměru |
| `mezi_stanicemi_abs` | 5 µg/m³ | D3 | minimální absolutní rozdíl proti očekávané hodnotě |
| `mezi_stanicemi_min_skala` | 0,03 | D3 | dolní mez robustní škály log-poměru (≈ 3 %) |
| `zamrzla_vzorku` | 30 | D4 | počet stejných hodnot za sebou (5 min) |
| `cusum_trenink_podil` | 0,5 | D5 | podíl období (chronologicky první) pro odhad vztahu |
| `cusum_k` | 0,5 | D5 | referenční hodnota (citlivost na posun o 1 σ) |
| `cusum_h` | 5 | D5 | rozhodovací práh |
| `iforest_trenink` | 0,6 | D6 | podíl období (chronologicky první) pro učení modelu |
| `iforest_podil` | 0,005 | D6 | předpokládaný podíl anomálií (`contamination`) |
| `slouceni_segmentu_s` | 60 s | všechny | mezera, do které se sousední příznaky slučují do segmentu |

## Výstupy celkového běhu

| Soubor | Obsah |
|---|---|
| `Tabulky/detekce_segmenty.csv` | všechny segmenty všech metod (stanice, metoda, od, do, trvání, max. hodnota) |
| `Tabulky/hampel_klasifikace.csv` | segmenty D2 s klasifikací (společná / lokální / jedna stanice) |
| `Tabulky/epizody.csv` | epizody složené ze segmentů D1–D4 a jejich klasifikace |
| `Tabulky/hodnoceni_metod.csv` | počet segmentů za den, recall, podíl na známých anomáliích, zpoždění |
| `Tabulky/citlivost_hampel.csv` | citlivost D2 na délku okna a k |
| `Tabulky/referencni_anomalie.csv` | referenční anomálie použité při hodnocení |
| `Tabulky/isolation_forest_10min.csv` | příznaky, skóre a označení každého 10min intervalu |
| `Tabulky/cusum_hodinove.csv` | průběh C⁺ a C⁻ po hodinách |
| `Grafy/01–07_*.svg/png` | výřezy událostí, odchylka od ostatních, CUSUM, četnost detekcí, Isolation Forest |
| `vysledky.json` | parametry, délka období, statistiky CUSUM, souhrn hodnocení a klasifikací |

Časy v tabulkách jsou v místním čase (SEČ), uvnitř výpočtu se pracuje v UTC.

## Zásady

- Detekovaná odlehlá hodnota není automaticky chybné měření. O tom, zda jde o technickou anomálii, nebo skutečnou změnu ovzduší, rozhoduje až klasifikace epizod (souběh u více stanic, doložená technická událost).
- Detekce původní data nemění ani nemaže. Vzorky z doby podpětí se při detekci **nevyřazují**, protože jejich zachycení je jedním z cílů; vyřazují se až při porovnání stanic a statistice.
- Metody s trénovací fází (D5, D6) se učí jen na chronologicky první části dat, aby do modelu neunikla informace z testovaného období.

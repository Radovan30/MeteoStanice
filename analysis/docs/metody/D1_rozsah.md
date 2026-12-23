# D1 – Kontrola rozsahu

Modul: [`detekce/d1_rozsah.py`](../../detekce/d1_rozsah.py) · funkce `d1_range(pm)` · typ: pravidlová metoda

## Účel

Označí hodnotu PM2,5, která leží mimo měřicí rozsah senzoru. Taková hodnota nemůže být spolehlivým měřením, ať už vznikla poruchou, podpětím, nebo extrémní skutečnou koncentrací za hranou rozsahu.

## Princip

Vzorek $x_t$ stanice je označen, pokud

$$x_t < x_{\min} \quad \text{nebo} \quad x_t > x_{\max},$$

kde $(x_{\min}, x_{\max}) = (0;\,1000)$ µg/m³ je rozsah hmotnostní koncentrace SPS30 podle dokumentace výrobce (`PARAMS["rozsah_pm"]`). Označené vzorky se sloučí do segmentů (viz [segmenty_a_epizody.md](segmenty_a_epizody.md)).

## Vstup a výstup

- Vstup: 10s mřížka PM2,5 (jen vzorky se stavem SPS30 bez chyby).
- Výstup: tabulka příznaků *čas × stanice*; v souhrnu segmenty s metodou `D1 rozsah`.

## Interpretace a omezení

- Překročení rozsahu u **jedné** stanice je silný znak technické anomálie. Současné překročení u **více** stanic se v klasifikaci epizod považuje za společnou událost, tedy pravděpodobně skutečnou extrémní koncentraci.
- Metoda nezachytí chybné hodnoty uvnitř rozsahu. Podpětí napájení dává i hodnoty pod 1000 µg/m³; ty zachycují D2 a D3.
- Metoda nepracuje s chybějícími hodnotami; úsek bez platných vzorků (např. porucha sběrnice I²C) neoznačí, ten zachytí D7 a backendová pravidla úplnosti.

## Samostatné spuštění

```powershell
python -m detekce.d1_rozsah "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D1 --from 2026-11-18T19:40:00
```

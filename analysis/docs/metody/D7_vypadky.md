# D7 – Výpadky a zpoždění doručení

Modul: [`detekce/d7_vypadky.py`](../../detekce/d7_vypadky.py) · funkce `d7_gaps(samples)` · typ: pravidlová metoda nad časovými značkami

## Účel

Zachytí technické anomálie, které se neprojeví v naměřené hodnotě, ale v čase: chybějící vzorky (výpadek napájení, zaseknutí stanice, restart) a vzorky doručené na server se zpožděním (výpadek Wi-Fi nebo serveru, odeslání z fronty ve flash paměti).

## Princip

**Výpadek.** Rozestup sousedních časů měření nad 60 s odpovídá nejméně šesti chybějícím bodům na 10s mřížce. Segment začíná prvním chybějícím a končí posledním chybějícím bodem. Bez následujícího vzorku nelze mezeru uzavřít. Hodnota max_hodnota je prázdná.

**Pozdní doručení.** Pro každý vzorek se spočítá zpoždění $d = t_{\text{CreatedAt}} - t_{\text{MeasuredAt}}$ (čas uložení na serveru minus čas měření). Vzorky s $d > 60$ s se seskupí do souvislých úseků (sousední pozdní vzorky nejvýše 10 s od sebe) a každý úsek vytvoří segment `D7 pozdní doručení`; `max_hodnota` je největší zpoždění v sekundách. Společný skript přebírá oba druhy segmentů přímo z d7_gaps bez dalšího slučování. Referencemi jsou pouze provozní anotace.

## Interpretace a omezení

- Výpadek neříká příčinu; tu doplní události `DeviceEvents` (`DeviceStarted`, `SetupModeEntered`, ztráta napájení) nebo ruční anotace.
- Pozdní doručení je normální stav po obnovení spojení: firmware ukládá neodeslané vzorky do fronty ve flash paměti a odesílá je dodatečně. Zpoždění tedy ukazuje na výpadek přenosu, ne na ztrátu dat.
- Prahová hodnota 60 s předpokládá správně synchronizované hodiny stanice (NTP). Vzorky bez platného času firmware neukládá.
- Úsek, kdy stanice posílá vzorky bez hodnot (porucha sběrnice I²C), D7 nezachytí, protože časová řada je úplná; zachytí jej backendová pravidla `MissingValue` a `LowCompleteness`.

## Samostatné spuštění

```powershell
python -m detekce.d7_vypadky "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D7 --from 2026-11-18T19:40:00
```

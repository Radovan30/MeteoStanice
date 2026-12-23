# D4 – Zamrzlá hodnota

Modul: [`detekce/d4_zamrzla_hodnota.py`](../../detekce/d4_zamrzla_hodnota.py) · funkce `d4_flatline(pm)` · typ: pravidlová metoda

## Účel

Najde úsek, kdy stanice opakovaně posílá přesně stejnou hodnotu. Typicky jde o zaseknuté čtení senzoru, opakované odeslání posledního platného vzorku nebo zamrzlý firmware, který dál posílá data.

## Princip

V řadě 10s hodnot jedné stanice se hledají běhy, ve kterých je rozdíl sousedních hodnot přesně nula. Běh délky alespoň $N$ vzorků je označen:

$$x_{t} = x_{t-1} = \dots = x_{t-N+1}, \qquad N = 30 \ (\text{5 min}).$$

Chybějící hodnota (NaN) běh přeruší.

| Parametr | Hodnota |
|---|---|
| `zamrzla_vzorku` $N$ | 30 vzorků (5 min) |

## Interpretace a omezení

- SPS30 vrací hmotnostní koncentraci jako číslo s plovoucí čárkou, takže při funkčním senzoru se přesně stejná hodnota po 5 min prakticky neopakuje. Nulový výsledek detektoru je proto u zdravých dat očekávaný.
- Metoda nezachytí „téměř konstantní“ signál s malým šumem (např. senzor v saturaci); k tomu by sloužil práh na klouzavý rozptyl.
- Na úrovni desetiminutových agregátů hledá stejný jev backendové pravidlo `Flatline` / `RepeatedConstant`.

## Samostatné spuštění

```powershell
python -m detekce.d4_zamrzla_hodnota "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D4 --from 2026-11-18T19:40:00
```

# D2 – Hampelův filtr

Modul: [`detekce/d2_hampel.py`](../../detekce/d2_hampel.py) · funkce `hampel`, `d2_hampel`, `hampel_sensitivity` · typ: robustní statistická metoda

## Účel

Najde krátké špičky a skoky v časové řadě jedné stanice, které se výrazně liší od svého okolí. Používá robustní statistiky (medián a MAD), takže samotné odlehlé hodnoty práh neovlivní.

## Princip

Pro každý vzorek $x_t$ se v centrovaném okně délky $W$ vzorků spočítá klouzavý medián a medián absolutních odchylek (MAD):

$$m_t = \operatorname{med}_{|i-t| \le (W-1)/2} x_i, \qquad \mathrm{MAD}_t = \operatorname{med}_{|i-t| \le (W-1)/2} |x_i - m_i|.$$

Robustní odhad směrodatné odchylky je $\hat\sigma_t = 1{,}4826 \cdot \mathrm{MAD}_t$ (konstanta převádí MAD na směrodatnou odchylku normálního rozdělení). Protože při čistém vzduchu bývá MAD téměř nulový, škála má dolní mez:

$$s_t = \max\!\left(\hat\sigma_t,\; \max(0{,}5\ \mu\text{g/m}^3,\; 0{,}05\,|m_t|)\right).$$

Vzorek je označen, pokud $|x_t - m_t| > k \cdot s_t$.

| Parametr | Hodnota | Zdůvodnění |
|---|---|---|
| `hampel_okno_vzorku` $W$ | 31 (≈ 5 min) | dost krátké pro sledování změn koncentrace, dost dlouhé pro stabilní medián; lichá délka kvůli centrování |
| `hampel_k` $k$ | 4 | $k = 3$ dává u 10s dat mnoho jednovzorkových špiček ze šumu (viz citlivost) |
| `hampel_min_sum` | 0,5 µg/m³ | absolutní dolní mez škály |
| `hampel_min_sum_rel` | 0,05 | relativní dolní mez škály (5 % mediánu) |

Okno vyžaduje alespoň $\lfloor W/2 \rfloor + 1$ platných hodnot, jinak se medián nepočítá.

## Citlivost na volbu okna

`hampel_sensitivity` spustí filtr pro délky okna 1, 3, 5, 15 a 30 min a $k \in \{3, 4, 5\}$ a pro každou kombinaci uloží počet segmentů za den na stanici a to, zda zachytila jednotlivé referenční anomálie (`citlivost_hampel.csv`). Slouží k ověření, že závěry nezávisí na jedné zvolené délce okna.

## Klasifikace segmentů

Segmenty D2 se dále klasifikují (`classify` v `segmenty.py`): současně u ≥ 2 stanic bez příznaku D3 → *společná událost*; s příznakem D3 → *lokální/technická*; jinak *jen jedna stanice, malá odchylka*.

Ve výstupu `citlivost_hampel.csv` udává `podpeti_celkem` počet referenčních úseků podpětí a `podpeti_zachyceno` počet těch, které se překrývají alespoň s jedním segmentem D2 na stejné stanici. Každý úsek se počítá pouze jednou. Sloupce `zachyceno_…` uvádějí výsledek pro každou referenční anomálii zvlášť. V názvu obsahují pořadové číslo, typ, stanici a čas začátku včetně časového posunu.

## Interpretace a omezení

- Filtr pracuje s jedinou stanicí, a proto **nerozliší** technickou anomálii od skutečné rychlé změny ovzduší (kouř, místní zdroj). Rozhoduje až souběh s ostatními stanicemi.
- U 10s dat SPS30 vzniká část segmentů z jednoho vzorku jako chvost šumu senzoru; ty se do epizod nezapočítávají a vykazují se zvlášť (`z_toho_jeden_vzorek`).
- Pomalý drift filtr nezachytí, protože se promítne i do klouzavého mediánu.

## Samostatné spuštění

```powershell
python -m detekce.d2_hampel "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D2 --from 2026-11-18T19:40:00
```

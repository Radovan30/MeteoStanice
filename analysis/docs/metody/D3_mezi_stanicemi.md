# D3 – Porovnání mezi stanicemi

Modul: [`detekce/d3_mezi_stanicemi.py`](../../detekce/d3_mezi_stanicemi.py) · funkce `log_ratio`, `d3_cross` · typ: prostorová robustní statistická metoda

## Účel

Využívá toho, že stanice měří souběžně na stejném místě. Skutečná změna ovzduší se projeví u všech stanic, technická anomálie nebo velmi lokální zdroj jen u jedné. D3 označí úsek, kdy se stanice výrazně odchýlí od ostatních.

## Princip

1. Z 10s hodnot se spočítají 1min mediány $y_t$ každé stanice a medián všech stanic $c_t$ (chybí-li některá stanice, $c_t$ se nepočítá).
2. Log-poměr stanice proti mediánu: $r_t = \ln\dfrac{y_t + 1}{c_t + 1}$. Logaritmus převádí rozdílné zesílení senzorů na posun a $+1$ stabilizuje poměr při nízkých koncentracích.
3. Pomalé rozdíly mezi senzory odstraní klouzavý medián $b_t$ log-poměru v centrovaném okně 6 h (alespoň 30 hodnot). Reziduum je $e_t = r_t - b_t$.
4. Robustní škála stanice: $\sigma = \max\!\left(1{,}4826 \cdot \mathrm{MAD}(e),\; 0{,}03\right)$. Dolní mez je nutná, protože stanice uprostřed je často sama mediánem ($e_t = 0$) a její MAD vychází nulový.
5. Očekávaná hodnota stanice: $\hat y_t = (c_t + 1)\,e^{b_t} - 1$.
6. Minuta je označena, pokud současně platí
   $$|e_t| > k\,\sigma \quad \text{a} \quad |y_t - \hat y_t| > a,$$
   kde $k = 6$ a $a = 5$ µg/m³. Druhá podmínka brání označení velkých relativních, ale absolutně zanedbatelných rozdílů při čistém vzduchu.
7. Příznak se přenese zpět na 10s mřížku (celá minuta).

Medián **všech** stanic je zvolen záměrně: při třech stanicích by medián dvou ostatních byl jejich průměr a odchylka jedné z nich by se přenesla do reference.

| Parametr | Hodnota |
|---|---|
| `mezi_stanicemi_zaklad` | 6 h |
| `mezi_stanicemi_k` | 6 |
| `mezi_stanicemi_abs` | 5 µg/m³ |
| `mezi_stanicemi_min_skala` | 0,03 |

Rezidua $e_t$ používá také D6 jako příznak „rozdíl od ostatních“.

## Interpretace a omezení

- Metoda potřebuje alespoň tři souběžně měřící stanice na stejném místě; po rozmístění stanic do různých lokalit by přestala platit.
- Při rychle se šířícím oblaku kouře se stanice krátce liší kvůli zpoždění příchodu oblaku; D3 pak označí i skutečnou událost. Klasifikace epizod proto bere souběh příznaků u více stanic jako společnou událost.
- Chování stanice uprostřed (medián) je potlačené; odchylku dvou stanic proti jedné metoda přisoudí té osamocené.

## Samostatné spuštění

```powershell
python -m detekce.d3_mezi_stanicemi "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D3 --from 2026-11-18T19:40:00
```

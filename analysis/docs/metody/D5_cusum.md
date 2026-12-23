# D5 – CUSUM (drift a změna úrovně)

Modul: [`detekce/d5_cusum.py`](../../detekce/d5_cusum.py) · funkce `d5_cusum(pm)` · typ: sekvenční statistická metoda s trénovací fází

## Účel

Hledá pomalé změny, které metody D1–D4 nevidí: postupný drift senzoru nebo trvalý posun úrovně jedné stanice proti ostatním. Kumulativní součet (CUSUM) sčítá malé odchylky v čase, takže odhalí i posun, který je v jednotlivých hodinách skrytý v šumu.

## Princip

1. **Hodinová řada poměru.** Pro stanici se z 10s hodnot spočítá log-poměr proti mediánu **ostatních** stanic $o_t$: $\ln\frac{y_t+1}{o_t+1}$, a z něj hodinový medián $r_h$. Jako koncentrační proměnná slouží hodinový medián $c_h = \ln(1 + o_t)$.
2. **Vztah na koncentraci z tréninku.** Poměr stanic závisí na koncentraci (různá odezva senzorů). Z chronologicky první poloviny období (`cusum_trenink_podil = 0,5`) se proto odhadne očekávaný log-poměr: rozsah $c_h$ všech stanic pouze v trénovací části se rozdělí na 8 stejně širokých pásem, v každém pásmu se spočítá medián $c_h$ a medián $r_h$ a mezi nimi se lineárně interpoluje ($\hat r(c)$; mimo rozsah tréninku platí krajní hodnota).
3. **Standardizace.** Reziduum $u_h = r_h - \hat r(c_h)$ se vydělí robustní směrodatnou odchylkou z tréninku $\sigma = 1{,}4826 \cdot \mathrm{MAD}(u_{\text{trénink}})$: $z_h = u_h / \sigma$ (chybějící hodina = 0).
4. **Oboustranný CUSUM** (Page, 1954) s referenční hodnotou $k$:
   $$C^+_h = \max(0,\; C^+_{h-1} + z_h - k), \qquad C^-_h = \min(0,\; C^-_{h-1} + z_h + k).$$
   Součty se vynulují na začátku testovací části. Alarm nastává v testovací části, když $C^+_h > h$ nebo $-C^-_h > h$.

| Parametr | Hodnota | Význam |
|---|---|---|
| `cusum_trenink_podil` | 0,5 | trénink = chronologicky první polovina období |
| `cusum_k` | 0,5 | citlivost na trvalý posun o přibližně $2k = 1\,\sigma$ |
| `cusum_h` | 5 | rozhodovací práh v jednotkách σ |

## Výstup

- `cusum_hodinove.csv`: průběh $C^+$ a $C^-$ pro každou stanici;
- ve `vysledky.json` pro každou stanici: konec tréninku, robustní rozptyl tréninku, první alarm v testu, počet hodin v alarmu a počet testovacích hodin s koncentrací nad maximem tréninku.

Společný skript exportuje souvislé úseky D5 pro popis průběhu, nikoli do epizod nebo událostního recallu. V cusum_alarmy.csv je počet začátků souvislých běhů, počet hodin v alarmu a podíl z platných hodin po tréninku D5. Hodina bez rezidua přeruší vykazovaný běh. Čas prvního alarmu označuje začátek hodinového koše. V simulaci test_cusum_drift.csv hodnotí jen přechod z neaktivního do aktivního stavu, dostupný na konci hodiny během driftu. Přetrvávající alarm není nový zásah.

## Interpretace a omezení

- Vztah stanice–ostatní se odhaduje z krátkého období. Když testovací část zasáhne koncentrace nebo podmínky (vlhkost, teplota), které v tréninku nebyly, CUSUM může alarmovat i bez driftu; ukazatel `koncentrace_mimo_rozsah_treninku_hodin` pomáhá takový případ rozpoznat.
- Alarm u **všech** stanic současně neukazuje na drift jedné stanice, ale na změnu podmínek nebo nevhodný vztah z tréninku.
- Bez referenčního přístroje metoda pozná jen **relativní** změnu stanice vůči ostatním. Společný drift všech senzorů nezachytí.

## Samostatné spuštění

```powershell
python -m detekce.d5_cusum "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D5 --from 2026-11-18T19:40:00
```

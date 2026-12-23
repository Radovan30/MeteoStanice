# Semisyntetická data – poruchy vložené do reálného měření

Modul: [`detekce/semisynteza.py`](../../detekce/semisynteza.py) · skript: [`semisyntetika.py`](../../semisyntetika.py) · výsledky: `vysledky_20261220_semisynteza/`

## Účel

Reálná data obsahují jen několik doložených poruch, takže recall z nich je orientační. Čistá simulace (`--simulate`) zase nemá skutečné události ovzduší ani šum senzoru, a proto nadhodnocuje přesnost. Semisyntetický experiment vkládá známé poruchy do **kopie reálných 10s vzorků**. Detektory tak pracují se skutečným šumem, kouřovými epizodami i rozdíly mezi senzory a zároveň je přesně známo, kde porucha je.

Původní data se nemění. Všechny výstupy jsou označeny jako semisyntetické (`zdroj = SEMISYNTEZA`).

## Návrh

**Typy poruch.** Každý seed vloží po jedné poruše každého typu na náhodně zvolenou stanici. Velikost a délka jsou náhodné; *L* je medián PM2,5 dané stanice v testovací části.

| Typ | Oblast | Změna | Délka |
|---|---|---|---|
| `mimo_rozsah` | senzor | hodnota 1 100–25 000 µg/m³ (log-rovnoměrně) | 1–6 vzorků |
| `spicka` | senzor | +3 až +10 × *L* (min. 30 µg/m³) | 1–3 vzorky |
| `zamrznuti` | senzor | hodnota zůstane na první hodnotě úseku | 15–60 min |
| `posun` | senzor | +0,2 až +0,5 × *L* | 1–3 h |
| `drift` | senzor | lineárně od 0 do +0,3 až +1,0 × *L* | 6–24 h |
| `sum` | senzor | přidaný normální šum se směrodatnou odchylkou 0,5–1,5 × *L* | 1–3 h |
| `vypadek` | provoz | vzorky úseku se odstraní | 10–60 min |
| `zpozdeni` | provoz | čas doručení `CreatedAt` + 2 až 30 min | 10–60 min |

PM1 se mění ve stejném poměru jako PM2,5 (porucha senzoru zasáhne obě frakce).

**Umístění.**
- jen v testovací části, nejdříve 3 h po její hranici, takže trénink D5 a D6 (včetně centrovaného okna D3) zůstává beze změny; skript to kontroluje (hranice testu se nesmí změnit);
- mimo známé referenční události ±6 h (podpětí, porucha I²C, výpadky, zaseknutí);
- jen tam, kde všechny tři stanice mají ±1 h kolem úseku aspoň 90 % platných PM2,5;
- vždy jen u jedné stanice a s odstupem 6 h od jiné vložené poruchy.

**Kontrola vložení.** U každé poruchy se ověří, že se v datech změnilo přesně to, co uvádí tabulka poruch, a že data hodinu před a po úseku zůstala beze změny (`kontrola_vlozeni.csv`).

## Hodnocení

- **Zachycení** = metoda označila v úseku poruchy aspoň jeden bod, který v běhu **bez vložených poruch** označen nebyl. Bez tohoto rozlišení by metody s častými alarmy „zachytily“ dlouhé poruchy náhodou; prostý překryv se proto ukládá zvlášť (`zasahy_prekryv.csv`, sloupec `recall_prekryv`).
- Senzorové poruchy hodnotí D1–D4 a D6, provozní D7. D7 se uvádí i jako celek (výpadek **nebo** pozdní doručení).
- D5 (CUSUM) se hodnotí zvlášť: za zachycení driftu se počítá jen **nový** začátek alarmu během driftu (`cusum_drift.csv`).
- Recall je podíl zachycených poruch se 95% Wilsonovým intervalem (n = 20 na typ).
- Falešné alarmy se v semisyntetických datech neurčují (reálný záznam obsahuje i neanotované události). Horní odhad dává základní běh bez vložených poruch (`zakladni_beh.csv`).
- Posun je čas první nové detekce od začátku poruchy. Detektory pracují offline (centrovaná okna), takže nejde o reakční dobu online systému.

## Výsledky (export 20. 12. 2026, seedy 1–20, 160 poruch)

Test od 7. 12. 2026 23:00 UTC. Všech 160 poruch prošlo kontrolou vložení.

Počet zachycených poruch podle metody a typu (ze všech vložených poruch daného typu):

| Typ | Vloženo | D1 rozsah | D2 Hampel | D3 mezi stanicemi | D4 zamrzlá | D6 Isolation Forest | Aspoň jedna z D1–D4, D6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| mimo rozsah | 20 | **20** | **20** | 10 | 0 | 10 | 20 |
| špička | 20 | 0 | **20** | 4 | 0 | 2 | 20 |
| zamrznutí | 20 | 0 | 0 | 1 | **20** | 0 | 20 |
| posun | 20 | 0 | 0 | **13** | 0 | 0 | 13 |
| drift | 20 | 0 | 2 | **11** | 0 | 0 | 13 |
| šum | 20 | 0 | **20** | **20** | 0 | 7 | 20 |
| **celkem** | **120** | 20 | 62 | 59 | 20 | 19 | 106 |

| Provozní porucha | Vloženo | D7 výpadek | D7 pozdní doručení | D7 celkem |
|---|---:|---:|---:|---:|
| výpadek | 20 | 20 | 0 | 20 |
| zpoždění | 20 | 0 | 20 | 20 |
| **celkem** | **40** | 20 | 20 | 40 |

**D5 CUSUM:** nový alarm během driftu 0 z 20. V testovací části je CUSUM v alarmu 89–99 % hodin už bez vložených poruch, takže nový drift nemůže vyvolat nový alarm.

Aspoň jedna z metod D1–D4, D6 zachytila 20/20 poruch typu mimo rozsah, špička, zamrznutí a šum, ale jen 13/20 posunů a 13/20 driftů.

**Náhodný překryv.** Prostý překryv by D2 přisoudil zachycení 17 z 20 driftů (0,85); nových detekcí je ale jen 2 (0,10). U ostatních kombinací je rozdíl malý (do 0,10).

**Závislost na velikosti (D3).** Posuny ≥ 5 µg/m³ zachytil v 8 z 10 případů, menší v 5 z 10; odpovídá to absolutnímu prahu D3 (5 µg/m³). Hodnoty mimo rozsah zachytí D3 prakticky jen tehdy, když ovlivní minutový medián: při 1–2 vzorcích 0 z 8, při 3–6 vzorcích 10 z 12.

## Omezení

- Poruchy jsou modelované, nikoli skutečné; tvar a velikost vycházejí z předpokladů uvedených výše.
- Na typ připadá 20 poruch; intervaly spolehlivosti jsou široké (např. 11/20 → 34–74 %).
- Reálný záznam může obsahovat i neanotované anomálie, proto se neuvádí precision ani F1.
- Detekce je offline; posun není reakční doba online systému.

## Spuštění

```powershell
python semisyntetika.py "C:\cesta\data_20.12.2026" vysledky_20261220_semisynteza --from 2026-11-18T19:40:00 --seeds 20
```

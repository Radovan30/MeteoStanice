# D6 – Isolation Forest

Modul: [`detekce/d6_isolation_forest.py`](../../detekce/d6_isolation_forest.py) · funkce `d6_iforest`, `iforest_segments` · typ: strojové učení bez učitele

## Účel

Hledá desetiminutové intervaly, jejichž **kombinace** vlastností je neobvyklá, i když žádná vlastnost sama nepřekročí práh. Příklad: běžná koncentrace PM2,5, ale nezvyklý poměr PM1/PM2,5 a velká odchylka od ostatních stanic.

## Princip

Isolation Forest (Liu, Ting a Zhou, 2008) staví náhodné rozhodovací stromy, které opakovaně dělí prostor příznaků náhodným řezem. Neobvyklý bod se izoluje po menším počtu řezů než bod v hustém shluku; skóre anomálie vychází z průměrné hloubky izolace přes všechny stromy.

### Příznaky (jeden řádek = jeden 10min interval jedné stanice)

| Příznak | Výpočet |
|---|---|
| `log_pm25` | $\ln(1 + \overline{\text{PM2,5}})$, průměr z 10s mřížky |
| `rozdil_od_ostatnich` | průměr reziduí log-poměru $e_t$ z D3 |
| `variabilita` | $\ln(1 + s)$, kde $s$ je směrodatná odchylka 10s PM2,5 |
| `rh` | průměrná relativní vlhkost (SHT40) |
| `pm1_pm25` | medián poměru PM1/PM2,5 (jen při PM2,5 > 0,5 µg/m³) |
| `velikost` | medián typické velikosti částic (SPS30) |

Interval s chybějícím příznakem se vynechá. Všechny stanice sdílejí jeden model.

### Učení a rozhodnutí

- Model se učí jen na chronologicky prvních 60 % období (`iforest_trenink = 0,6`); zbylých 40 % je testovací část. Data se nemíchají, takže do modelu neuniká informace z testovaného období.
- 300 stromů, `contamination = 0,005` (předpokládaný podíl anomálií 0,5 %, určuje práh skóre z trénovacích dat), `random_state = 20261203`.
- Skóre anomálie = $-\,$`score_samples` (vyšší = neobvyklejší); označený interval = `predict` vrací −1.
- Samostatný běh zachová jednotlivé desetiminutové intervaly. Společný běh je promítá na 10s mřížku a sousední označené intervaly spojuje do segmentů (max_hodnota = maximum PM2,5). Počty oken po stanicích a částech uvádí iforest_intervaly.csv.
- Hranice 60 % časového rozpětí příznaků se zaokrouhlí nahoru na 10 minut. Poslední tři hodiny před ní se označí jako odstup a nepoužijí se pro fit ani pro test. Důvodem je centrované šestihodinové okno D3. Jde o časový odstup, nikoli pevný počet řádků. Celkový popisný výstup zahrnuje i odstup a trénink.

Model se **neukládá**: při každém běhu se natrenuje znovu. Díky pevnému `random_state` dává při stejných datech stejný výsledek.

Učení je bez učitele: referenční anotace se při tréninku nepoužívají a trénovací část může obsahovat i anomálie. To je u Isolation Forestu běžné; parametr `contamination` s tím počítá.

## Výstup

- `isolation_forest_10min.csv`: příznaky, skóre, označení a příslušnost k tréninku/testu pro každý interval;
- segmenty `D6 Isolation Forest` v souhrnné tabulce a v hodnocení metod; graf `06_isolation_forest`.

## Interpretace a omezení

- Model neříká, *proč* je interval neobvyklý; příčinu je nutné dohledat v příznacích.
- Podíl označených intervalů je dán parametrem `contamination`, nikoli daty. Model proto vždy něco označí, i když žádná anomálie nenastala.
- Krátké špičky (desítky sekund) se v 10min průměru ztratí; na ně jsou D1 a D2.
- Příznaky RH, PM1/PM2,5 a velikost se berou ze všech vzorků bez ohledu na stav SPS30, protože i neobvyklý stav senzoru má být vidět.

## Samostatné spuštění

```powershell
python -m detekce.d6_isolation_forest "C:\cesta\Databaze_csv\data_20.12.2026" vysledky\D6 --from 2026-11-18T19:40:00
```

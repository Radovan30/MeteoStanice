# Vyhodnocení detektorů

Modul: [`detekce/hodnoceni.py`](../../detekce/hodnoceni.py) · funkce `evaluate(seg, labels, days)`

## Společný test D1–D7

Hlavní skript volá funkci `score` nad rozhodnutími na společné 10s mřížce.
D1–D4 a D6 se porovnávají se senzorovými referencemi, D7 s provozními. Výsledky se nesčítají. V simulaci se časy poruch druhé oblasti nepočítají jako normální body. D5 má jen samostatné statistiky a kontrolu nových alarmů při driftu. Viz [revize výpočtu](revize_20261220.md).
Test začíná na celé hodině od začátku testu D6 a po tréninku D5 (hranici UTC uvádí vysledky.json).
D3 označuje minutu, D5 hodinu, D6 deset minut. Rozhodnutí je zpětně přiřazeno celému
oknu. Jde o offline analýzu: D2 a D3 mají centrovaná okna, D3 odhaduje škálu z celé řady.
Posun první označené hodnoty vůči začátku události není reakční doba online systému.
Alarm aktivní už při začátku poruchy může mít posun nula. Překryv nedokazuje příčinu.

| Soubor v Tabulky | Význam |
|---|---|
| test_zasahy.csv | První zásah, časový posun v sekundách a pokrytí každé události. UTC, oba krajní body včetně. |
| test_typy.csv | Počet zásahů, událostní recall, medián posunu a průměr pokrytí podle typu vady. |
| test_stanice.csv | Výsledky po stanicích. Alarm je souvislá řada označených bodů před slučováním segmentů. Neznámý alarm nemá žádný překryv s referencí stejné stanice. |
| test_souhrn.csv | Souhrn metod. D7 rozdělen na výpadek a pozdní přenos. Alarmy za den se normalizují na stanici a délku společného testu včetně mezer. |
| test_typ_proti_normalu.csv | Jen simulace. Bodová skóre pro danou vadu vůči normálním bodům; časy jiných vad na stejné stanici se vyloučí. |
| cas.csv | Doba jednoho volání detektoru v sekundách včetně případného učení a prvního importu, bez společného načítání, skórování a grafů. D6 využívá rezidua z D3. Nejde o přesný benchmark. |

Každý bod v simulaci je označen jako porucha nebo normální provoz. Precision = TP/(TP+FP),
recall = TP/(TP+FN), F1 = 2TP/(2TP+FP+FN). Mikroprůměr používá součty počtů za stanice,
makroprůměr průměruje jejich definovaná skóre (počty n_*). Nulový jmenovatel znamená
nedefinovanou hodnotu. Falešné alarmy se počítají po souvislých úsecích, ne jako počet FP bodů.
V rámci dané oblasti celkové bodové skóre váží dlouhé vady více než krátké. Pro specializované metody
proto uváděj i výsledky podle typu.

### Kontrolovaná simulace

Ze skutečného exportu se použijí kódy stanic, počáteční datum a hodinový profil mediánu PM2,5
z první poloviny dat. Jde o 14 dní generovaných dat, nikoli skutečné pozorování ve vypsaných dnech.
Generátor přidává hladké společné změny, rozdíly zesílení a náhodný šum s pevným seedem.
V testu na každé stanici vloží hodnotu 1200 µg/m³ po 30 s, špičku +80 µg/m³ po 20 s,
zamrznutí na 15 minut, posun +25 µg/m³ na hodinu, šestihodinový drift až +40 µg/m³,
desetiminutový výpadek a patnáct minut přenosu s přidaným zpožděním 5 minut.
Referenční intervaly jsou v referencni_anomalie.csv v místním čase a v test_zasahy.csv v UTC.
Jde o tři případy na typ, nikoli o odhad spolehlivosti v terénu. Pro citlivost měň seed.

V reálných datech podpětí odvozujeme z BatteryVoltage, nikoli z nezávislého měřidla poruch PM.
Bez úplného označení normálních časů se neuvádí bodová precision, F1 ani falešné alarmy.

## Popisný přehled za celé období (hodnoceni_metod.csv)

Hodnocení je **událostní**: referenční anomálie je zachycena, když se s ní v čase překrývá alespoň jeden segment dané metody u **téže stanice**. Pro každou metodu se počítá:

| Ukazatel | Výpočet |
|---|---|
| `segmentu`, `segmentu_za_den` | počet segmentů a počet na den analyzovaného období (všechny stanice dohromady) |
| `z_toho_jeden_vzorek` | segmenty dlouhé jeden 10s vzorek |
| `zachyceno`, `recall` | počet zachycených referenčních anomálií a jejich podíl ze všech |
| `podil_segmentu_na_znamych` | podíl segmentů, které se překrývají s některou referenční anomálií téže stanice |
| `zpozdeni_detekce_s_median` | medián zpoždění $\max(0,\ t_{\text{první segment}} - t_{\text{začátek anomálie}})$ přes zachycené anomálie |

Ukazatele recall a zpoždění se počítají jen tehdy, když existují referenční anotace.

## Proč ne precision

`podil_segmentu_na_znamych` není precision v obvyklém smyslu. Referenční anotace obsahují jen zapsané zásahy a doložené technické stavy, ne všechny skutečné události (epizody zvýšených koncentrací, lokální zdroje). Segment mimo anotace proto může být správná detekce nezapsané události, ne falešný poplach. Hodnota je jen orientační dolní mez přesnosti.

Pro skutečnou precision a F1 by bylo nutné úplně anotovat zvolený úsek dat (každý segment ručně posoudit) nebo provést řízené vyvolané anomálie se známým začátkem a koncem.

## Citlivost

Citlivost Hamplova filtru na délku okna a práh $k$ počítá `hampel_sensitivity` (viz [D2_hampel.md](D2_hampel.md)).

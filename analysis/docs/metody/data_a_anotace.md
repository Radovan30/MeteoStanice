# Data, 10s mřížka a referenční anotace

Modul: [`detekce/data.py`](../../detekce/data.py)

## Načtení (`load`)

Vstupem je složka s exporty tabulek PostgreSQL: `SensorSamples*`, `Stations*`, `DeviceEvents*` a volitelně `StationAnnotations*`. Exporty se čtou funkcí `read_table` z `prepare_db_export.py`, která rozpozná CSV se záhlavím i bez něj. Každému vzorku a události se přiřadí kód stanice (`meteostanice-001` …), časy `MeasuredAt`, `CreatedAt` a `OccurredAt` se převedou na UTC a měřené veličiny na čísla (prázdná hodnota → NaN). Parametry `--from` a `--to` omezí období podle času měření.

## 10s mřížka (`grid`)

Pro každou veličinu se sestaví tabulka *čas × stanice* na pravidelné mřížce s krokem 10 s od prvního do posledního vzorku. Chybějící vzorek je NaN, takže výpadek zůstane v řadě viditelný a klouzavá okna nepřeskakují mezery. U veličin ze senzoru SPS30 (PM, počty částic, typická velikost) se použijí jen vzorky, u nichž senzor hlásí stav `OK`, `None` nebo prázdný; čtení ve stavu chyby nebo čekání (`Timeout`) se do mřížky nedostane.

## Referenční anomálie (`reference_labels`)

Referenční anomálie slouží jen k vyhodnocení metod (recall, zpoždění detekce); detektory je nevidí. Vznikají ze dvou zdrojů:

1. **Podpětí napájení** – souvislé úseky vzorků s napětím článku pod 3,2 V (`undervoltage_windows` v `prepare_db_export.py`; mezery do 60 s se slučují a ke konci úseku se přidá 60 s, kdy se senzor po obnovení napětí ještě ustaluje). Pod tímto napětím SPS30 vrací nesmyslné hodnoty, přestože hlásí stav OK.
2. **Ruční anotace** s IsAnomaly = true (též t nebo 1). SensorFault a InducedAnomaly patří spolu s podpětím mezi senzorové reference, ostatní označené kategorie do provozu. Chybí-li sloupec IsAnomaly, používají se jen obě původní senzorové kategorie. Anotace bez stanice platí pro každou stanici zvlášť, bez konce trvá 10 minut.

Pouze úseky podpětí u téže stanice oddělené nejvýše 60 min se sloučí do jedné události (kolísání napětí při vybíjení baterie, opakované restarty). Do vyhodnocení vstupují jen anotace, které zasahují do analyzovaného období.

## Omezení

Anotace jsou neúplné: obsahují jen zapsané zásahy a doložené technické stavy. Segment, který se s žádnou anotací nepřekrývá, proto nemusí být falešný poplach (viz [hodnoceni.md](hodnoceni.md)).

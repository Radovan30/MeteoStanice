# Uložený model D6 (Isolation Forest)

Modul `detekce/model_export.py` naučí model D6 jednou a uloží ho, takže ho lze používat na nová data bez přeučení,
v Pythonu (`model.joblib`) i v .NET (`model.onnx`, Microsoft.ML.OnnxRuntime).

## Verze
- **hodnoticí** – učená stejně jako D6 v diplomové práci (prvních 60 % období bez 3h odstupu), slouží k vyhodnocení.
- **provozní** – učená na celém období bez referenčních anomálií a jejich okolí ±6 h, slouží k nasazení.

## Vstup modelu
Šest příznaků za 10min interval jedné stanice v pořadí `FEATURES` (float32):

| Příznak | Definice |
|---|---|
| log_pm25 | ln(1 + průměr PM2,5 z 10s vzorků) |
| rozdil_od_ostatnich | průměr 1min reziduí log-poměru stanice k mediánu stanic po odečtení 6h centrovaného základu (D3) |
| variabilita | ln(1 + směrodatná odchylka PM2,5 z 10s vzorků) |
| rh | průměrná relativní vlhkost [%] |
| pm1_pm25 | medián PM1/PM2,5 (jen PM2,5 > 0,5 µg/m³) |
| velikost | medián typické velikosti částic SPS30 [µm] |

Interval s chybějícím příznakem se nehodnotí.

## Výstup
ONNX vrací `label` (1 normální, −1 anomálie) a `scores` (= decision_function). Skóre jako v D6: `skore = −(scores + onnx_offset)`,
anomálie když `skore > prah_skore` (obojí v `model_meta.json`).

## Příkazy (ze složky analysis)
```powershell
python -m detekce.model_export uceni "C:\cesta\data_20.12.2026" model --from 2026-11-18T19:40:00
python -m detekce.model_export skore model\provozni "C:\cesta\export" skore.csv
python model_vyhodnoceni.py "C:\cesta\data_20.12.2026" model vysledky_20261222_model --from 2026-11-18T19:40:00
```

## Omezení
- Příznak `rozdil_od_ostatnich` potřebuje data všech stanic a 6h centrovaný základ: skóre posledních 3 h je předběžné.
- Shoda rozhodnutí na prahu závisí na náhodě (Jaccard 0,53–0,84 mezi seedy), pořadí skóre je stabilní (Spearman ≥ 0,95).
- Model je učený na 32 dnech jedné sezóny; s delším záznamem se přeučí jako nová verze.

Výsledky: [vysledky_20261222_model/REPORT.md](../../vysledky_20261222_model/REPORT.md)

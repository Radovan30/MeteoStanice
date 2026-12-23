# Uložený model D6 (Isolation Forest): učení, export a použití

Model se učí v Pythonu, ukládá se ve formátu ONNX a joblib a lze ho použít v Pythonu i v .NET.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart LR
    subgraph PY["Python (analysis/detekce/model_export.py)"]
        direction TB
        F["Příznaky po 10 min<br/>log_pm25, rozdil_od_ostatnich, variabilita,<br/>rh, pm1_pm25, velikost"] --> H["Hodnoticí verze<br/>učení do 7. 12. 20:00 UTC"]
        F --> P["Provozní verze<br/>celé období bez referenčních<br/>anomálií ±6 h"]
        H --> X["Export<br/>model.onnx, model.joblib,<br/>model_meta.json"]
        P --> X
        X --> V{"Shoda ONNX<br/>se scikit-learn?"}
    end
    V -- "ano (0 neshod)" --> USE1["Python<br/>python -m detekce.model_export skore"]
    V -- "ano (0 neshod)" --> USE2["Backend .NET<br/>MeteoStanice.Analysis<br/>ONNX Runtime"]
    X -.-> EVAL["Vyhodnocení modelu<br/>model_vyhodnoceni.py: práh, stabilita,<br/>vliv příznaků; okno_srovnani.py"]
```

Výstup ONNX: `label` (1 / −1) a `scores` (decision_function); skóre v podobě z diplomové práce je
`−(scores + onnx_offset)`, anomálie je interval se skórem nad `prah_skore` (obojí v `model_meta.json`).

**Použití v diplomové práci:** kap. 4.6 a 5.7 (zatím bez obrázku).

**Zdroj v kódu:** `analysis/detekce/model_export.py`, `analysis/model_vyhodnoceni.py`,
`analysis/okno_srovnani.py`, `MeteoStanice.Analysis/IsolationForestModel.cs`, `analysis/docs/metody/D6_model.md`.

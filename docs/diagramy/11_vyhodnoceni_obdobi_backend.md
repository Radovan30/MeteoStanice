# Vyhodnocení dat za období v backendu (GET /api/analysis)

Výpočet na vyžádání ve serverové části: detektory D1–D4 a D7 přepsané z Pythonu do C#, model D6
přes ONNX a určení typu vady. Výsledek se neukládá. Mimo rámec diplomové práce (webová ukázka).

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}}}%%
sequenceDiagram
    autonumber
    participant WEB as Webová aplikace
    participant API as AnalysisController
    participant SVC as PeriodAnalysisService
    participant DB as PostgreSQL
    participant AN as PeriodAnalyzer
    participant M as IsolationForestModel (ONNX)
    WEB->>API: GET /api/analysis?od=…&do=…&stanice=…
    alt období neplatné nebo delší než 31 dní
        API-->>WEB: 400 Bad Request
    else
        API->>SVC: AnalyzeAsync(od, do, stanice)
        SVC->>DB: SensorSamples za období ± 3 h (aktivní stanice)
        SVC->>DB: StationAnnotations (IsAnomaly, porucha senzoru)
        SVC->>AN: Analyze(vzorky, anotace, od, do)
        AN->>AN: 10s mřížka, D1, D2, D3, D4, D7, úseky podpětí
        AN->>AN: příznaky po 10 min
        AN->>M: Score(příznaky)
        M-->>AN: skóre a rozhodnutí
        AN->>AN: segmenty, epizody, typ vady
        AN-->>SVC: souhrn po stanicích, události, skóre
        SVC-->>API: AnalysisResultDto
        API-->>WEB: 200 OK (JSON)
    end
```

Typy událostí: podpětí, doložená porucha, společná událost stanic, hodnota mimo rozsah, odchylka jedné
stanice, krátké špičky, zamrzlá hodnota, výpadek, pozdní doručení, neobvyklý interval (model).

**Použití v diplomové práci:** neuvádí se.

**Zdroj v kódu:** `MeteoStanice.Api/Controllers/AnalysisController.cs`,
`MeteoStanice.Api/Services/PeriodAnalysisService.cs`, `MeteoStanice.Analysis/`.

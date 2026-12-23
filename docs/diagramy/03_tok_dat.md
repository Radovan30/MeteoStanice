# Tok dat od senzorů do databáze

Cesta desetisekundového vzorku: čtení senzorů, fronta ve stanici, odeslání, deduplikace na serveru,
desetiminutová agregace a kontrola kvality.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart TB
    subgraph S["Měřicí stanice (firmware)"]
        direction LR
        A["Čtení senzorů<br/>každých 10 s<br/>(zarovnáno v UTC)"] --> G{"Čas z NTP<br/>a SPS30 připraven?"}
        G -- ne --> A
        G -- ano --> D["10s vzorek<br/>MeasuredAt, SequenceNumber = čas,<br/>hodnoty, stavy senzorů, napájení"]
        D --> E[("RAM (60)<br/>→ flash (4 320) při chybě")]
        E --> F["NanoUploadWorker<br/>1 vzorek, backlog po 6"]
    end
    subgraph SV["Backend API a databáze"]
        direction LR
        H{"API klíč<br/>platný?"} -- ano --> I["Nalezení / registrace<br/>stanice"]
        I --> J{"Existuje (StationId,<br/>SequenceNumber)?"}
        J -- ne --> L[("SensorSamples<br/>CreatedAt = čas přijetí")]
        J -- ano --> R["ReceiveCount + 1"]
        L --> W["Worker po uzavření<br/>10min intervalu"]
        W --> M[("Measurements<br/>(agregát)")] --> Q["Kontrola kvality"] --> N[("MeasurementQualityFlags")]
        M --> O["SignalR<br/>measurementReceived"]
    end
    F -- "HTTP POST /api/samples<br/>JSON + X-Api-Key" --> H
    H -- "ne: HTTP 401" --> F
    J -- "HTTP 200 (uloženo / duplicitní / odmítnuto)" --> F
    F -. "po 2xx odstranění z fronty;<br/>po chybě uložení do flash, pauza 60 s" .-> E
```

**Použití v diplomové práci:** kap. 3.6.2, obrázek „Tok dat od senzorů přes firmware do databáze PostgreSQL“.

**Zdroj v kódu:** firmware (`NanoUploadWorker`), `MeteoStanice.Api/Controllers/SamplesController.cs`,
`MeteoStanice.Api/Services/SensorSampleAggregationWorker.cs`, `MeteoStanice.Quality/`.

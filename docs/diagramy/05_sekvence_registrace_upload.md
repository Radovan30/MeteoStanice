# Registrace stanice a odeslání měření

Sekvence jednoho odeslání dávky vzorků včetně automatické registrace stanice, deduplikace,
následné desetiminutové agregace s kontrolou kvality a oznámení aplikaci Monitor (LISTEN/NOTIFY)
a klientům SignalR. Pozdní vzorek z fronty ve flash vyvolá přepočet dotčeného agregátu.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}}}%%
sequenceDiagram
    autonumber
    participant ESP as Firmware ESP32
    participant API as ASP.NET Core API
    participant DB as PostgreSQL
    participant W as Agregační worker
    participant QC as Quality service
    participant MON as Monitor (WPF)
    participant HUB as SignalR hub
    Note over ESP: StationGuid a HardwareId odvozené z MAC adresy,<br/>stationCode ve flash
    ESP->>API: POST /api/samples (JSON, protokol 2, X-Api-Key)
    alt API klíč je nastaven a neshoduje se
        API-->>ESP: 401 Unauthorized
    else klíč platný nebo nenastaven
        API->>DB: hledání stanice podle HardwareId, StationGuid, StationCode
        opt stanice neexistuje
            API->>DB: INSERT Stations (kód meteostanice-NNN)
        end
        loop každý vzorek dávky
            alt nevěrohodný čas
                API->>API: odmítnutí (rejectedCount)
            else existuje (StationId, SequenceNumber)
                API->>DB: ReceiveCount + 1
            else nový vzorek
                API->>DB: INSERT SensorSamples
                DB-->>MON: NOTIFY SensorSamples
            end
        end
        API->>DB: INSERT SampleUploadBatches (diagnostika dávky)
        API-->>ESP: 200 OK (stored, duplicate, rejected, stationCode)
        ESP->>ESP: odstranění vzorků z fronty,<br/>převzetí stationCode
    end
    Note over W: 15 s po hranici 10min intervalu
    W->>DB: sestavení Measurements ze SensorSamples
    W->>QC: vyhodnocení pravidel
    QC-->>W: příznaky kvality
    W->>DB: INSERT MeasurementQualityFlags
    DB-->>MON: NOTIFY Measurements
    W->>HUB: measurementReceived (nový nebo změněný agregát)
```

**Použití v diplomové práci:** kap. 4.3, obrázek „Sekvenční diagram registrace stanice a odeslání měření“.

**Zdroj v kódu:** `MeteoStanice.Api/Controllers/SamplesController.cs`,
`MeteoStanice.Api/Services/StationRegistrationService.cs`, `SensorSampleAggregationWorker.cs`,
`MeteoStanice.Quality/MeasurementQualityService.cs`.

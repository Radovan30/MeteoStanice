# Databáze (ER diagramy)

Diagramy jsou vygenerované skriptem `er_z_modelu.py` z modelu EF Core
(`MeteoStanice.Data/Migrations/MeteoDbContextModelSnapshot.cs`); ručně je neupravujte, po změně modelu
skript spusťte znovu. Typy odpovídají PostgreSQL (`varchar`, `timestamptz`, `float8`), poznámka `null`
označuje sloupec, který smí být prázdný, „unikátní s …“ složený unikátní index.

## Přehled: stanice, vzorky, agregáty a události (diplomová práce, kap. 4.2)

Vybrané sloupce; úplný seznam je v posledním diagramu.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "er": {"layoutDirection": "TB"}}}%%
erDiagram
    Stations ||--o{ DeviceEvents : "hlásí"
    Stations ||--o{ Measurements : "agregáty"
    Stations ||--o{ SampleUploadBatches : "odesílá"
    Stations ||--o{ SensorSamples : "měří"
    Stations |o--o{ StationAnnotations : "deník zásahů"
    Stations ||--o| StationSettings : "nastavení"
    Stations {
        uuid Id PK
        uuid StationGuid UK
        varchar StationCode UK
        varchar HardwareId UK
        varchar LocationText
        varchar FirmwareVersion
        int ProtocolVersion
        float8 Sps30CorrectionPercent
        timestamptz LastSeenAt "null"
        bool IsActive
    }
    SensorSamples {
        uuid Id PK
        uuid StationId FK "unikátní s SequenceNumber"
        bigint SequenceNumber "unikátní s StationId"
        timestamptz MeasuredAt
        timestamptz CreatedAt
        float8 TemperatureCelsius "null"
        float8 HumidityPercent "null"
        float8 PressureHpa "null"
        float8 Pm1 "null"
        float8 Pm25 "null"
        float8 Pm10 "null"
        float8 TypicalParticleSize "null"
        float8 BatteryVoltage "null"
        varchar Sps30Status
        int ReceiveCount
    }
    Measurements {
        uuid Id PK
        uuid StationId FK "unikátní s SequenceNumber"
        bigint SequenceNumber "unikátní s StationId"
        timestamptz MeasuredAt
        float8 TemperatureCelsius "null"
        float8 HumidityPercent "null"
        float8 PressureHpa "null"
        float8 Pm25 "null"
        float8 Pm10 "null"
        int ExpectedSampleCount
        int ReceivedSampleCount
        varchar Status
    }
    DeviceEvents {
        uuid Id PK
        uuid StationId FK "unikátní s EventGuid"
        uuid EventGuid "unikátní s StationId"
        timestamptz OccurredAt
        varchar Severity
        varchar Category
        varchar Code
        varchar Message
    }
    SampleUploadBatches {
        uuid Id PK
        uuid StationId FK
        timestamptz ReceivedAt
        int StoredCount
        int DuplicateCount
        int RejectedCount
        float8 MaxDelaySeconds "null"
        int QueuePendingCount "null"
        int DroppedRamCount "null"
        int DroppedFlashCount "null"
    }
    StationAnnotations {
        uuid Id PK
        uuid StationId FK "null"
        timestamptz StartsAt
        timestamptz EndsAt "null"
        varchar Category
        varchar Title
        bool IsAnomaly
    }
    StationSettings {
        uuid Id PK
        uuid StationId FK, UK
        int MeasurementIntervalMinutes
        int SamplePeriodSeconds
        int Version
    }
```

## Příznaky kvality (diplomová práce, kap. 4.2)

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "er": {"layoutDirection": "TB"}}}%%
erDiagram
    Measurements ||--o{ MeasurementQualityFlags : "příznaky"
    QualityChecks ||--o{ MeasurementQualityFlags : "kontrola"
    SensorChannels ||--o{ MeasurementQualityFlags : "kanál"
    Measurements {
        uuid Id PK
        uuid StationId FK "unikátní s SequenceNumber"
        timestamptz MeasuredAt
        varchar Status
    }
    MeasurementQualityFlags {
        uuid Id PK
        uuid MeasurementId FK "unikátní s SensorChannelId, QualityCheckId"
        int SensorChannelId FK "unikátní s MeasurementId, QualityCheckId"
        int QualityCheckId FK "unikátní s MeasurementId, SensorChannelId"
        varchar Severity
        varchar Message
        timestamptz CreatedAt
    }
    SensorChannels {
        int Id PK
        varchar Code UK
        varchar Name
        varchar Unit
    }
    QualityChecks {
        int Id PK
        varchar Code UK
        varchar Name
        varchar Description
        varchar DefaultSeverity
        bool Enabled
    }
```

## Úplný model (všechny tabulky a sloupce)

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "er": {"layoutDirection": "TB"}}}%%
erDiagram
    Stations ||--o{ DeviceEvents : "hlásí"
    Stations ||--o{ Measurements : "agregáty"
    Measurements ||--o{ MeasurementQualityFlags : "příznaky"
    QualityChecks ||--o{ MeasurementQualityFlags : "kontrola"
    SensorChannels ||--o{ MeasurementQualityFlags : "kanál"
    Stations ||--o{ SampleUploadBatches : "odesílá"
    Stations ||--o{ SensorSamples : "měří"
    Stations |o--o{ StationAnnotations : "deník zásahů"
    Stations ||--o| StationSettings : "nastavení"
    DeviceEvents {
        uuid Id PK
        varchar Category
        varchar Code
        varchar Component
        timestamptz CreatedAt
        uuid EventGuid "unikátní s StationId"
        varchar Message
        timestamptz OccurredAt
        timestamptz ResolvedAt "null"
        int SequenceNumber
        varchar Severity
        uuid StationId FK "unikátní s EventGuid"
    }
    Measurements {
        uuid Id PK
        float8 BatteryVoltage "null"
        int Bmp280ErrorCount
        int Bmp280OkCount
        timestamptz CreatedAt
        int ExpectedSampleCount
        float8 HumidityMax "null"
        float8 HumidityMin "null"
        float8 HumidityPercent "null"
        float8 HumidityStdDev "null"
        timestamptz MeasuredAt
        float8 NumberPm05 "null"
        float8 NumberPm1 "null"
        float8 NumberPm10 "null"
        float8 NumberPm25 "null"
        float8 NumberPm4 "null"
        float8 Pm1 "null"
        float8 Pm10 "null"
        float8 Pm10Max "null"
        float8 Pm10Min "null"
        float8 Pm10StdDev "null"
        float8 Pm25 "null"
        float8 Pm25Max "null"
        float8 Pm25Min "null"
        float8 Pm25StdDev "null"
        float8 Pm4 "null"
        varchar PowerSource
        float8 PressureHpa "null"
        float8 PressureMax "null"
        float8 PressureMin "null"
        float8 PressureStdDev "null"
        int ReceivedSampleCount
        bigint SequenceNumber "unikátní s StationId"
        int Sht40ErrorCount
        int Sht40OkCount
        int Sps30BatterySkippedCount
        int Sps30ErrorCount
        int Sps30OkCount
        int Sps30WaitCount
        uuid StationId FK "unikátní s SequenceNumber"
        varchar Status
        float8 TemperatureCelsius "null"
        float8 TemperatureMax "null"
        float8 TemperatureMin "null"
        float8 TemperatureStdDev "null"
        float8 TypicalParticleSize "null"
    }
    MeasurementQualityFlags {
        uuid Id PK
        timestamptz CreatedAt
        uuid MeasurementId FK "unikátní s SensorChannelId, QualityCheckId"
        varchar Message
        int QualityCheckId FK "unikátní s MeasurementId, SensorChannelId"
        int SensorChannelId FK "unikátní s MeasurementId, QualityCheckId"
        varchar Severity
    }
    QualityChecks {
        int Id PK
        varchar Code UK
        varchar DefaultSeverity
        varchar Description
        bool Enabled
        varchar Name
    }
    SampleUploadBatches {
        uuid Id PK
        uuid BootId "null"
        int DroppedFlashCount "null"
        int DroppedRamCount "null"
        int DuplicateCount
        varchar FirmwareVersion
        timestamptz FirstMeasuredAt "null"
        timestamptz LastMeasuredAt "null"
        float8 MaxDelaySeconds "null"
        int ProtocolVersion
        int QueuePendingCount "null"
        timestamptz ReceivedAt
        int ReceivedCount
        int RejectedCount
        uuid StationId FK
        int StationRejectedCount "null"
        int StoredCount
    }
    SensorChannels {
        int Id PK
        varchar Code UK
        varchar Name
        varchar Unit
    }
    SensorSamples {
        uuid Id PK
        bool BatteryLow
        float8 BatteryVoltage "null"
        varchar Bmp280Status
        float8 Bmp280TemperatureCelsius "null"
        timestamptz CreatedAt
        float8 HumidityPercent "null"
        timestamptz LastReceivedAt "null"
        timestamptz MeasuredAt
        float8 NumberPm05 "null"
        float8 NumberPm1 "null"
        float8 NumberPm10 "null"
        float8 NumberPm25 "null"
        float8 NumberPm4 "null"
        float8 Pm1 "null"
        float8 Pm10 "null"
        float8 Pm25 "null"
        float8 Pm4 "null"
        varchar PowerSource
        float8 PressureHpa "null"
        int ReceiveCount
        bigint SequenceNumber "unikátní s StationId"
        varchar Sht40Status
        varchar Sps30Status
        uuid StationId FK "unikátní s SequenceNumber"
        varchar Status
        float8 TemperatureCelsius "null"
        float8 TypicalParticleSize "null"
    }
    Stations {
        uuid Id PK
        timestamptz CreatedAt
        varchar FirmwareVersion
        varchar HardwareId UK
        bool IsActive
        timestamptz LastSeenAt "null"
        varchar LocationText
        varchar Name
        int ProtocolVersion
        float8 Sps30CorrectionPercent
        varchar StationCode UK
        uuid StationGuid UK
    }
    StationAnnotations {
        uuid Id PK
        varchar AffectedChannels
        varchar Author
        varchar Category
        timestamptz CreatedAt
        varchar Description
        timestamptz EndsAt "null"
        bool IsAnomaly
        timestamptz StartsAt
        uuid StationId FK "null"
        varchar Title
        timestamptz UpdatedAt "null"
    }
    StationSettings {
        uuid Id PK
        varchar LocationText
        int MeasurementIntervalMinutes
        int SamplePeriodSeconds
        uuid StationId FK, UK
        timestamptz UpdatedAt
        int Version
    }
```

namespace MeteoStanice.Contracts.Analysis;

public static class ModelModes
{
    public const string Forest = "iforest";
    public const string Tree = "tree";
    public const string Hybrid = "hybrid";
    public const string Default = Tree;

    public static bool IsValid(string mode) => mode is Forest or Tree or Hybrid;
}

public sealed record ModelFindingDto(string StationCode, DateTimeOffset Start, bool ForestAlert,
    bool TreeEvaluated, string? ProposedKind, double? LeafShare);

/// <summary>Hodina testovací části D5. Čas označuje začátek hodinového koše UTC.</summary>
public sealed record CusumHourDto(DateTimeOffset Start, double Plus, double Minus, bool Valid, bool Alarm);

public sealed record StationCusumDto(string StationCode, int TrainingHours, double Scale, bool FallbackScale,
    int ValidHours, int AlarmHours, int AlarmStarts, DateTimeOffset? FirstAlarm, List<CusumHourDto> Hours);

public sealed record CusumResultDto(double K, double Threshold, List<StationCusumDto> Stations, string? Unavailable = null);

/// <summary>Vysledek vyhodnoceni dat za zvolene obdobi (GET /api/analysis).</summary>
public sealed class AnalysisResultDto
{
    public DateTimeOffset From { get; set; }

    public DateTimeOffset To { get; set; }

    public string ModelMode { get; set; } = ModelModes.Default;
    public string? TreeVersion { get; set; }
    public double? TreeThreshold { get; set; }
    public int TreeIntervals { get; set; }
    public List<ModelFindingDto> ModelFindings { get; set; } = [];

    /// <summary>D5 pro PM2,5 nezávisle na vybraném modelu. Starší API pole neposílá.</summary>
    public CusumResultDto? Cusum { get; set; }

    public DateTimeOffset GeneratedAt { get; set; }

    /// <summary>Verze stromu v režimu tree, jinak verze Isolation Forest.</summary>
    public string ModelVersion { get; set; } = string.Empty;

    /// <summary>V režimu tree minimální vážený podíl třídy v listu, jinak práh skóre D6.</summary>
    public double ModelThreshold { get; set; }

    public List<StationAnalysisSummaryDto> Stations { get; set; } = [];

    /// <summary>Co se v datech deje: epizody a udalosti serazene podle casu.</summary>
    public List<AnalysisEventDto> Events { get; set; } = [];

    /// <summary>Skore modelu D6 pro kazdy desetiminutovy interval (pro graf).</summary>
    public List<AnalysisIntervalScoreDto> Scores { get; set; } = [];

    /// <summary>Priznaky kvality ulozene pri tvorbe 10min agregatu (MeteoStanice.Quality) za obdobi.</summary>
    public List<AnalysisQualityFlagDto> QualityFlags { get; set; } = [];

    public List<string> Notes { get; set; } = [];
}

public sealed class StationAnalysisSummaryDto
{
    public string StationCode { get; set; } = string.Empty;

    /// <summary>Pocet desetisekundovych vzorku, ktere mely za obdobi vzniknout.</summary>
    public int ExpectedSamples { get; set; }

    public int ReceivedSamples { get; set; }

    /// <summary>Vzorky s platnou hodnotou PM2,5 (stav SPS30 OK).</summary>
    public int ValidPmSamples { get; set; }

    public double CompletenessPercent { get; set; }

    public int GapCount { get; set; }

    public double GapMinutes { get; set; }

    public int LateDeliveryCount { get; set; }

    public int UndervoltageWindows { get; set; }

    /// <summary>D1 hodnota mimo rozsah (segmenty).</summary>
    public int OutOfRange { get; set; }

    /// <summary>D2 kratke spicky (segmenty).</summary>
    public int Spikes { get; set; }

    /// <summary>D3 odchylka od ostatnich stanic (segmenty).</summary>
    public int CrossStationDeviations { get; set; }

    /// <summary>D4 zamrzla hodnota (segmenty).</summary>
    public int Flatlines { get; set; }

    /// <summary>D6 desetiminutove intervaly nad prahem modelu.</summary>
    public int UnusualIntervals { get; set; }

    public double? MaxScore { get; set; }

    /// <summary>Vzorky s chybou cteni SHT40 (teplota, vlhkost).</summary>
    public int Sht40ErrorSamples { get; set; }

    /// <summary>Vzorky s chybou cteni BMP280 (tlak).</summary>
    public int Bmp280ErrorSamples { get; set; }

    /// <summary>Vzorky s chybou cteni SPS30 (PM).</summary>
    public int Sps30ErrorSamples { get; set; }

    /// <summary>Useky behu na baterii (PowerSource = BAT).</summary>
    public int BatteryWindows { get; set; }

    /// <summary>Vzorky s porusenym poradim PM1 &lt;= PM2,5 &lt;= PM4 &lt;= PM10.</summary>
    public int ParticleOrderViolations { get; set; }

    /// <summary>Priznaky kvality 10min agregatu v obdobi (MeteoStanice.Quality).</summary>
    public int QualityFlagCount { get; set; }

    /// <summary>Vysledky D1-D4 pro kazdou merenou velicinu (PM1-PM10, teplota, vlhkost, tlak).</summary>
    public List<ChannelAnalysisSummaryDto> Channels { get; set; } = [];
}

/// <summary>Jedna udalost nebo epizoda s urcenym typem vady.</summary>
public sealed class AnalysisEventDto
{
    public DateTimeOffset From { get; set; }

    public DateTimeOffset To { get; set; }

    public List<string> Stations { get; set; } = [];

    /// <summary>Metody, ktere usek oznacily (D1, D2, D3, D4, D6, D7).</summary>
    public List<string> Methods { get; set; } = [];

    /// <summary>
    /// Typ: undervoltage, documented, common_event, out_of_range, cross_station, spikes, flatline,
    /// gap, late_delivery, unusual_interval.
    /// </summary>
    public string Kind { get; set; } = string.Empty;

    /// <summary>Zavaznost pro zobrazeni: info (skutecna udalost ovzdusi), warning, error (technicka vada).</summary>
    public string Severity { get; set; } = string.Empty;

    public string Title { get; set; } = string.Empty;

    public string Description { get; set; } = string.Empty;

    public double? MaxPm25 { get; set; }

    public double? MaxScore { get; set; }

    /// <summary>Kod veliciny (pm1, pm25, pm4, pm10, temperature, humidity, pressure), senzoru (sht40, bmp280, sps30),
    /// "pm" pro poradi frakci nebo prazdny retezec pro udalost cele stanice (vypadek, baterie).</summary>
    public string Channel { get; set; } = string.Empty;

    /// <summary>Nejvyssi hodnota veliciny v useku (u baterie nejnizsi napeti, u chyby senzoru pocet vzorku).</summary>
    public double? MaxValue { get; set; }
}

public sealed class AnalysisIntervalScoreDto
{
    public string StationCode { get; set; } = string.Empty;

    public DateTimeOffset IntervalStart { get; set; }

    public double Score { get; set; }

    public bool IsAnomaly { get; set; }
}

/// <summary>Souhrn D1-D4 jedne veliciny u jedne stanice.</summary>
public sealed class ChannelAnalysisSummaryDto
{
    public string Channel { get; set; } = string.Empty;

    public string Label { get; set; } = string.Empty;

    public string Unit { get; set; } = string.Empty;

    /// <summary>Vzorky s platnym ctenim prislusneho senzoru.</summary>
    public int ValidSamples { get; set; }

    /// <summary>D3 měl pro tuto veličinu dostatek společných měření ve zvoleném období.</summary>
    public bool CrossStationAvailable { get; set; }

    public int OutOfRange { get; set; }

    public int Spikes { get; set; }

    public int CrossStationDeviations { get; set; }

    public int Flatlines { get; set; }

    public double? Min { get; set; }

    public double? Max { get; set; }
}

/// <summary>Jeden priznak kvality 10min agregatu (tabulka MeasurementQualityFlags).</summary>
public sealed class AnalysisQualityFlagDto
{
    public string StationCode { get; set; } = string.Empty;

    /// <summary>Konec 10min intervalu (Measurement.MeasuredAt).</summary>
    public DateTimeOffset IntervalEnd { get; set; }

    /// <summary>Kod kanalu z MeteoStanice.Quality (pm25, temperature, sps30, ...).</summary>
    public string Channel { get; set; } = string.Empty;

    /// <summary>Kod kontroly (OutOfRange, SuddenJump, Flatline, LowCompleteness, ParticleMassOrder, ...).</summary>
    public string Check { get; set; } = string.Empty;

    public string Severity { get; set; } = string.Empty;

    public string Message { get; set; } = string.Empty;
}

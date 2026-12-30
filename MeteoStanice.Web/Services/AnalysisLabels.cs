namespace MeteoStanice.Web.Services;

/// <summary>Popis typu vady z vyhodnoceni (AnalysisEventDto.Kind): cesky nazev, znacka a barva.</summary>
public sealed record KindInfo(string Kind, string Label, string Icon, string Color, int Order);

/// <summary>Merena velicina vyhodnoceni (AnalysisEventDto.Channel, ChannelAnalysisSummaryDto.Channel).</summary>
public sealed record ChannelInfo(string Code, string Label, string Unit, int Decimals, string Sensor, bool BeginAtZero);

public static class AnalysisLabels
{
    private static readonly Dictionary<string, KindInfo> Kinds = new KindInfo[]
    {
        new("out_of_range", "Mimo rozsah", "⛔", "#C62828", 0),
        new("sensor_error", "Chyba čtení senzoru", "✖", "#B71C1C", 1),
        new("undervoltage", "Podpětí napájení", "🔋", "#AD1457", 2),
        new("documented", "Doložená porucha (deník zásahů)", "📝", "#6A1B9A", 3),
        new("battery_power", "Běh na baterii", "🔌", "#5E35B1", 4),
        new("particle_order", "Pořadí frakcí PM", "≶", "#D84315", 5),
        new("spikes", "Špičky", "⚡", "#EF6C00", 6),
        new("cross_station", "Odchylka jedné stanice", "↕", "#E09A00", 7),
        new("flatline", "Zamrzlá hodnota", "▬", "#8D6E63", 8),
        new("gap", "Výpadek dat", "⌀", "#616161", 9),
        new("late_delivery", "Pozdní doručení", "⏱", "#00897B", 10),
        new("common_event", "Společná událost všech stanic", "🌫", "#1E88E5", 11),
        new("unusual_interval", "Neobvyklý interval (model D6)", "◆", "#7CB342", 12),
    }.ToDictionary(item => item.Kind);

    /// <summary>Veliciny v poradi prepinace na strance Vyhodnoceni.</summary>
    public static readonly IReadOnlyList<ChannelInfo> Channels =
    [
        new("pm1", "PM1", "µg/m³", 1, "sps30", true),
        new("pm25", "PM2,5", "µg/m³", 1, "sps30", true),
        new("pm4", "PM4", "µg/m³", 1, "sps30", true),
        new("pm10", "PM10", "µg/m³", 1, "sps30", true),
        new("temperature", "Teplota", "°C", 2, "sht40", false),
        new("humidity", "Vlhkost", "%", 1, "sht40", false),
        new("pressure", "Tlak", "hPa", 2, "bmp280", false),
    ];

    public static KindInfo Kind(string kind)
        => Kinds.TryGetValue(kind, out KindInfo? info) ? info : new KindInfo(kind, kind, "•", "#757575", 99);

    public static ChannelInfo? Channel(string code) => Channels.FirstOrDefault(item => item.Code == code);

    /// <summary>Ceho se udalost tyka: velicina, senzor, frakce PM nebo cela stanice.</summary>
    public static string Target(string channel) => channel switch
    {
        "" => "celá stanice",
        "pm" => "frakce PM",
        "sht40" => "SHT40 (teplota, vlhkost)",
        "bmp280" => "BMP280 (tlak)",
        "sps30" => "SPS30 (PM)",
        "batteryVoltage" => "napětí baterie",
        "typicalParticleSize" => "velikost částic",
        _ => Channel(channel)?.Label ?? channel
    };

    public static string Severity(string severity) => severity.ToLowerInvariant() switch
    {
        "error" or "critical" => "chyba",
        "warning" => "varování",
        "info" or "information" => "informace",
        _ => severity
    };

    public static string Method(string method) => method switch
    {
        "D1" => "D1 rozsah",
        "D2" => "D2 Hampel",
        "D3" => "D3 mezi stanicemi",
        "D4" => "D4 zamrzlá hodnota",
        "D6" => "D6 Isolation Forest",
        "D7" => "D7 výpadky",
        _ => method
    };

    /// <summary>Kontroly MeteoStanice.Quality (QualityChecks.Code).</summary>
    public static string QualityCheck(string code) => code switch
    {
        "OutOfRange" => "Mimo rozsah",
        "MissingValue" => "Chybí hodnota",
        "SuddenJump" => "Skoková změna",
        "Flatline" => "Konstantní hodnota",
        "RepeatedConstant" => "Konstantní i v dalším intervalu",
        "LowCompleteness" => "Málo platných vzorků",
        "ParticleMassOrder" => "Pořadí frakcí PM",
        "StatisticalCoverage" => "Nevyhodnocené kontroly PM2,5",
        "HampelOutlier" => "Odlehlá hodnota PM2,5",
        "SampleFlatline" => "30 shodných vzorků PM2,5",
        "ExcessiveNoise" => "Zvýšený šum PM2,5",
        "CrossStationDeviation" => "Odchylka PM2,5 vůči skupině",
        "BatteryContext" => "Běh na baterii",
        _ => code
    };
}

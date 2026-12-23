namespace MeteoStanice.Analysis;

/// <summary>Senzor, jehoz stav rozhoduje o platnosti hodnoty.</summary>
public enum SensorKind
{
    Sps30,
    Sht40,
    Bmp280,
}

/// <summary>Jak D3 porovnava stanici se stanicemi ostatnimi.</summary>
public enum CrossMode
{
    /// <summary>log((y + 1) / (median + 1)), pro koncentrace (PM).</summary>
    LogRatio,

    /// <summary>y - median, pro teplotu, vlhkost a tlak (muze byt i zaporna nebo nulova).</summary>
    Difference,
}

/// <summary>
/// Merena velicina a parametry detektoru D1-D4 pro ni. PM2,5 ma parametry z diplomove prace (AnalysisParameters).
/// Ostatni veliciny jsou jen pro webovou ukazku; parametry odvozuje analysis/ukazka_web/parametry_velicin.py
/// z exportu dat (vystup vysledky_20261223_veliciny/parametry_velicin.csv).
/// </summary>
public sealed record ChannelDefinition(
    string Code,
    string Label,
    string Unit,
    SensorKind Sensor,
    Func<AnalysisSample, double?> Value,
    double RangeLow,
    double RangeHigh,
    double HampelMinNoise,
    double HampelMinNoiseRelative,
    CrossMode CrossMode,
    double CrossAbs,
    double CrossMinScale)
{
    public bool IsParticle => Sensor == SensorKind.Sps30;

    public string SensorStatus(AnalysisSample s) => Sensor switch
    {
        SensorKind.Sps30 => s.Sps30Status ?? string.Empty,
        SensorKind.Sht40 => s.Sht40Status ?? string.Empty,
        _ => s.Bmp280Status ?? string.Empty,
    };
}

public static class Channels
{
    public static readonly ChannelDefinition Pm25 = new(
        "pm25", "PM2,5", "µg/m³", SensorKind.Sps30, s => s.Pm25,
        AnalysisParameters.RangeLow, AnalysisParameters.RangeHigh,
        AnalysisParameters.HampelMinNoise, AnalysisParameters.HampelMinNoiseRelative,
        CrossMode.LogRatio, AnalysisParameters.CrossAbs, AnalysisParameters.CrossMinScale);

    public static readonly IReadOnlyList<ChannelDefinition> All =
    [
        Pm25 with { Code = "pm1", Label = "PM1", Value = s => s.Pm1 },
        Pm25,
        Pm25 with { Code = "pm4", Label = "PM4", Value = s => s.Pm4 },
        Pm25 with { Code = "pm10", Label = "PM10", Value = s => s.Pm10 },
        // D1 meze jako MeteoStanice.Quality; D2 minimalni sum a D3 prahy z parametry_velicin.py
        new("temperature", "Teplota", "°C", SensorKind.Sht40, s => s.TemperatureCelsius,
            -40, 70, 0.095, 0, CrossMode.Difference, 1.0, 0.05),
        new("humidity", "Relativní vlhkost", "%", SensorKind.Sht40, s => s.HumidityPercent,
            0, 100, 0.449, 0, CrossMode.Difference, 5.0, 0.3),
        new("pressure", "Tlak (na stanici)", "hPa", SensorKind.Bmp280, s => s.PressureHpa,
            850, 1100, 0.039, 0, CrossMode.Difference, 0.5, 0.025),
    ];

    public static ChannelDefinition Get(string code) =>
        All.FirstOrDefault(c => c.Code == code) ?? throw new ArgumentException($"Neznama velicina {code}.", nameof(code));
}

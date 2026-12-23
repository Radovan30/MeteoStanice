namespace MeteoStanice.Web.Options;

/// <summary>
/// Nastaveni webove ukazky (sekce "Web" v appsettings.json). Vychozi hodnoty odpovidaji Monitoru.
/// Seznamy nemaji vychozi polozky v kodu: binder konfigurace by je k hodnotam z appsettings pridal.
/// </summary>
public sealed class WebOptions
{
    public const string Section = "Web";

    /// <summary>Adresa MeteoStanice.Api vcetne koncoveho lomitka.</summary>
    public string ApiBaseUrl { get; set; } = "http://localhost:5181/";

    /// <summary>Jak casto se nacitaji posledni 10s vzorky (s).</summary>
    public int LivePollSeconds { get; set; } = 10;

    /// <summary>Starsi 10s vzorek se nezobrazuje jako aktualni hodnota (s).</summary>
    public int LiveMaxAgeSeconds { get; set; } = 120;

    /// <summary>Bez 10s vzorku dele nez tento cas je stanice ve varovani (s).</summary>
    public int LiveOfflineAfterSeconds { get; set; } = 300;

    /// <summary>Bez 10s vzorku i 10min agregatu dele nez tento cas stanice "nemeri" (min).</summary>
    public int AggregateOfflineMinutes { get; set; } = 25;

    /// <summary>Udalosti firmwaru mladsi nez tento cas ovlivnuji stav stanice (min).</summary>
    public int RecentEventMinutes { get; set; } = 60;

    /// <summary>Nadmorska vyska pro prepocet tlaku na hladinu more (m).</summary>
    public double PressureAltitudeMeters { get; set; } = 242;

    /// <summary>Relativni vlhkost, od ktere se ukazatel vlhkosti zvyrazni (%).</summary>
    public double HumidityWarningHigh { get; set; } = 85;

    /// <summary>Casove pasmo pro zobrazeni casu.</summary>
    public string TimeZone { get; set; } = "Europe/Prague";

    public List<string> StationColors { get; set; } = [];

    public List<PollutantOption> Pollutants { get; set; } = [];

    public string StationColor(int index)
    {
        if (StationColors.Count > 0)
        {
            return StationColors[index % StationColors.Count];
        }

        string[] fallback = ["#4A90D9", "#EF8B3B", "#D2609A", "#43A047", "#8D6E63"];
        return fallback[index % fallback.Length];
    }

    public IReadOnlyList<PollutantOption> PollutantsOrDefault()
    {
        if (Pollutants.Count > 0)
        {
            return Pollutants;
        }

        return new List<PollutantOption>
        {
            new() { Code = "pm1", Label = "PM1", Maximum = 100, WarningThreshold = 15, AlarmThreshold = 50, Color = "#8E24AA" },
            new() { Code = "pm25", Label = "PM2,5", Maximum = 100, WarningThreshold = 15, AlarmThreshold = 50, Color = "#3949AB" },
            new() { Code = "pm4", Label = "PM4", Maximum = 125, WarningThreshold = 30, AlarmThreshold = 75, Color = "#00ACC1" },
            new() { Code = "pm10", Label = "PM10", Maximum = 150, WarningThreshold = 45, AlarmThreshold = 100, Color = "#6D4C41" },
        };
    }
}

public sealed class PollutantOption
{
    public string Code { get; set; } = string.Empty;
    public string Label { get; set; } = string.Empty;
    public string Unit { get; set; } = "µg/m³";
    public double Maximum { get; set; } = 100;
    public double WarningThreshold { get; set; }
    public double AlarmThreshold { get; set; }
    public string Color { get; set; } = "#3949AB";
}

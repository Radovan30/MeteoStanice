using System.Globalization;
using System.Text;
using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Contracts.Annotations;
using MeteoStanice.Contracts.Samples;
using MeteoStanice.Web.Components.Charts;

namespace MeteoStanice.Web.Services;

public static class FlagHistory
{
    public static string Link(string station, DateTimeOffset end) =>
        PeriodLink(end.AddDays(-1), end) + $"&stanice={Uri.EscapeDataString(station)}";

    public static string PeriodLink(DateTimeOffset from, DateTimeOffset to) =>
        $"historie?od={from.ToUnixTimeMilliseconds()}&do={to.ToUnixTimeMilliseconds()}";

    public static string Message(AnalysisQualityFlagDto f) => f.Check == "StatisticalCoverage"
        ? string.Join(", ", f.Message.Split(", ").Select(AnalysisLabels.QualityCheck)) : f.Message;

    public static List<AnalysisQualityFlagDto> Filter(IEnumerable<AnalysisQualityFlagDto> data,
        string station, string check, string severity, string channel) => data
        .Where(f => (station.Length == 0 || f.StationCode == station)
            && (check.Length == 0 || f.Check == check)
            && (severity.Length == 0 || f.Severity == severity)
            && (channel.Length == 0 || f.Channel == channel))
        .OrderByDescending(f => f.IntervalEnd).ThenBy(f => f.StationCode)
        .ThenBy(f => f.Channel).ThenBy(f => f.Check).ToList();

    public static StationAnnotationDto Draft(AnalysisQualityFlagDto flag, Guid station) => new()
    {
        StationGuid = station, StationCode = flag.StationCode, Category = AnnotationCategories.Other,
        StartsAt = flag.IntervalEnd.AddMinutes(-10), EndsAt = flag.IntervalEnd.AddSeconds(-1),
        Title = $"Prověření · {AnalysisLabels.QualityCheck(flag.Check)}",
        AffectedChannels = flag.Channel,
        Description = $"Automatická kontrola {flag.Check}, kanál {flag.Channel}. " +
            $"Konec intervalu {flag.IntervalEnd.UtcDateTime:yyyy-MM-dd HH:mm} UTC. {Message(flag)}",
        IsAnomaly = false
    };

    // The journal stores inclusive, second-precision endpoints. Aggregates cover [end-10min, end).
    public static bool Overlaps(StationAnnotationDto entry, StationAnnotationDto draft) =>
        (draft.StationGuid == null || entry.StationGuid == null || entry.StationGuid == draft.StationGuid)
        && (draft.EndsAt == null || entry.StartsAt <= draft.EndsAt) && (entry.EndsAt == null || entry.EndsAt >= draft.StartsAt);

    public static string ChartChannel(string channel) => channel switch
    {
        "sht40" => "temperature", "bmp280" => "pressure", "sps30" or "pm" => "pm25",
        _ => channel
    };

    public static ChannelInfo? Quantity(string code) => code switch
    {
        "batteryVoltage" => new(code, "Napětí baterie", "V", 3, "", false),
        "typicalParticleSize" => new(code, "Velikost částic", "µm", 3, "sps30", false),
        _ => AnalysisLabels.Channel(code)
    };

    public static double? Value(SensorSampleDto sample, string code) => code switch
    {
        "pressure" => Measures.SensorOk(sample.Bmp280Status) ? sample.PressureHpa : null,
        "batteryVoltage" => sample.BatteryVoltage,
        "typicalParticleSize" => Measures.SensorOk(sample.Sps30Status) ? sample.TypicalParticleSize : null,
        _ => SeriesBuilder.SampleValue(sample, code, 0, 0)
    };

    public static MemoryStream Csv(IEnumerable<AnalysisQualityFlagDto> flags)
    {
        static string Escape(string value)
        {
            // Prevent spreadsheet programs from interpreting imported text as a formula.
            if (value.TrimStart().FirstOrDefault() is '=' or '+' or '-' or '@') value = "'" + value;
            return "\"" + value.Replace("\"", "\"\"") + "\"";
        }

        var stream = new MemoryStream();
        using (var writer = new StreamWriter(stream, new UTF8Encoding(true), leaveOpen: true))
        {
            writer.WriteLine("start_utc;end_utc;station;channel;check;severity;message");
            foreach (var f in flags)
            {
                string[] cells = [
                    f.IntervalEnd.UtcDateTime.AddMinutes(-10).ToString("O", CultureInfo.InvariantCulture),
                    f.IntervalEnd.UtcDateTime.ToString("O", CultureInfo.InvariantCulture),
                    f.StationCode, f.Channel, f.Check, f.Severity, f.Message
                ];
                writer.WriteLine(string.Join(';', cells.Select(Escape)));
            }
        }
        stream.Position = 0;
        return stream;
    }
}


using System.Globalization;

namespace MeteoStanice.Analysis.Tests;

/// <summary>
/// Cte export tabulek SensorSamples a Stations (CSV se zahlavim, jako data_20.12.2026) do <see cref="AnalysisSample"/>.
/// Hodnoty neobsahuji carky, proto staci jednoduche deleni radku.
/// </summary>
internal static class ExportReader
{
    public static List<AnalysisSample> ReadSamples(string folder, DateTimeOffset? from = null)
    {
        string stationsFile = Single(folder, "Stations");
        var stationCodes = new Dictionary<string, string>();
        string[] stationLines = File.ReadAllLines(stationsFile);
        string[] sh = stationLines[0].TrimStart('\uFEFF').Split(',');
        int idCol = Array.IndexOf(sh, "Id");
        int codeCol = Array.IndexOf(sh, "StationCode");
        foreach (string line in stationLines.Skip(1))
        {
            string[] c = line.Split(',');
            stationCodes[c[idCol]] = c[codeCol];
        }

        string samplesFile = new[] { "SensorSamples", "SensorsSample", "SensorSample" }
            .Select(prefix => Directory.GetFiles(folder, prefix + "*.csv").OrderBy(f => f).LastOrDefault())
            .First(f => f is not null)!;
        var result = new List<AnalysisSample>(900_000);
        using var reader = new StreamReader(samplesFile);
        string[] h = reader.ReadLine()!.TrimStart('\uFEFF').Split(',');
        int Col(string name) => Array.IndexOf(h, name) is var i and >= 0 ? i : throw new InvalidDataException($"Chybi sloupec {name}");
        int station = Col("StationId"), measured = Col("MeasuredAt"), created = Col("CreatedAt"), pm1 = Col("Pm1"), pm25 = Col("Pm25"),
            size = Col("TypicalParticleSize"), rh = Col("HumidityPercent"), volt = Col("BatteryVoltage"), status = Col("Sps30Status"),
            pm4 = Col("Pm4"), pm10 = Col("Pm10"), temp = Col("TemperatureCelsius"), pressure = Col("PressureHpa"),
            sht = Col("Sht40Status"), bmp = Col("Bmp280Status"), power = Col("PowerSource");
        while (reader.ReadLine() is { } line)
        {
            string[] c = line.Split(',');
            DateTimeOffset t = Time(c[measured]);
            if (from is { } f && t < f)
            {
                continue;
            }

            result.Add(new AnalysisSample(stationCodes[c[station]], t, Time(c[created]), Number(c[pm1]), Number(c[pm25]),
                Number(c[size]), Number(c[rh]), Number(c[volt]), c[status],
                Number(c[pm4]), Number(c[pm10]), Number(c[temp]), Number(c[pressure]), c[sht], c[bmp], c[power]));
        }

        return result;
    }

    private static string Single(string folder, string prefix) =>
        Directory.GetFiles(folder, prefix + "*.csv").OrderBy(f => f).Last();

    private static double? Number(string s) =>
        string.IsNullOrEmpty(s) ? null : double.Parse(s, NumberStyles.Float, CultureInfo.InvariantCulture);

    /// <summary>Cas z exportu PostgreSQL ("2026-11-18 19:45:20+00" nebo s mikrosekundami).</summary>
    public static DateTimeOffset Time(string s)
    {
        if (s.EndsWith("+00", StringComparison.Ordinal))
        {
            s += ":00";
        }

        return DateTimeOffset.Parse(s, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal).ToUniversalTime();
    }
}

using MeteoStanice.Contracts.Measurements;
using MeteoStanice.Contracts.Samples;
using MeteoStanice.Web.Components.Charts;

namespace MeteoStanice.Web.Services;

/// <summary>Velicina zobrazovana v grafu.</summary>
public sealed record Quantity(string Code, string Label, string Unit, int Decimals, string Color, bool BeginAtZero);

/// <summary>
/// Sestaveni casovych rad pro grafy. 10s vzorky se prumeruji do oken pevne delky (zarovnanych na nasobky okna,
/// takze body vsech stanic lezi na stejnych casech). Vypadek delsi nez trojnasobek okna (nejmene 1 min) krivku prerusi,
/// chybejici data se tedy nespojuji carou (stejne jako v Monitoru).
/// </summary>
public static class SeriesBuilder
{
    public static IReadOnlyList<Quantity> Quantities(IEnumerable<Options.PollutantOption> pollutants)
    {
        List<Quantity> list = pollutants
            .Select(p => new Quantity(p.Code, p.Label, p.Unit, 1, p.Color, true))
            .ToList();
        list.Add(new Quantity("temperature", "Teplota", "°C", 1, "#D32F2F", false));
        list.Add(new Quantity("humidity", "Relativní vlhkost", "%", 0, "#1E88E5", false));
        list.Add(new Quantity("pressure", "Tlak přepočtený na hladinu moře", "hPa", 1, "#2E7D32", false));
        return list;
    }

    /// <summary>Hodnota veliciny z 10s vzorku; null pri neplatnem cteni prislusneho senzoru.</summary>
    public static double? SampleValue(SensorSampleDto sample, string code, double correctionPercent, double altitude)
    {
        switch (code)
        {
            case "pm1":
            case "pm25":
            case "pm4":
            case "pm10":
                return Measures.SamplePm(sample, code, correctionPercent);
            case "temperature":
                return Measures.SensorOk(sample.Sht40Status) ? sample.TemperatureCelsius : null;
            case "humidity":
                return Measures.SensorOk(sample.Sht40Status) ? sample.HumidityPercent : null;
            case "pressure":
                if (!Measures.SensorOk(sample.Bmp280Status))
                {
                    return null;
                }

                double? temperature = Measures.SensorOk(sample.Sht40Status) ? sample.TemperatureCelsius : null;
                return Measures.SeaLevelPressure(sample.PressureHpa, temperature, altitude);
            default:
                return null;
        }
    }

    /// <summary>Hodnota veliciny z 10min agregatu (PM vcetne korekce SPS30).</summary>
    public static double? AggregateValue(MeasurementDto measurement, string code, double altitude) => code switch
    {
        "pm1" or "pm25" or "pm4" or "pm10" => Measures.AggregatePm(measurement, code),
        "temperature" => measurement.TemperatureCelsius,
        "humidity" => measurement.HumidityPercent,
        "pressure" => Measures.SeaLevelPressure(measurement.PressureHpa, measurement.TemperatureCelsius, altitude),
        _ => null
    };

    /// <summary>Prumery do oken delky windowSeconds; cas bodu je zacatek okna.</summary>
    public static List<ChartPoint> Bucket(IEnumerable<(DateTimeOffset Time, double? Value)> values, int windowSeconds)
    {
        long windowMs = Math.Max(1, windowSeconds) * 1000L;
        List<(long Start, double Mean)> buckets = values
            .Where(item => item.Value is { } v && !double.IsNaN(v))
            .GroupBy(item => item.Time.ToUnixTimeMilliseconds() / windowMs * windowMs)
            .OrderBy(group => group.Key)
            .Select(group => (group.Key, group.Average(item => item.Value!.Value)))
            .ToList();
        return WithGaps(buckets, Math.Max(3 * windowMs, 60_000));
    }

    /// <summary>Body bez dalsiho prumerovani (napr. 10min agregaty), s prerusenim pri vypadku delsim nez maxGap.</summary>
    public static List<ChartPoint> Points(IEnumerable<(DateTimeOffset Time, double? Value)> values, TimeSpan maxGap)
    {
        List<(long, double)> points = values
            .Where(item => item.Value is { } v && !double.IsNaN(v))
            .OrderBy(item => item.Time)
            .Select(item => (item.Time.ToUnixTimeMilliseconds(), item.Value!.Value))
            .ToList();
        return WithGaps(points, (long)maxGap.TotalMilliseconds);
    }

    private static List<ChartPoint> WithGaps(List<(long X, double Y)> points, long maxGapMs)
    {
        List<ChartPoint> result = new(points.Count + 8);
        for (int i = 0; i < points.Count; i++)
        {
            if (i > 0 && points[i].X - points[i - 1].X > maxGapMs)
            {
                result.Add(new ChartPoint(points[i - 1].X + 1, null));
            }

            result.Add(new ChartPoint(points[i].X, points[i].Y));
        }

        return result;
    }

    /// <summary>Delka okna tak, aby krivka mela nejvyse asi maxPoints bodu (nasobek 10 s).</summary>
    public static int WindowSeconds(TimeSpan period, int maxPoints)
    {
        double seconds = period.TotalSeconds / Math.Max(1, maxPoints);
        return Math.Max(10, (int)Math.Ceiling(seconds / 10.0) * 10);
    }
}

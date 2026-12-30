namespace MeteoStanice.Quality;

public readonly record struct PmObservation(Guid StationId, DateTimeOffset Time, double? Value, string Status);

/// <summary>PM2.5 checks at interval closure. No observation at or after end is used.</summary>
public static class IntervalQuality
{
    public const int HistoryMinutes = 60;
    private const int StepsPerMinute = 6;
    private const int History = HistoryMinutes * StepsPerMinute;
    private const int Size = 10 * StepsPerMinute;

    public static List<QualityFlagCandidate> Evaluate(Guid station, DateTimeOffset end,
        IEnumerable<PmObservation> observations, IReadOnlyList<Guid>? group = null)
    {
        bool compare = group is { Count: 3 } && group.Contains(station) && group.Distinct().Count() == 3;
        IEnumerable<Guid> stations = compare ? group! : [station];
        var data = stations.ToDictionary(id => id, _ => Enumerable.Repeat(double.NaN, History + Size).ToArray());
        var start = end.AddMinutes(-HistoryMinutes - 10);
        foreach (var item in observations)
        {
            if (!data.TryGetValue(item.StationId, out var series) || item.Time < start || item.Time >= end ||
                item.Value is not double value || !double.IsFinite(value) || value < 0 ||
                !(string.IsNullOrEmpty(item.Status) || item.Status.Equals("OK", StringComparison.OrdinalIgnoreCase)
                  || item.Status.Equals("None", StringComparison.OrdinalIgnoreCase)))
                continue;
            var ticks = (item.Time - start).Ticks;
            if (ticks % (10 * TimeSpan.TicksPerSecond) == 0)
                series[ticks / (10 * TimeSpan.TicksPerSecond)] = value;
        }

        List<QualityFlagCandidate> flags = [];
        void Add(string code, string message) =>
            flags.Add(new() { ChannelCode = "pm25", CheckCode = code, Message = message });
        var pm = data[station];
        var differences = new List<double>(Size);
        bool outlier = false, frozen = false;
        int run = 0, consecutive = 0;
        bool spikeReady = false, flatReady = false;
        for (int i = History - 29; i < pm.Length; i++)
        {
            consecutive = double.IsNaN(pm[i]) ? 0 : consecutive + 1;
            run = double.IsNaN(pm[i]) ? 0 : pm[i] == pm[i - 1] ? run + 1 : 1;
            if (i < History || double.IsNaN(pm[i])) continue;
            if (consecutive >= 30) flatReady = true;
            if (run >= 30) frozen = true;
            if (i > History && double.IsFinite(pm[i - 1])) differences.Add(Math.Abs(pm[i] - pm[i - 1]));
            if (outlier) continue;
            var previous = Valid(pm[(i - 31)..i]);
            if (previous.Length < 16) continue;
            spikeReady = true;
            double level = Median(previous);
            double scale = RobustScale(previous, level, Math.Max(.5, .05 * level));
            outlier = Math.Abs(pm[i] - level) > 6.05 * scale;
        }

        if (outlier) Add("HampelOutlier", "PM2,5 se výrazně liší od předchozích vzorků.");
        if (frozen) Add("SampleFlatline", "Nejméně 30 shodných vzorků PM2,5 za sebou.");
        if (differences.Count >= 45 && Median(differences.ToArray()) > Math.Max(3, .2 * Median(Valid(pm[History..]))))
            Add("ExcessiveNoise", "Neobvykle velké rozdíly sousedních vzorků PM2,5.");
        bool crossReady = false;
        if (compare && Deviates(pm, data.Values, out crossReady))
            Add("CrossStationDeviation", "PM2,5 se odchyluje od obvyklého poměru ke společnému mediánu tří stanic.");
        List<string> skipped = [];
        if (!spikeReady) skipped.Add("HampelOutlier");
        if (!flatReady) skipped.Add("SampleFlatline");
        if (differences.Count < 45) skipped.Add("ExcessiveNoise");
        if (!crossReady) skipped.Add("CrossStationDeviation");
        if (skipped.Count > 0)
            flags.Add(new() { ChannelCode = "pm25", Severity = "Information", CheckCode = "StatisticalCoverage",
                Message = string.Join(", ", skipped) });
        return flags;
    }

    private static bool Deviates(double[] target, IEnumerable<double[]> stations, out bool ready)
    {
        ready = false;
        var ratios = new double[HistoryMinutes + 10];
        for (int m = 0; m < ratios.Length; m++)
        {
            int index = m * StepsPerMinute;
            double Minute(double[] series)
            {
                var valid = Valid(series[index..(index + StepsPerMinute)]);
                return valid.Length >= 4 ? Median(valid) : double.NaN;
            }
            var values = stations.Select(Minute).ToArray();
            if (values.Any(double.IsNaN))
            {
                ratios[m] = double.NaN;
                continue;
            }
            double center = Median(values);
            double observed = Minute(target);
            ratios[m] = Math.Log((observed + 1) / (center + 1));
            if (m < HistoryMinutes) continue;
            var prior = Valid(ratios[(m - HistoryMinutes)..m]);
            if (prior.Length < 30) continue;
            ready = true;
            double baseline = Median(prior);
            double expected = (center + 1) * Math.Exp(baseline) - 1;
            if (Math.Abs(ratios[m] - baseline) > 6 * RobustScale(prior, baseline, .03) &&
                Math.Abs(observed - expected) > 5)
                return true;
        }
        return false;
    }

    private static double[] Valid(double[] x) => x.Where(double.IsFinite).ToArray();
    private static double RobustScale(double[] x, double median, double floor) =>
        Math.Max(floor, 1.4826 * Median(x.Select(v => Math.Abs(v - median)).ToArray()));

    private static double Median(double[] x)
    {
        Array.Sort(x);
        return (x[(x.Length - 1) / 2] + x[x.Length / 2]) / 2;
    }
}

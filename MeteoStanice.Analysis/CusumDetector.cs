using MeteoStanice.Contracts.Analysis;
using static MeteoStanice.Analysis.NumericHelpers;

namespace MeteoStanice.Analysis;

/// <summary>D5 podle analysis/detekce/d5_cusum.py. Vyhodnocuje pouze zvolené období bez okrajů D2/D3.</summary>
public static class CusumDetector
{
    private const double K = 0.5;
    private const double H = 5;
    private const int Bands = 8;
    private readonly record struct Hour(double Concentration, double Ratio);

    public static CusumResultDto Evaluate(SampleGrid grid, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        DateTimeOffset first = DateTimeOffset.MaxValue, last = DateTimeOffset.MinValue;
        List<int> indices = [];
        for (int i = 0; i < grid.Stations.Length; i++)
        {
            var samples = grid.SamplesByStation[grid.Stations[i]];
            var begin = Array.Find(samples, s => grid.InPeriod(s.MeasuredAt));
            if (begin is null) continue;
            var end = Array.FindLast(samples, s => grid.InPeriod(s.MeasuredAt))!;
            indices.Add(i);
            if (begin.MeasuredAt < first) first = begin.MeasuredAt;
            if (end.MeasuredAt > last) last = end.MeasuredAt;
        }
        if (indices.Count != 3)
            return new(K, H, [], "D5 vyžaduje data tří společně umístěných stanic.");

        DateTimeOffset start = new(SampleGrid.FloorTicks(first.UtcTicks, TimeSpan.TicksPerHour), TimeSpan.Zero);
        int count = (int)(last - start).TotalHours + 1;
        // Python dělí na středu první a poslední hodinové značky, trénink končí ostrou nerovností.
        int split = count / 2;
        if (split < 2)
            return new(K, H, [], "Pro D5 zvolte delší období. První polovina musí obsahovat alespoň dvě platné hodiny.");

        var hours = new Hour[3][];
        for (int i = 0; i < 3; i++)
        {
            double[] target = grid.Pm25[indices[i]];
            double[] a = grid.Pm25[indices[(i + 1) % 3]], b = grid.Pm25[indices[(i + 2) % 3]];
            hours[i] = new Hour[count];
            List<double> levels = new(360), ratios = new(360);
            int pos = 0;
            while (pos < grid.Length && grid.TimeAt(pos) < first) pos++;
            for (int h = 0; h < count; h++)
            {
                ct.ThrowIfCancellationRequested();
                levels.Clear();
                ratios.Clear();
                var until = start.AddHours(h + 1);
                for (; pos < grid.Length && grid.TimeAt(pos) < until && grid.TimeAt(pos) <= last; pos++)
                {
                    // np.median obou ostatních vyžaduje obě měření. Úroveň lze použít i bez cílového vzorku.
                    double other = (a[pos] + b[pos]) / 2;
                    if (!double.IsFinite(other) || other <= -1) continue;
                    levels.Add(Math.Log(1 + other));
                    if (double.IsFinite(target[pos]) && target[pos] > -1)
                        ratios.Add(Math.Log((target[pos] + 1) / (other + 1)));
                }
                hours[i][h] = new(MedianInPlace(levels), MedianInPlace(ratios));
            }
        }

        // Společné hranice pásem, ale vlastní křivka a škála každé stanice.
        var levelsTrain = hours.SelectMany(series => series.Take(split))
            .Select(hour => hour.Concentration).Where(double.IsFinite).ToArray();
        if (levelsTrain.Length == 0)
            return new(K, H, [], "Pro D5 chybějí společná měření PM2,5 v první polovině období.");
        double lo = levelsTrain.Min(), hi = levelsTrain.Max();
        if (hi == lo) hi = lo + 1;
        var edges = Enumerable.Range(1, Bands).Select(n => lo + n * ((hi - lo) / Bands)).ToArray();
        edges[^1] = hi;
        List<StationCusumDto> results = [];
        for (int i = 0; i < 3; i++)
        {
            var train = hours[i].Take(split).Where(x => double.IsFinite(x.Ratio)).ToArray();
            if (train.Length < 2) continue;
            // pandas.cut zahrnuje horní hranici. Prázdná pásma se při interpolaci přeskočí.
            var curve = train.GroupBy(x => Array.FindIndex(edges, edge => x.Concentration <= edge))
                .OrderBy(g => g.Key)
                .Select(g => new Hour(NanMedian(g.Select(x => x.Concentration)), NanMedian(g.Select(x => x.Ratio))))
                .ToArray();
            double Residual(Hour x) => x.Ratio - Expected(curve, x.Concentration);
            var residuals = train.Select(Residual).ToArray();
            double center = NanMedian(residuals);
            double scale = 1.4826 * NanMedian(residuals.Select(r => Math.Abs(r - center)));
            bool fallback = scale == 0;
            if (fallback) scale = 1e-6;
            // Nový součet od první testovací hodiny, žádné nulování po alarmu.
            var test = hours[i].Skip(split).Select(x => Residual(x) / scale);
            var series = Accumulate(start.AddHours(split), test);
            results.Add(new(grid.Stations[indices[i]], train.Length, scale, fallback,
                series.Count(x => x.Valid), series.Count(x => x.Alarm),
                series.Where((x, j) => x.Alarm && (j == 0 || !series[j - 1].Alarm)).Count(),
                series.FirstOrDefault(x => x.Alarm)?.Start, series));
        }

        return results.Count == 0
            ? new(K, H, [], "Pro D5 chybějí alespoň dvě platné společné hodiny v první polovině období.")
            : new(K, H, results);
    }

    private static double Expected(Hour[] curve, double x)
    {
        if (x <= curve[0].Concentration) return curve[0].Ratio;
        for (int i = 1; i < curve.Length; i++)
        {
            var left = curve[i - 1];
            var right = curve[i];
            if (x == right.Concentration) return right.Ratio;
            if (x < right.Concentration)
                return left.Ratio + (right.Ratio - left.Ratio) / (right.Concentration - left.Concentration)
                    * (x - left.Concentration);
        }
        return curve[^1].Ratio;
    }

    internal static List<CusumHourDto> Accumulate(DateTimeOffset start, IEnumerable<double> standardized)
    {
        List<CusumHourDto> hours = [];
        double plus = 0, minus = 0;
        foreach (double value in standardized)
        {
            bool valid = double.IsFinite(value);
            double z = valid ? value : 0;
            plus = Math.Max(0, plus + z - K);
            minus = Math.Min(0, minus + z + K);
            hours.Add(new(start.AddHours(hours.Count), plus, minus, valid, valid && (plus > H || minus < -H)));
        }
        return hours;
    }
}

namespace MeteoStanice.Analysis;

/// <summary>Desetiminutove priznaky jedne stanice pro model D6.</summary>
public sealed record FeatureRow(string Station, DateTimeOffset IntervalStart, float[] Values)
{
    public float[]? TreeInputs { get; init; }
}

/// <summary>
/// Sest priznaku za desetiminutovy interval (Python: detekce.d6_isolation_forest.features):
/// log_pm25, rozdil_od_ostatnich, variabilita, rh, pm1_pm25, velikost. Interval s chybejicim priznakem se vynecha.
/// </summary>
public static class FeatureBuilder
{
    public static readonly string[] FeatureNames =
        ["log_pm25", "rozdil_od_ostatnich", "variabilita", "rh", "pm1_pm25", "velikost"];

    private static readonly long BinTicks = TimeSpan.FromMinutes(10).Ticks;

    public static List<FeatureRow> Build(SampleGrid grid, CrossStationResult cross, CancellationToken ct = default, bool includeTree = false)
    {
        var rows = new List<FeatureRow>();
        for (int k = 0; k < grid.Stations.Length; k++)
        {
            string station = grid.Stations[k];
            var bins = new SortedDictionary<long, BinData>();
            BinData Bin(long ticks)
            {
                ct.ThrowIfCancellationRequested();
                long key = SampleGrid.FloorTicks(ticks, BinTicks);
                if (!bins.TryGetValue(key, out BinData? b))
                {
                    b = new BinData();
                    bins[key] = b;
                }

                return b;
            }

            // PM2,5 z mrizky (jen platne hodnoty): prumer a smerodatna odchylka
            for (int i = 0; i < grid.Length; i++)
            {
                Bin(grid.TimeAt(i).UtcTicks).Pm25.Add(grid.Pm25[k][i]);
            }

            // reziduum D3 (minutove) -> prumer za interval
            for (int m = 0; m < cross.MinuteCount; m++)
            {
                long ticks = cross.MinuteStartTicks + m * TimeSpan.TicksPerMinute;
                Bin(ticks).Residual.Add(cross.Residual[k][m]);
            }

            // vlhkost, pomer PM1/PM2,5 a velikost castic ze vzorku stanice (bez filtru stavu SPS30, jako v Pythonu)
            foreach (AnalysisSample s in grid.SamplesByStation[station])
            {
                BinData b = Bin(s.MeasuredAt.UtcTicks);
                b.Rh.Add(s.HumidityPercent ?? double.NaN);
                double ratio = s.Pm1 is double p1 && s.Pm25 is double p25 && p25 > 0.5 ? p1 / p25 : double.NaN;
                b.Ratio.Add(ratio);
                b.Size.Add(s.TypicalParticleSize ?? double.NaN);
            }

            foreach ((long key, BinData b) in bins)
            {
                ct.ThrowIfCancellationRequested();
                // Skóre patří celému intervalu. Do výsledku nesmí zasáhnout další měření za koncem období.
                if (key < grid.PeriodFrom.UtcTicks || key + BinTicks > grid.PeriodTo.UtcTicks)
                {
                    continue;
                }

                double[] v =
                [
                    Log1p(NumericHelpers.NanMean(b.Pm25)),
                    NumericHelpers.NanMean(b.Residual),
                    Log1p(NumericHelpers.NanStd(b.Pm25)),
                    NumericHelpers.NanMean(b.Rh),
                    NumericHelpers.NanMedian(b.Ratio),
                    NumericHelpers.NanMedian(b.Size),
                ];
                if (v.Any(double.IsNaN))
                {
                    continue;
                }

                float[] values = v.Select(x => (float)x).ToArray();
                var row = new FeatureRow(station, new DateTimeOffset(key, TimeSpan.Zero), values);
                if (includeTree && values.All(float.IsFinite))
                {
                    double step = NumericHelpers.NanMedian(b.Pm25.Zip(b.Pm25.Skip(1), (a, c) => Math.Abs(a - c)));
                    double peak = b.Pm25.Where(double.IsFinite).Max();
                    if (double.IsFinite(step))
                        row = row with { TreeInputs = [.. values, (float)peak,
                            (float)(peak - NumericHelpers.NanMedian(b.Pm25)), (float)step] };
                }
                rows.Add(row);
            }
        }

        return rows;
    }

    private static double Log1p(double x) => double.IsNaN(x) ? double.NaN : Math.Log(1 + x);

    private sealed class BinData
    {
        public List<double> Pm25 { get; } = new(60);

        public List<double> Residual { get; } = new(10);

        public List<double> Rh { get; } = new(60);

        public List<double> Ratio { get; } = new(60);

        public List<double> Size { get; } = new(60);
    }
}

namespace MeteoStanice.Analysis;

/// <summary>Vysledek mezistanicniho porovnani D3 na minutove mrizce.</summary>
public sealed class CrossStationResult
{
    public required long MinuteStartTicks { get; init; }

    public required int MinuteCount { get; init; }

    /// <summary>Minutove mediany PM2,5 [stanice][minuta].</summary>
    public required double[][] MinuteMedian { get; init; }

    /// <summary>Rezidua log-pomeru po odecteni klouzaveho zakladu [stanice][minuta] (Python: resid).</summary>
    public required double[][] Residual { get; init; }

    /// <summary>Priznak D3 [stanice][minuta].</summary>
    public required bool[][] MinuteFlags { get; init; }

    public required double[] Scales { get; init; }

    public int MinuteIndex(long ticks) => (int)((SampleGrid.FloorTicks(ticks, TimeSpan.TicksPerMinute) - MinuteStartTicks) / TimeSpan.TicksPerMinute);
}

/// <summary>
/// Detektory D1-D4 a D7 prepsane z analysis/detekce (d1_rozsah.py, d2_hampel.py, d3_mezi_stanicemi.py,
/// d4_zamrzla_hodnota.py, d7_vypadky.py). Vstupem je desetisekundova mrizka, vystupem priznak pro kazdy vzorek.
/// </summary>
public static class Detectors
{
    /// <summary>D1: PM2,5 mimo merici rozsah senzoru.</summary>
    public static bool[] Range(double[] pm) => Range(pm, Channels.Pm25);

    /// <summary>D1: hodnota veliciny mimo jeji rozsah.</summary>
    public static bool[] Range(double[] values, ChannelDefinition channel)
    {
        var flags = new bool[values.Length];
        for (int i = 0; i < values.Length; i++)
        {
            flags[i] = values[i] < channel.RangeLow || values[i] > channel.RangeHigh;
        }

        return flags;
    }

    /// <summary>D2: |x - klouzavy median| > k * max(1,4826 * MAD, max(0,5; 0,05 * |median|)).</summary>
    public static bool[] Hampel(double[] pm, int window = AnalysisParameters.HampelWindowSamples,
        double k = AnalysisParameters.HampelK, CancellationToken ct = default)
        => Hampel(pm, Channels.Pm25, window, k, ct);

    /// <summary>D2 s minimalnim sumem dane veliciny (<see cref="ChannelDefinition.HampelMinNoise"/>).</summary>
    public static bool[] Hampel(double[] pm, ChannelDefinition channel, int window = AnalysisParameters.HampelWindowSamples,
        double k = AnalysisParameters.HampelK, CancellationToken ct = default)
    {
        int minPeriods = window / 2 + 1;
        double[] med = NumericHelpers.RollingCenteredMedian(pm, window, minPeriods, ct);
        var dev = new double[pm.Length];
        for (int i = 0; i < pm.Length; i++)
        {
            dev[i] = Math.Abs(pm[i] - med[i]);
        }

        double[] mad = NumericHelpers.RollingCenteredMedian(dev, window, minPeriods, ct);
        var flags = new bool[pm.Length];
        for (int i = 0; i < pm.Length; i++)
        {
            double floor = NumericHelpers.NanPropagatingMax(channel.HampelMinNoise,
                channel.HampelMinNoiseRelative * Math.Abs(med[i]));
            double scale = NumericHelpers.NanPropagatingMax(mad[i] * 1.4826, floor);
            flags[i] = !double.IsNaN(pm[i]) && dev[i] > k * scale;
        }

        return flags;
    }

    /// <summary>
    /// D3: minutovy log-pomer stanice k medianu vsech stanic po odecteni klouzaveho zakladu 6 h;
    /// priznak, kdyz |reziduum| > k * robustni skala a zaroven |PM - ocekavani| > 5 ug/m3.
    /// </summary>
    public static CrossStationResult CrossStation(SampleGrid grid, CancellationToken ct = default)
        => CrossStation(grid, Channels.Pm25, ct);

    /// <summary>
    /// D3 pro danou velicinu: u PM log-pomer (jako vyse), u teploty, vlhkosti a tlaku rozdil od medianu stanic.
    /// Staly rozdil senzoru (i nadmorske vysky) odecte klouzavy zaklad; prah je max(k * skala, absolutni prah veliciny).
    /// </summary>
    public static CrossStationResult CrossStation(SampleGrid grid, ChannelDefinition channel, CancellationToken ct = default)
    {
        double[][] values = grid.Of(channel);
        long minute0 = grid.MinuteTicksAt(0);
        long minuteEnd = grid.MinuteTicksAt(grid.Length - 1);
        int minutes = (int)((minuteEnd - minute0) / TimeSpan.TicksPerMinute) + 1;
        int n = grid.Stations.Length;

        // 1min mediany 10s hodnot (pandas resample("1min").median())
        var pm1 = new double[n][];
        for (int k = 0; k < n; k++)
        {
            ct.ThrowIfCancellationRequested();
            var buckets = new List<double>[minutes];
            for (int i = 0; i < grid.Length; i++)
            {
                double v = values[k][i];
                if (double.IsNaN(v))
                {
                    continue;
                }

                int m = (int)((grid.MinuteTicksAt(i) - minute0) / TimeSpan.TicksPerMinute);
                (buckets[m] ??= new List<double>(6)).Add(v);
            }

            pm1[k] = new double[minutes];
            for (int m = 0; m < minutes; m++)
            {
                pm1[k][m] = buckets[m] is { } list ? NumericHelpers.MedianInPlace(list) : double.NaN;
            }
        }

        // median vsech stanic; chybi-li kterakoli stanice, je NaN (skipna=False)
        var center = new double[minutes];
        var tmp = new List<double>(n);
        for (int m = 0; m < minutes; m++)
        {
            tmp.Clear();
            bool missing = false;
            for (int k = 0; k < n; k++)
            {
                if (double.IsNaN(pm1[k][m]))
                {
                    missing = true;
                    break;
                }

                tmp.Add(pm1[k][m]);
            }

            center[m] = missing ? double.NaN : NumericHelpers.MedianInPlace(tmp);
        }

        var residual = new double[n][];
        var flags = new bool[n][];
        var scales = new double[n];
        for (int k = 0; k < n; k++)
        {
            var r = new double[minutes];
            for (int m = 0; m < minutes; m++)
            {
                r[m] = channel.CrossMode == CrossMode.LogRatio
                    ? Math.Log((pm1[k][m] + 1) / (center[m] + 1))
                    : pm1[k][m] - center[m];
            }

            double[] baseline = NumericHelpers.RollingMedian(r, AnalysisParameters.CrossBaselineHalfMinutes - 1,
                AnalysisParameters.CrossBaselineHalfMinutes, AnalysisParameters.CrossBaselineMinPeriods, ct);
            var resid = new double[minutes];
            var expected = new double[minutes];
            for (int m = 0; m < minutes; m++)
            {
                resid[m] = r[m] - baseline[m];
                expected[m] = channel.CrossMode == CrossMode.LogRatio
                    ? (center[m] + 1) * Math.Exp(baseline[m]) - 1
                    : center[m] + baseline[m];
            }

            double med = NumericHelpers.NanMedian(resid);
            double mad = NumericHelpers.NanMedian(resid.Select(v => Math.Abs(v - med)));
            double scale = Math.Max(1.4826 * mad, channel.CrossMinScale);
            if (double.IsNaN(mad))
            {
                scale = channel.CrossMinScale;
            }

            var f = new bool[minutes];
            for (int m = 0; m < minutes; m++)
            {
                f[m] = Math.Abs(resid[m]) > AnalysisParameters.CrossK * scale
                       && Math.Abs(pm1[k][m] - expected[m]) > channel.CrossAbs;
            }

            residual[k] = resid;
            flags[k] = f;
            scales[k] = scale;
        }

        return new CrossStationResult
        {
            MinuteStartTicks = minute0,
            MinuteCount = minutes,
            MinuteMedian = pm1,
            Residual = residual,
            MinuteFlags = flags,
            Scales = scales,
        };
    }

    /// <summary>Priznak D3 prevedeny zpet na desetisekundovou mrizku (cela minuta).</summary>
    public static bool[] CrossStationOnGrid(SampleGrid grid, CrossStationResult cross, int stationIndex)
    {
        var flags = new bool[grid.Length];
        for (int i = 0; i < grid.Length; i++)
        {
            int m = (int)((grid.MinuteTicksAt(i) - cross.MinuteStartTicks) / TimeSpan.TicksPerMinute);
            flags[i] = cross.MinuteFlags[stationIndex][m];
        }

        return flags;
    }

    /// <summary>D4: alespon 30 po sobe jdoucich stejnych hodnot (5 min); chybejici vzorek rozdeluje beh.</summary>
    public static bool[] Flatline(double[] pm, int minimum = AnalysisParameters.FlatlineSamples)
    {
        var flags = new bool[pm.Length];
        int runStart = 0;
        for (int i = 1; i <= pm.Length; i++)
        {
            bool same = i < pm.Length && !double.IsNaN(pm[i]) && !double.IsNaN(pm[i - 1]) && pm[i] - pm[i - 1] == 0;
            if (same)
            {
                continue;
            }

            int runLength = i - runStart; // prvni prvek behu + pocet shodnych
            if (runLength >= minimum)
            {
                for (int j = runStart; j < i; j++)
                {
                    flags[j] = !double.IsNaN(pm[j]);
                }
            }

            runStart = i;
        }

        return flags;
    }

    /// <summary>D7: vypadky (mezera mezi vzorky > 60 s) a pozdni doruceni (CreatedAt - MeasuredAt > 60 s).</summary>
    public static List<Segment> Gaps(SampleGrid grid, CancellationToken ct = default)
    {
        var step = TimeSpan.FromSeconds(AnalysisParameters.SampleSeconds);
        var result = new List<Segment>();
        foreach (string station in grid.Stations)
        {
            ct.ThrowIfCancellationRequested();
            AnalysisSample[] samples = grid.SamplesByStation[station];
            DateTimeOffset[] times = samples.Select(s => s.MeasuredAt).Distinct().OrderBy(t => t).ToArray();
            for (int i = 1; i < times.Length; i++)
            {
                double d = (times[i] - times[i - 1]).TotalSeconds;
                if (d > AnalysisParameters.GapSeconds)
                {
                    // Délku výpadku určí i okolní vzorky, do souhrnu patří jen průnik s obdobím.
                    DateTimeOffset start = times[i - 1] + step;
                    DateTimeOffset end = times[i];
                    start = start < grid.PeriodFrom ? grid.PeriodFrom : start;
                    end = end > grid.PeriodTo ? grid.PeriodTo : end;
                    if (end > start)
                    {
                        result.Add(new Segment(station, DetectionMethod.Gap, start, end - start > step ? end - step : start,
                            (end - start).TotalSeconds, double.NaN, string.Empty));
                    }
                }
            }

            AnalysisSample[] late = samples
                .Where(s => grid.InPeriod(s.MeasuredAt) && (s.CreatedAt - s.MeasuredAt).TotalSeconds > AnalysisParameters.LateDeliverySeconds)
                .ToArray();
            int startIndex = 0;
            for (int i = 1; i <= late.Length; i++)
            {
                bool split = i == late.Length || (late[i].MeasuredAt - late[i - 1].MeasuredAt).TotalSeconds > AnalysisParameters.SampleSeconds;
                if (!split)
                {
                    continue;
                }

                var part = late[startIndex..i];
                DateTimeOffset from = part.Min(s => s.MeasuredAt);
                DateTimeOffset to = part.Max(s => s.MeasuredAt);
                double maxDelay = part.Max(s => (s.CreatedAt - s.MeasuredAt).TotalSeconds);
                result.Add(new Segment(station, DetectionMethod.LateDelivery, from, to,
                    (to - from).TotalSeconds + AnalysisParameters.SampleSeconds, maxDelay, string.Empty));
                startIndex = i;
            }
        }

        return result;
    }

    /// <summary>Useky podpeti: napeti clanku pod 3,2 V, mezery do 60 s se slucuji, konec se prodluzuje o 60 s.</summary>
    public static List<Segment> Undervoltage(SampleGrid grid, CancellationToken ct = default)
    {
        var result = new List<Segment>();
        var merge = TimeSpan.FromSeconds(AnalysisParameters.UndervoltageMergeSeconds);
        var tail = TimeSpan.FromSeconds(AnalysisParameters.UndervoltageTailSeconds);
        foreach (string station in grid.Stations)
        {
            ct.ThrowIfCancellationRequested();
            DateTimeOffset[] low = grid.SamplesByStation[station]
                .Where(s => s.BatteryVoltage is double v && v < AnalysisParameters.UndervoltageVolts)
                .Select(s => s.MeasuredAt)
                .OrderBy(t => t)
                .ToArray();
            int start = 0;
            for (int i = 1; i <= low.Length; i++)
            {
                if (i < low.Length && low[i] - low[i - 1] <= merge)
                {
                    continue;
                }

                if (low.Length > 0)
                {
                    DateTimeOffset to = low[i - 1] + tail;
                    result.Add(new Segment(station, DetectionMethod.Undervoltage, low[start], to, (to - low[start]).TotalSeconds, double.NaN, string.Empty));
                }

                start = i;
            }
        }

        return result;
    }

    /// <summary>
    /// Useky s chybou cteni senzoru: vzorky, u nichz SHT40, BMP280 nebo SPS30 nehlasi platne cteni
    /// (stav jiny nez OK, None nebo prazdny). Mezery do 5 min se slucuji; Detail = nejcastejsi stav, MaxValue = pocet vzorku.
    /// </summary>
    public static List<Segment> SensorErrors(SampleGrid grid, CancellationToken ct = default)
    {
        var result = new List<Segment>();
        (string Channel, Func<AnalysisSample, string> Status)[] sensors =
        [
            ("sht40", s => s.Sht40Status ?? string.Empty),
            ("bmp280", s => s.Bmp280Status ?? string.Empty),
            ("sps30", s => s.Sps30Status ?? string.Empty),
        ];
        foreach (string station in grid.Stations)
        {
            ct.ThrowIfCancellationRequested();
            foreach ((string channel, Func<AnalysisSample, string> status) in sensors)
            {
                AnalysisSample[] bad = grid.SamplesByStation[station]
                    .Where(s => grid.InPeriod(s.MeasuredAt) && !AnalysisParameters.ValidSensorStatus.Contains(status(s)))
                    .ToArray();
                result.AddRange(Runs(station, bad, DetectionMethod.SensorError, channel,
                    part => part.GroupBy(status).OrderByDescending(g => g.Count()).First().Key));
            }
        }

        return result;
    }

    /// <summary>Useky behu na baterii (PowerSource = BAT); mezery do 5 min se slucuji, MaxValue = nejnizsi napeti.</summary>
    public static List<Segment> BatteryPower(SampleGrid grid, CancellationToken ct = default)
    {
        var result = new List<Segment>();
        foreach (string station in grid.Stations)
        {
            ct.ThrowIfCancellationRequested();
            AnalysisSample[] battery = grid.SamplesByStation[station]
                .Where(s => grid.InPeriod(s.MeasuredAt) && string.Equals(s.PowerSource, "BAT", StringComparison.OrdinalIgnoreCase))
                .ToArray();
            foreach (Segment segment in Runs(station, battery, DetectionMethod.BatteryPower, string.Empty, _ => null))
            {
                double minVoltage = battery
                    .Where(s => s.MeasuredAt >= segment.From && s.MeasuredAt <= segment.To && s.BatteryVoltage is not null)
                    .Select(s => s.BatteryVoltage!.Value)
                    .DefaultIfEmpty(double.NaN)
                    .Min();
                result.Add(segment with { MaxValue = minVoltage });
            }
        }

        return result;
    }

    /// <summary>
    /// Poruseni poradi hmotnostnich frakci PM1 &lt;= PM2,5 &lt;= PM4 &lt;= PM10 v platnem 10s vzorku SPS30
    /// (stejna kontrola jako ParticleMassOrder v MeteoStanice.Quality, ale nad 10s vzorky).
    /// </summary>
    public static List<Segment> ParticleOrder(SampleGrid grid, CancellationToken ct = default)
    {
        var result = new List<Segment>();
        foreach (string station in grid.Stations)
        {
            ct.ThrowIfCancellationRequested();
            AnalysisSample[] bad = grid.SamplesByStation[station]
                .Where(s => grid.InPeriod(s.MeasuredAt) && AnalysisParameters.ValidSensorStatus.Contains(s.Sps30Status ?? string.Empty)
                            && s is { Pm1: double pm1, Pm25: double pm25, Pm4: double pm4, Pm10: double pm10 }
                            && (pm1 > pm25 || pm25 > pm4 || pm4 > pm10))
                .ToArray();
            result.AddRange(Runs(station, bad, DetectionMethod.ParticleOrder, "pm", _ => null));
        }

        return result;
    }

    /// <summary>Souvisle useky vzorku (mezery do <see cref="AnalysisParameters.EpisodeGapSeconds"/> se slucuji).</summary>
    private static IEnumerable<Segment> Runs(string station, AnalysisSample[] samples, DetectionMethod method, string channel,
        Func<AnalysisSample[], string?> detail)
    {
        AnalysisSample[] ordered = samples.OrderBy(s => s.MeasuredAt).ToArray();
        var merge = TimeSpan.FromSeconds(AnalysisParameters.EpisodeGapSeconds);
        int start = 0;
        for (int i = 1; i <= ordered.Length; i++)
        {
            if (i < ordered.Length && ordered[i].MeasuredAt - ordered[i - 1].MeasuredAt <= merge)
            {
                continue;
            }

            AnalysisSample[] part = ordered[start..i];
            DateTimeOffset from = part[0].MeasuredAt;
            DateTimeOffset to = part[^1].MeasuredAt;
            yield return new Segment(station, method, from, to, (to - from).TotalSeconds + AnalysisParameters.SampleSeconds,
                part.Length, channel, detail(part));
            start = i;
        }
    }
}

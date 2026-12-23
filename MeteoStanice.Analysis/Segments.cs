namespace MeteoStanice.Analysis;

public enum DetectionMethod
{
    Range,          // D1
    Hampel,         // D2
    CrossStation,   // D3
    Flatline,       // D4
    IsolationForest, // D6
    Gap,            // D7 vypadek
    LateDelivery,   // D7 pozdni doruceni
    Undervoltage,   // useky podpeti z napeti clanku (reference, ne detektor)
    SensorError,    // useky s chybou cteni senzoru (stav SHT40, BMP280, SPS30)
    BatteryPower,   // useky behu na baterii (PowerSource = BAT)
    ParticleOrder,  // poruseni PM1 <= PM2,5 <= PM4 <= PM10
}

/// <summary>Souvisly oznaceny usek jedne stanice (Python: radek tabulky segmentu).</summary>
public sealed record Segment(
    string Station,
    DetectionMethod Method,
    DateTimeOffset From,
    DateTimeOffset To,
    double DurationSeconds,
    double MaxValue,
    string Channel = "pm25",
    string? Detail = null);

/// <summary>Kategorie epizody (Python: detekce.segmenty.episodes).</summary>
public enum EpisodeKind
{
    /// <summary>Prekryv s dolozenou technickou anomalii (podpeti nebo anotace poruchy senzoru).</summary>
    TechnicalDocumented,

    /// <summary>Priznaky u alespon dvou stanic soucasne: skutecna zmena ovzdusi.</summary>
    CommonEvent,

    /// <summary>Jen jedna stanice a hodnota mimo rozsah senzoru.</summary>
    TechnicalOutOfRange,

    /// <summary>Jen jedna stanice: lokalni zdroj nebo technicka anomalie, k overeni.</summary>
    SingleStation,
}

public sealed record Episode(
    DateTimeOffset From,
    DateTimeOffset To,
    IReadOnlyList<string> Stations,
    IReadOnlyList<DetectionMethod> Methods,
    double MaxPm25,
    EpisodeKind Kind,
    IReadOnlyList<Segment> Parts,
    string Channel = "pm25");

/// <summary>Referencni (dolozena) technicka anomalie: usek podpeti nebo anotace poruchy senzoru.</summary>
public sealed record DocumentedAnomaly(string Station, DateTimeOffset From, DateTimeOffset To, string Description,
    IReadOnlyCollection<string>? AffectedChannels = null)
{
    public bool Affects(string channel) => AffectedChannels is not { Count: > 0 }
        || AffectedChannels.Contains(channel, StringComparer.OrdinalIgnoreCase);
}

public static class SegmentBuilder
{
    /// <summary>Oznacene vzorky oddelene nejvyse 60 s tvori jeden segment (Python: detekce.segmenty.segments).</summary>
    public static List<Segment> FromFlags(SampleGrid grid, int stationIndex, bool[] flags, DetectionMethod method)
        => FromFlags(grid, stationIndex, flags, method, Channels.Pm25);

    public static List<Segment> FromFlags(SampleGrid grid, int stationIndex, bool[] flags, DetectionMethod method, ChannelDefinition channel)
    {
        var result = new List<Segment>();
        string station = grid.Stations[stationIndex];
        double[] values = grid.Of(channel)[stationIndex];
        long mergeTicks = TimeSpan.FromSeconds(AnalysisParameters.SegmentMergeSeconds).Ticks;
        int start = -1;
        int prev = -1;
        for (int i = 0; i < flags.Length; i++)
        {
            if (!flags[i] || !grid.InPeriod(grid.TimeAt(i)))
            {
                continue;
            }

            if (start < 0)
            {
                start = prev = i;
                continue;
            }

            if (grid.TimeAt(i).UtcTicks - grid.TimeAt(prev).UtcTicks <= mergeTicks)
            {
                prev = i;
                continue;
            }

            result.Add(Make(grid, station, method, values, start, prev, channel.Code));
            start = prev = i;
        }

        if (start >= 0)
        {
            result.Add(Make(grid, station, method, values, start, prev, channel.Code));
        }

        return result;
    }

    private static Segment Make(SampleGrid grid, string station, DetectionMethod method, double[] values, int start, int end, string channel)
    {
        double max = double.NaN;
        for (int i = start; i <= end; i++)
        {
            if (!double.IsNaN(values[i]) && (double.IsNaN(max) || values[i] > max))
            {
                max = values[i];
            }
        }

        DateTimeOffset from = grid.TimeAt(start);
        DateTimeOffset to = grid.TimeAt(end);
        return new Segment(station, method, from, to, (to - from).TotalSeconds + AnalysisParameters.SampleSeconds, max, channel);
    }

    /// <summary>
    /// Slouci segmenty D1-D4 vsech stanic, ktere se prekryvaji s toleranci 5 min, do epizod a klasifikuje je
    /// (Python: detekce.segmenty.episodes). Jednovzorkove segmenty jen Hampelova filtru do epizod nevstupuji.
    /// </summary>
    public static List<Episode> Episodes(IEnumerable<Segment> segments, IReadOnlyList<DocumentedAnomaly> documented,
        CancellationToken ct = default)
    {
        // Epizody se tvori zvlast pro kazdou velicinu (PM2,5 beze zmeny proti diplomove praci).
        var result = new List<Episode>();
        foreach (IGrouping<string, Segment> channelGroup in segments
                     .Where(s => s.Method is DetectionMethod.Range or DetectionMethod.Hampel or DetectionMethod.CrossStation or DetectionMethod.Flatline)
                     .Where(s => !(s.Method == DetectionMethod.Hampel && s.DurationSeconds <= AnalysisParameters.SampleSeconds))
                     .GroupBy(s => s.Channel)
                     .OrderBy(g => g.Key, StringComparer.Ordinal))
        {
            result.AddRange(ChannelEpisodes(channelGroup.Key, channelGroup.OrderBy(s => s.From).ToList(), documented, ct));
        }

        return result;
    }

    private static List<Episode> ChannelEpisodes(string channel, List<Segment> parts, IReadOnlyList<DocumentedAnomaly> documented,
        CancellationToken ct)
    {
        var tolerance = TimeSpan.FromSeconds(AnalysisParameters.EpisodeGapSeconds);
        var groups = new List<List<Segment>>();
        List<Segment>? current = null;
        DateTimeOffset currentEnd = default;
        foreach (Segment s in parts)
        {
            if (current is not null && s.From <= currentEnd + tolerance)
            {
                current.Add(s);
                if (s.To > currentEnd)
                {
                    currentEnd = s.To;
                }

                continue;
            }

            current = new List<Segment> { s };
            currentEnd = s.To;
            groups.Add(current);
        }

        var result = new List<Episode>();
        foreach (List<Segment> g in groups)
        {
            ct.ThrowIfCancellationRequested();
            DateTimeOffset from = g.Min(s => s.From);
            DateTimeOffset to = g.Max(s => s.To);
            var stations = g.Select(s => s.Station).Distinct().OrderBy(s => s, StringComparer.Ordinal).ToList();
            var methods = g.Select(s => s.Method).Distinct().OrderBy(m => m).ToList();
            double max = g.Select(s => s.MaxValue).Where(v => !double.IsNaN(v)).DefaultIfEmpty(double.NaN).Max();

            bool isDocumented = documented.Any(d => d.From <= to && d.To >= from && stations.Contains(d.Station) && d.Affects(channel));
            EpisodeKind kind = isDocumented ? EpisodeKind.TechnicalDocumented
                : stations.Count >= 2 ? EpisodeKind.CommonEvent
                : methods.Contains(DetectionMethod.Range) ? EpisodeKind.TechnicalOutOfRange
                : EpisodeKind.SingleStation;
            result.Add(new Episode(from, to, stations, methods, max, kind, g, channel));
        }

        return result;
    }
}

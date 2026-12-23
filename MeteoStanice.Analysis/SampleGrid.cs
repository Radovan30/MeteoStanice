namespace MeteoStanice.Analysis;

/// <summary>
/// Pravidelna desetisekundova mrizka vsech velicin a stanic (Python: detekce.data.grid(samples, "Pm25")).
/// Mrizka zacina prvnim a konci poslednim nactenym vzorkem; chybejici nebo neplatny vzorek = NaN.
/// Platne jsou jen hodnoty pri stavu prislusneho senzoru OK, None nebo prazdnem; vice vzorku v tomtez case se prumeruje.
/// </summary>
public sealed class SampleGrid
{
    private static readonly long StepTicks = TimeSpan.FromSeconds(AnalysisParameters.SampleSeconds).Ticks;

    private SampleGrid(DateTimeOffset start, int length, string[] stations, IReadOnlyDictionary<string, double[][]> values,
        IReadOnlyDictionary<string, AnalysisSample[]> samplesByStation)
    {
        Start = start;
        Length = length;
        Stations = stations;
        Values = values;
        SamplesByStation = samplesByStation;
    }

    public DateTimeOffset Start { get; }

    public int Length { get; }

    /// <summary>Kody stanic serazene ordinalne (jako sorted() v Pythonu).</summary>
    public string[] Stations { get; }

    // Centrované detektory potřebují kontext, hlášené příznaky a počty jen vzorky z [od, do).
    internal DateTimeOffset PeriodFrom { get; private init; } = DateTimeOffset.MinValue;
    internal DateTimeOffset PeriodTo { get; private init; } = DateTimeOffset.MaxValue;
    internal bool InPeriod(DateTimeOffset time) => time >= PeriodFrom && time < PeriodTo;

    /// <summary>Hodnoty podle kodu veliciny (<see cref="Channels.All"/>): [stanice][index mrizky].</summary>
    public IReadOnlyDictionary<string, double[][]> Values { get; }

    public double[][] Pm25 => Values[Channels.Pm25.Code];

    public double[][] Of(ChannelDefinition channel) => Values[channel.Code];

    /// <summary>Vsechny vzorky stanice serazene podle casu mereni (i neplatne PM; pro D6, D7 a podpeti).</summary>
    public IReadOnlyDictionary<string, AnalysisSample[]> SamplesByStation { get; }

    public DateTimeOffset TimeAt(int index) => Start.AddTicks(index * StepTicks);

    public DateTimeOffset End => TimeAt(Length - 1);

    public static SampleGrid Build(IReadOnlyCollection<AnalysisSample> samples, CancellationToken ct = default)
        => Build(samples, DateTimeOffset.MinValue, DateTimeOffset.MaxValue, ct);

    internal static SampleGrid Build(IReadOnlyCollection<AnalysisSample> samples, DateTimeOffset from, DateTimeOffset to, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        if (samples.Count == 0)
        {
            throw new ArgumentException("Pro vyhodnoceni nejsou k dispozici zadne vzorky.", nameof(samples));
        }

        string[] stations = samples.Select(s => s.StationCode).Distinct().OrderBy(s => s, StringComparer.Ordinal).ToArray();
        DateTimeOffset start = samples.Min(s => s.MeasuredAt).ToUniversalTime();
        DateTimeOffset end = samples.Max(s => s.MeasuredAt).ToUniversalTime();
        int length = checked((int)((end.UtcTicks - start.UtcTicks) / StepTicks) + 1);

        var values = new Dictionary<string, double[][]>();
        foreach (ChannelDefinition channel in Channels.All)
        {
            values[channel.Code] = Fill(samples, channel, stations, start, length, ct);
        }

        var byStation = samples
            .GroupBy(s => s.StationCode)
            .ToDictionary(g => g.Key, g => g.OrderBy(s => s.MeasuredAt).ToArray());

        return new SampleGrid(start, length, stations, values, byStation) { PeriodFrom = from, PeriodTo = to };
    }

    private static double[][] Fill(IReadOnlyCollection<AnalysisSample> samples, ChannelDefinition channel, string[] stations,
        DateTimeOffset start, int length, CancellationToken ct)
    {
        var sums = stations.ToDictionary(s => s, _ => new double[length]);
        var counts = stations.ToDictionary(s => s, _ => new int[length]);
        foreach (AnalysisSample s in samples)
        {
            ct.ThrowIfCancellationRequested();
            if (channel.Value(s) is not double value || double.IsNaN(value)
                || !AnalysisParameters.ValidSensorStatus.Contains(channel.SensorStatus(s)))
            {
                continue;
            }

            long offset = s.MeasuredAt.UtcTicks - start.UtcTicks;
            if (offset % StepTicks != 0)
            {
                continue; // cas mimo mrizku (pandas reindex jej take vypusti)
            }

            int index = (int)(offset / StepTicks);
            sums[s.StationCode][index] += value;
            counts[s.StationCode][index]++;
        }

        var result = new double[stations.Length][];
        for (int k = 0; k < stations.Length; k++)
        {
            double[] sum = sums[stations[k]];
            int[] count = counts[stations[k]];
            var series = new double[length];
            for (int i = 0; i < length; i++)
            {
                series[i] = count[i] > 0 ? sum[i] / count[i] : double.NaN;
            }

            result[k] = series;
        }

        return result;
    }

    /// <summary>Index minutoveho kose (zarovnani na celou minutu UTC) pro index mrizky.</summary>
    public long MinuteTicksAt(int index) => FloorTicks(TimeAt(index).UtcTicks, TimeSpan.TicksPerMinute);

    public static long FloorTicks(long ticks, long step) => ticks - (((ticks % step) + step) % step);
}

using System.Globalization;
using Xunit;
using Xunit.Abstractions;

namespace MeteoStanice.Analysis.Tests;

/// <summary>
/// Shoda vypoctu v C# s analytickymi skripty v Pythonu (analysis/detekce, vysledky_20261220_revize).
/// Testy nad surovymi daty potrebuji promennou prostredi METEO_TEST_DATA se slozkou exportu
/// (napr. ...\Databaze_csv\data_20.12.2026); bez ni je xUnit oznaci jako preskocene.
/// </summary>
public sealed class PythonParityTests(ITestOutputHelper output)
{
    private static readonly DateTimeOffset DataFrom = new(2026, 11, 18, 19, 40, 0, TimeSpan.Zero);
    private static readonly Lazy<DetectionRun> Run = new(RunOnExport);

    private static string ModelFolder => Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1");

    [Fact]
    public void OnnxScoresMatchPython()
    {
        using IsolationForestModel model = IsolationForestModel.Load(ModelFolder);
        List<(FeatureRow Row, double Score, bool Anomaly)> reference = ReadReference();
        IReadOnlyList<IntervalScore> scores = model.Score(reference.Select(r => r.Row).ToList());

        double maxDiff = 0;
        int mismatches = 0;
        for (int i = 0; i < reference.Count; i++)
        {
            maxDiff = Math.Max(maxDiff, Math.Abs(scores[i].Score - reference[i].Score));
            if (scores[i].IsAnomaly != reference[i].Anomaly)
            {
                mismatches++;
            }
        }

        output.WriteLine($"intervalu {reference.Count}, max |rozdil skore| {maxDiff:E2}, neshod {mismatches}, anomalii {scores.Count(s => s.IsAnomaly)}");
        Assert.True(maxDiff < 1e-5, $"max rozdil skore {maxDiff}");
        Assert.Equal(0, mismatches);
        Assert.Equal(82, scores.Count(s => s.IsAnomaly));
    }

    [ExportFact]
    public void FeaturesMatchPython()
    {
        DetectionRun run = Run.Value;

        var reference = ReadReference().ToDictionary(r => (r.Row.Station, r.Row.IntervalStart));
        Assert.Equal(reference.Count, run.Features.Count);
        double maxRel = 0;
        foreach (FeatureRow row in run.Features)
        {
            Assert.True(reference.TryGetValue((row.Station, row.IntervalStart), out var r), $"interval {row.Station} {row.IntervalStart:O} chybi v Pythonu");
            for (int j = 0; j < row.Values.Length; j++)
            {
                double diff = Math.Abs(row.Values[j] - r.Row.Values[j]) / Math.Max(1.0, Math.Abs(r.Row.Values[j]));
                maxRel = Math.Max(maxRel, diff);
            }
        }

        output.WriteLine($"intervalu {run.Features.Count}, max relativni rozdil priznaku {maxRel:E2}");
        Assert.True(maxRel < 1e-5, $"max relativni rozdil {maxRel}");
    }

    [ExportTheory]
    [InlineData(DetectionMethod.Range, 5, 3, 5)]
    [InlineData(DetectionMethod.Hampel, 154, 145, 178)]
    [InlineData(DetectionMethod.CrossStation, 34, 48, 49)]
    [InlineData(DetectionMethod.Flatline, 0, 0, 0)]
    [InlineData(DetectionMethod.Gap, 5, 3, 5)]
    [InlineData(DetectionMethod.LateDelivery, 0, 7, 0)]
    public void SegmentCountsMatchThesis(DetectionMethod method, int s001, int s002, int s003)
    {
        DetectionRun run = Run.Value;

        // PM2,5 (diplomova prace) a udalosti cele stanice (D7); ostatni veliciny testuje AllChannelsMatchPython
        int Count(string station) => run.Segments.Count(s => s.Method == method && s.Station == station && s.Channel is "pm25" or "");
        output.WriteLine($"{method}: {Count("meteostanice-001")} / {Count("meteostanice-002")} / {Count("meteostanice-003")}");
        Assert.Equal(s001, Count("meteostanice-001"));
        Assert.Equal(s002, Count("meteostanice-002"));
        Assert.Equal(s003, Count("meteostanice-003"));
    }

    [ExportFact]
    public void EpisodesAndUndervoltageMatchPython()
    {
        DetectionRun run = Run.Value;

        var episodes = run.Episodes.Where(e => e.Channel == "pm25").ToList();
        output.WriteLine($"useku podpeti {run.Undervoltage.Count}, epizod PM2,5 {episodes.Count}: " +
                         string.Join(", ", episodes.GroupBy(e => e.Kind).Select(g => $"{g.Key} {g.Count()}")));
        Assert.Equal(12, run.Undervoltage.Count);
        Assert.Equal(145, episodes.Count);
        Assert.Equal(85, episodes.Count(e => e.Kind == EpisodeKind.CommonEvent));
        Assert.Equal(55, episodes.Count(e => e.Kind == EpisodeKind.SingleStation));
        Assert.Equal(5, episodes.Count(e => e.Kind == EpisodeKind.TechnicalDocumented));
    }

    /// <summary>
    /// D1-D4 pro vsechny veliciny proti analysis/ukazka_web/parametry_velicin.py
    /// (vysledky_20261223_veliciny/pocty_segmentu.csv; jen webova ukazka, ne diplomova prace).
    /// </summary>
    [ExportTheory]
    [InlineData("pm1", DetectionMethod.Range, 4, 2, 5)]
    [InlineData("pm1", DetectionMethod.Hampel, 145, 143, 173)]
    [InlineData("pm1", DetectionMethod.CrossStation, 36, 40, 47)]
    [InlineData("pm4", DetectionMethod.Range, 5, 3, 5)]
    [InlineData("pm4", DetectionMethod.Hampel, 154, 149, 180)]
    [InlineData("pm4", DetectionMethod.CrossStation, 31, 50, 49)]
    [InlineData("pm10", DetectionMethod.Range, 5, 3, 5)]
    [InlineData("pm10", DetectionMethod.Hampel, 156, 148, 182)]
    [InlineData("pm10", DetectionMethod.CrossStation, 32, 48, 49)]
    [InlineData("temperature", DetectionMethod.Range, 0, 0, 0)]
    [InlineData("temperature", DetectionMethod.Hampel, 19, 28, 46)]
    [InlineData("temperature", DetectionMethod.CrossStation, 3, 1, 1)]
    [InlineData("humidity", DetectionMethod.Range, 0, 0, 0)]
    [InlineData("humidity", DetectionMethod.Hampel, 173, 65, 91)]
    [InlineData("humidity", DetectionMethod.CrossStation, 2, 1, 5)]
    [InlineData("pressure", DetectionMethod.Range, 0, 0, 0)]
    [InlineData("pressure", DetectionMethod.Hampel, 50, 39, 49)]
    [InlineData("pressure", DetectionMethod.CrossStation, 0, 0, 0)]
    [InlineData("pm1", DetectionMethod.Flatline, 0, 0, 0)]
    [InlineData("pm4", DetectionMethod.Flatline, 0, 0, 0)]
    [InlineData("pm10", DetectionMethod.Flatline, 0, 0, 0)]
    [InlineData("temperature", DetectionMethod.Flatline, 0, 0, 0)]
    [InlineData("humidity", DetectionMethod.Flatline, 0, 0, 0)]
    [InlineData("pressure", DetectionMethod.Flatline, 0, 0, 0)]
    public void AllChannelsMatchPython(string channel, DetectionMethod method, int s001, int s002, int s003)
    {
        DetectionRun run = Run.Value;

        int Count(string station) => run.Segments.Count(s => s.Method == method && s.Station == station && s.Channel == channel);
        output.WriteLine($"{channel} {method}: {Count("meteostanice-001")} / {Count("meteostanice-002")} / {Count("meteostanice-003")}");
        Assert.Equal(s001, Count("meteostanice-001"));
        Assert.Equal(s002, Count("meteostanice-002"));
        Assert.Equal(s003, Count("meteostanice-003"));
    }

    /// <summary>Chyby cteni senzoru a beh na baterii (mezery do 5 min sloucene), poradi frakci PM.</summary>
    [ExportFact]
    public void StationChecksMatchPython()
    {
        DetectionRun run = Run.Value;

        foreach (string sensor in new[] { "sht40", "bmp280", "sps30" })
        {
            var errors = run.Segments.Where(s => s.Method == DetectionMethod.SensorError && s.Channel == sensor).ToList();
            output.WriteLine($"{sensor}: {errors.Count} useku, vzorku {errors.Sum(s => s.MaxValue)}");
            Assert.Single(errors);
            Assert.Equal("meteostanice-001", errors[0].Station);
        }

        Assert.Equal(4400, run.Segments.Single(s => s.Method == DetectionMethod.SensorError && s.Channel == "sht40").MaxValue);
        Assert.Equal(4407, run.Segments.Single(s => s.Method == DetectionMethod.SensorError && s.Channel == "bmp280").MaxValue);
        Assert.Equal(4406, run.Segments.Single(s => s.Method == DetectionMethod.SensorError && s.Channel == "sps30").MaxValue);

        int Battery(string station) => run.Segments.Count(s => s.Method == DetectionMethod.BatteryPower && s.Station == station);
        Assert.Equal(2, Battery("meteostanice-001"));
        Assert.Equal(1, Battery("meteostanice-002"));
        Assert.Equal(1, Battery("meteostanice-003"));
        Assert.DoesNotContain(run.Segments, s => s.Method == DetectionMethod.ParticleOrder);
    }

    // python -m detekce.d5_cusum <export> <out> --from 2026-11-19T00:00:00 --to 2026-12-20T00:00:00
    [ExportFact]
    public void CusumMatchesPythonFor31Days()
    {
        var from = new DateTimeOffset(2026, 11, 19, 0, 0, 0, TimeSpan.Zero);
        var samples = ExportReader.ReadSamples(Environment.GetEnvironmentVariable("METEO_TEST_DATA")!, from);
        samples.RemoveAll(s => s.MeasuredAt >= from.AddDays(31));
        var grid = SampleGrid.Build(samples);
        var d5 = CusumDetector.Evaluate(grid);
        Assert.Equal(3, d5.Stations.Count);
        Assert.Equal([311, 348, 334], d5.Stations.Select(s => s.AlarmHours));
        Assert.Equal([3, 3, 5], d5.Stations.Select(s => s.AlarmStarts));
        Assert.All(d5.Stations, s => Assert.Equal(358, s.ValidHours));
        double[] scales = [0.016998701990088343, 0.03263063366427424, 0.019302390174745523];
        for (int i = 0; i < 3; i++)
            Assert.Equal(scales[i], d5.Stations[i].Scale, 10);

        if (Environment.GetEnvironmentVariable("METEO_D5_CSV") is not { Length: > 0 } file) return;
        var rows = File.ReadLines(file).Skip(1).Select(line => line.Split(','))
            .ToDictionary(c => ExportReader.Time(c[0]));
        for (int i = 0; i < 3; i++)
        {
            Assert.Equal(372, d5.Stations[i].Hours.Count);
            foreach (var hour in d5.Stations[i].Hours)
            {
                var row = rows[hour.Start];
                Assert.Equal(bool.Parse(row[3 * i + 3]), hour.Alarm);
                Assert.InRange(Math.Abs(double.Parse(row[3 * i + 1], CultureInfo.InvariantCulture) - hour.Plus), 0, 0.000501);
                Assert.InRange(Math.Abs(double.Parse(row[3 * i + 2], CultureInfo.InvariantCulture) - hour.Minus), 0, 0.000501);
            }
        }
    }

    private static DetectionRun RunOnExport()
    {
        string folder = Environment.GetEnvironmentVariable("METEO_TEST_DATA")!;
        List<AnalysisSample> samples = ExportReader.ReadSamples(folder, DataFrom);
        using var model = IsolationForestModel.Load(ModelFolder);
        return new PeriodAnalyzer(model).Detect(samples, []);
    }

    private static string? SkipReason => string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("METEO_TEST_DATA"))
        ? "Pro test nad exportem nastavte METEO_TEST_DATA na složku s CSV."
        : null;

    private sealed class ExportFactAttribute : FactAttribute
    {
        public ExportFactAttribute() => Skip = SkipReason;
    }

    private sealed class ExportTheoryAttribute : TheoryAttribute
    {
        public ExportTheoryAttribute() => Skip = SkipReason;
    }

    private static List<(FeatureRow Row, double Score, bool Anomaly)> ReadReference()
    {
        string path = Path.Combine(AppContext.BaseDirectory, "TestData", "referencni_priznaky_skore.csv");
        var rows = new List<(FeatureRow, double, bool)>();
        foreach (string line in File.ReadLines(path).Skip(1))
        {
            string[] c = line.Split(',');
            float[] values = c[2..8].Select(v => (float)double.Parse(v, CultureInfo.InvariantCulture)).ToArray();
            var start = DateTimeOffset.Parse(c[1], CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal).ToUniversalTime();
            rows.Add((new FeatureRow(c[0], start, values), double.Parse(c[8], CultureInfo.InvariantCulture), c[9] == "True"));
        }

        return rows;
    }
}

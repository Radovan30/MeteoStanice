using MeteoStanice.Contracts.Analysis;
using Xunit;

namespace MeteoStanice.Analysis.Tests;

public sealed class PeriodAnalysisTests : IClassFixture<PeriodAnalysisTests.ModelFixture>
{
    public sealed class ModelFixture : IDisposable
    {
        private readonly IsolationForestModel model = IsolationForestModel.Load(
            Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));

        public PeriodAnalyzer Analyzer => new(model);

        public void Dispose() => model.Dispose();
    }

    private readonly PeriodAnalyzer analyzer;
    private static readonly DateTimeOffset Start = DateTimeOffset.UnixEpoch;

    public PeriodAnalysisTests(ModelFixture fixture) => analyzer = fixture.Analyzer;

    private static AnalysisSample Sample(int index, string station = "A")
    {
        DateTimeOffset time = Start.AddSeconds(index * 10);
        return new AnalysisSample(station, time, time, 5, 10, 0.5, 50, 4, "OK", 11, 12, 20, 1000, "OK", "OK", "USB");
    }

    [Fact]
    public void ContextDoesNotInflateCountsOrEventExtremes()
    {
        var samples = Enumerable.Range(-6, 18).Select(i => Sample(i) with
        {
            Pm1 = 20, Sht40Status = "Error", PowerSource = "BAT",
            BatteryVoltage = i is >= 0 and < 6 ? 3.8 : 3.4
        }).ToArray();

        var result = analyzer.Analyze(samples, [], Start, Start.AddMinutes(1));
        var station = Assert.Single(result.Stations);
        Assert.Equal(6, station.ReceivedSamples);
        Assert.Equal(6, station.ParticleOrderViolations);
        Assert.Equal(6, station.Sht40ErrorSamples);
        Assert.Equal(6d, Assert.Single(result.Events, e => e.Kind == "particle_order").MaxValue);
        Assert.Equal(6d, Assert.Single(result.Events, e => e.Kind == "sensor_error").MaxValue);
        Assert.Equal(3.8, Assert.Single(result.Events, e => e.Kind == "battery_power").MaxValue);
        Assert.All(result.Events, e =>
        {
            Assert.Equal(Start, e.From);
            Assert.Equal(Start.AddSeconds(50), e.To);
        });
    }

    [Fact]
    public void GapUsesSurroundingSamplesButCountsOnlyTheRequestedMinute()
    {
        var result = analyzer.Analyze([Sample(-20), Sample(20)], [], Start, Start.AddMinutes(1));
        var station = Assert.Single(result.Stations);
        Assert.Equal(1, station.GapCount);
        Assert.Equal(1d, station.GapMinutes);
        Assert.Equal(0, station.ReceivedSamples);
        var gap = Assert.Single(result.Events, e => e.Kind == "gap");
        Assert.Equal(Start, gap.From);
        Assert.Equal(Start.AddMinutes(1), gap.To);
    }

    [Fact]
    public void UndervoltageOnlyExplainsParticleReadingsAndAnnotationsRespectChannels()
    {
        var sample = Sample(0) with { Pm25 = 1101, TemperatureCelsius = 80, HumidityPercent = 120, BatteryVoltage = 3 };
        var annotation = new DocumentedAnomaly("A", Start, Start.AddMinutes(1), "SHT40", ["temperature"]);
        var result = analyzer.Analyze([sample], [annotation], Start, Start.AddMinutes(1));
        Assert.Equal("undervoltage", Assert.Single(result.Events, e => e.Channel == "pm25").Kind);
        Assert.Equal("documented", Assert.Single(result.Events, e => e.Channel == "temperature").Kind);
        Assert.Equal("out_of_range", Assert.Single(result.Events, e => e.Channel == "humidity").Kind);
        Assert.True((annotation with { AffectedChannels = [] }).Affects("humidity"));
    }

    [Theory]
    [InlineData(1)]
    [InlineData(2)]
    public void TooFewStationsDisableComparisonAndModel(int count)
    {
        var samples = Enumerable.Range(0, 360).SelectMany(i => new[] { "A", "B" }.Take(count)
            .Select(station => Sample(i, station))).ToList();
        samples.Add(Sample(-1, "C"));
        var result = analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: ModelModes.Forest);
        Assert.Empty(result.Scores);
        Assert.All(result.Stations.SelectMany(s => s.Channels), c => Assert.False(c.CrossStationAvailable));
        Assert.Contains(result.Events, e => e.Methods.Contains("D4"));
        Assert.Contains(result.Notes, n => n.Contains("D3") && n.Contains("D6"));
    }

    [Fact]
    public void MissingParticleReadingsDisableOnlyTheAffectedComparisons()
    {
        var samples = Enumerable.Range(0, 360).SelectMany(i => new[] { "A", "B", "C" }.Select(station =>
            Sample(i, station) with { Sps30Status = station == "C" ? "Error" : "OK" })).ToArray();
        var result = analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: ModelModes.Forest);
        Assert.Empty(result.Scores);
        Assert.All(result.Stations.SelectMany(s => s.Channels), c =>
            Assert.Equal(!Channels.Get(c.Channel).IsParticle, c.CrossStationAvailable));
    }

    [Fact]
    public void ModelUsesOnlyTenMinuteIntervalsInsideTheSelection()
    {
        var samples = Enumerable.Range(0, 360).SelectMany(i => new[] { "A", "B", "C" }
            .Select(station => Sample(i, station))).ToArray();
        var result = analyzer.Analyze(samples, [], Start.AddMinutes(5), Start.AddMinutes(25), mode: ModelModes.Forest);
        Assert.Equal(3, result.Scores.Count);
        Assert.All(result.Scores, score => Assert.Equal(Start.AddMinutes(10), score.IntervalStart));
    }

    [Fact]
    public void StandaloneModelEventsBelongOnlyToPm25()
    {
        var samples = Enumerable.Range(-60, 480).SelectMany(i => new[] { "A", "B", "C" }.Select(station =>
            Sample(i, station) with
            {
                Pm25 = 920 + i % 3, Pm1 = 2 + i % 2, Pm4 = 940 + i % 3, Pm10 = 950 + i % 3,
                TypicalParticleSize = 5, HumidityPercent = 97 + i % 2, TemperatureCelsius = 9 + i % 2,
                PressureHpa = 990 + i % 2
            })).ToArray();
        var result = analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: ModelModes.Forest);
        Assert.Equal(18, result.Scores.Count);
        var events = result.Events.Where(e => e.Kind == "unusual_interval").ToList();
        Assert.NotEmpty(events);
        Assert.All(events, e =>
        {
            Assert.Equal("pm25", e.Channel);
            Assert.True(e.From >= result.From && e.To <= result.To);
        });
    }

    [Fact]
    public void SevenChannelsMatchPythonOnSyntheticHour()
    {
        // Referenční úseky z ukazka_web.parametry_velicin + detekce.segmenty (indexy po 10 s).
        var samples = Enumerable.Range(0, 360).SelectMany(i => new[] { "A", "B", "C" }.Select(station =>
        {
            int k = station == "A" && i is >= 252 and < 288 ? 0 : i % 3;
            bool spike = station == "A" && i is 96 or 97 or (>= 180 and < 192);
            bool invalid = station == "A" && i == 330;
            string status = invalid ? "Error" : "OK";
            double Value(double baseline, double jump) =>
                station == "A" && i is 42 or 330 ? 1100 : baseline + (spike ? jump : 0);
            return Sample(i, station) with
            {
                Pm1 = Value(10 + k, 40), Pm25 = Value(15 + k, 40), Pm4 = Value(20 + k, 40), Pm10 = Value(25 + k, 40),
                TemperatureCelsius = Value(18 + k * .01, 4), HumidityPercent = Value(56 + k * .1, 10),
                PressureHpa = Value(1000 + k * .01, 2), Sps30Status = status, Sht40Status = status, Bmp280Status = status
            };
        })).ToArray();
        var run = analyzer.Detect(samples, []);
        Assert.Equal(7, run.ComparedChannels.Count);
        foreach (var channel in Channels.All)
        {
            var actual = run.Segments.Where(s => s.Channel == channel.Code).ToList();
            Assert.All(actual, s => Assert.Equal("A", s.Station));
            (int, int)[] Intervals(DetectionMethod method) => actual.Where(s => s.Method == method)
                .Select(s => ((int)(s.From - Start).TotalSeconds / 10, (int)(s.To - Start).TotalSeconds / 10)).ToArray();
            Assert.Equal(channel.Code == "pressure" ? Array.Empty<(int, int)>() : [(42, 42)], Intervals(DetectionMethod.Range));
            Assert.Equal(new[] { (42, 42), (96, 97), (180, 191) }, Intervals(DetectionMethod.Hampel));
            Assert.Equal(new[] { (180, 191) }, Intervals(DetectionMethod.CrossStation));
            Assert.Equal(new[] { (252, 288) }, Intervals(DetectionMethod.Flatline));
        }
    }
}

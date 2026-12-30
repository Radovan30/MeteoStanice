using System.Text.Json;
using MeteoStanice.Contracts.Analysis;
using Xunit;

namespace MeteoStanice.Analysis.Tests;

public sealed class CusumTests
{
    private static readonly DateTimeOffset Start = DateTimeOffset.UnixEpoch.AddMinutes(15);
    private static AnalysisSample Sample(string station, DateTimeOffset t, double? value) =>
        new(station, t, t, 5, value, 0.5, 50, 4, "OK");

    // První čtyři hodiny bez rozdílu, poté posun stanice A a hodinová mezera.
    private static AnalysisSample[] Data() =>
        (from h in Enumerable.Range(0, 8)
         from station in new[] { "A", "B", "C" }
         select Sample(station, Start.AddHours(h), h == 6 ? null : station == "A" && h >= 4 ? 25 : 10)).ToArray();

    [Fact]
    public void StrictLimitsAndMissingHours()
    {
        var series = CusumDetector.Accumulate(Start, [5.5, 1, double.NaN, 1, -6, -1]);
        Assert.Equal([5d, 5.5, 5, 5.5, 0, 0], series.Select(x => x.Plus));
        Assert.Equal([0d, 0, 0, 0, -5.5, -6], series.Select(x => x.Minus));
        Assert.Equal([false, true, false, true, true, true], series.Select(x => x.Alarm));
        var gap = CusumDetector.Accumulate(Start, [5.5, 2, double.NaN, 1]);
        Assert.Equal(6, gap[2].Plus);
        Assert.False(gap[2].Valid);
        Assert.False(gap[2].Alarm);
        Assert.True(gap[3].Alarm);
    }

    [Theory]
    [InlineData(ModelModes.Tree)]
    [InlineData(ModelModes.Forest)]
    [InlineData(ModelModes.Hybrid)]
    public void PeriodAnalysisIncludesD5InEveryMode(string mode)
    {
        using var model = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var result = new PeriodAnalyzer(model).Analyze(Data(), [], Start, Start.AddHours(8), mode: mode);
        var d5 = JsonSerializer.Deserialize<AnalysisResultDto>(JsonSerializer.Serialize(result))!.Cusum!;
        Assert.Equal(3, d5.Stations.Count);
        var a = d5.Stations[0];
        Assert.Equal(4, a.TrainingHours);
        Assert.True(a.FallbackScale);
        Assert.Equal(3, a.ValidHours);
        Assert.Equal(3, a.AlarmHours);
        Assert.Equal(2, a.AlarmStarts);
        Assert.Equal(Start.AddMinutes(-15).AddHours(4), a.FirstAlarm);
        Assert.True(a.Hours[0].Plus > d5.Threshold);
        Assert.True(d5.Stations[1].Hours[0].Minus < -d5.Threshold);
        Assert.False(a.Hours[2].Alarm);
    }

    [Fact]
    public void LoadingMarginsCannotChangeTrainingOrAlarms()
    {
        var samples = Data();
        string Run(AnalysisSample[] data) => JsonSerializer.Serialize(CusumDetector.Evaluate(
            SampleGrid.Build(data, Start, Start.AddHours(8), default)));
        var expected = Run(samples);
        foreach (var t in new[] { Start.AddHours(-3), Start.AddSeconds(-10), Start.AddHours(8), Start.AddHours(10) })
        {
            Assert.Equal(expected, Run([.. samples, Sample("A", t, 987), Sample("B", t, 1),
                Sample("C", t, 1), Sample("outside", t, null)]));
        }
    }

    [Fact]
    public void NoComparisonOrShortTrainingDoesNotProduceCleanResult()
    {
        foreach (var data in new[] { Data().Where(s => s.StationCode != "A").ToArray(), Data()[..6],
                     Data().Select(s => s with { Sps30Status = "Error" }).ToArray() })
        {
            var d5 = CusumDetector.Evaluate(SampleGrid.Build(data));
            Assert.Empty(d5.Stations);
            Assert.NotNull(d5.Unavailable);
        }
    }

    [Fact]
    public void SharedConcentrationChangeLeavesRatiosStable()
    {
        var d5 = CusumDetector.Evaluate(SampleGrid.Build(Data().Select(s =>
            s with { Pm25 = s.MeasuredAt < Start.AddHours(4) ? 10 : 80 }).ToArray()));
        Assert.Equal(3, d5.Stations.Count);
        Assert.All(d5.Stations, s => { Assert.Equal(0, s.AlarmHours); Assert.Null(s.FirstAlarm); });
    }
}

using MeteoStanice.Contracts.Analysis;
using Xunit;

namespace MeteoStanice.Analysis.Tests;

public sealed class ModelModeTests
{
    private static readonly DateTimeOffset Start = DateTimeOffset.UnixEpoch;
    private static AnalysisSample[] Data(int stations = 3) =>
        (from k in Enumerable.Range(1, stations)
         from i in Enumerable.Range(0, 360)
         let t = Start.AddSeconds(10 * i)
         let pm = k == 2 && i == 270 ? 2200 : 20 + i % 2
         select new AnalysisSample("S" + k, t, t, 14, pm, 0.45, 60, 4, "OK")).ToArray();

    [Fact]
    public void DefaultAnalysisUsesDecisionTreeOnly()
    {
        using var forest = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var result = new PeriodAnalyzer(forest).Analyze(Data(), [], Start, Start.AddHours(1));
        Assert.Equal("tree", result.ModelMode);
        Assert.Equal("pm25_tree_v1", result.ModelVersion);
        Assert.Equal(18, result.TreeIntervals);
        Assert.Empty(result.Scores);
        Assert.Contains(result.ModelFindings, f => f.ProposedKind == "mimo_rozsah" && !f.ForestAlert);
    }

    [Fact]
    public void HybridKeepsBothSetsAndPreservesOriginalScores()
    {
        using var forest = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var analyzer = new PeriodAnalyzer(forest);
        var samples = Data();
        var original = analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: ModelModes.Forest);
        var both = analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: ModelModes.Hybrid);
        var tree = analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: ModelModes.Tree);
        Assert.Equal("iforest", original.ModelMode);
        Assert.Null(original.TreeVersion);
        Assert.Equal(18, original.Scores.Count);
        Assert.Equal(18, both.TreeIntervals);
        Assert.Equal(18, tree.TreeIntervals);
        Assert.Equal(original.Scores.Select(x => (x.Score, x.IsAnomaly)), both.Scores.Select(x => (x.Score, x.IsAnomaly)));
        Assert.Empty(tree.Scores);
        Assert.DoesNotContain(tree.Events, e => e.Methods.Contains("D6"));
        Assert.Contains(tree.ModelFindings, x => x.ProposedKind == "mimo_rozsah" && x.StationCode == "S2");
        Assert.All(tree.ModelFindings, x => Assert.False(x.ForestAlert));
        var expected = original.Scores.Where(x => x.IsAnomaly).Select(x => (x.StationCode, x.IntervalStart))
            .Union(tree.ModelFindings.Select(x => (x.StationCode, x.Start))).Order();
        Assert.Equal(expected, both.ModelFindings.Select(x => (x.StationCode, x.Start)).Order());
        Assert.Throws<ArgumentOutOfRangeException>(() => analyzer.Analyze(samples, [], Start, Start.AddHours(1), mode: "invalid"));
    }

    [Fact]
    public void InsufficientCoverageDoesNotInventClasses()
    {
        using var forest = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var analyzer = new PeriodAnalyzer(forest);
        var r = analyzer.Analyze(Data(2), [], Start, Start.AddHours(1), mode: ModelModes.Hybrid);
        Assert.Empty(r.ModelFindings);
        Assert.Equal(0, r.TreeIntervals);
        Assert.Contains(r.Notes, x => x.Contains("Strom nebylo možné"));
    }

    [Fact]
    public void FindingsExcludeContextOnBothSides()
    {
        using var forest = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var data = Data().Select(x => x.StationCode == "S2" && x.MeasuredAt.Minute % 10 == 5 && x.MeasuredAt.Second == 0
            ? x with { Pm25 = 2200 } : x).ToArray();
        var analyzer = new PeriodAnalyzer(forest);
        var all = analyzer.Analyze(data, [], Start, Start.AddHours(1), mode: ModelModes.Hybrid);
        var window = analyzer.Analyze(data, [], Start.AddMinutes(20), Start.AddMinutes(40), mode: ModelModes.Hybrid);
        Assert.Equal(6, all.ModelFindings.Count(x => x.StationCode == "S2"));
        Assert.Equal(6, window.TreeIntervals);
        Assert.Equal(new[] { 20, 30 }, window.ModelFindings.Where(x => x.StationCode == "S2").Select(x => x.Start.Minute).Order());
        Assert.All(window.ModelFindings, f => Assert.InRange(f.Start, window.From, window.To.AddMinutes(-10)));
    }

    [Fact]
    public void AdditionalInputsRespectIntervalEdges()
    {
        using var forest = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var r = new PeriodAnalyzer(forest).Analyze(Data(), [], Start.AddMinutes(1), Start.AddMinutes(59), mode: ModelModes.Tree);
        Assert.Equal(12, r.TreeIntervals);
        Assert.All(r.ModelFindings, f => Assert.True(f.Start >= r.From && f.Start.AddMinutes(10) <= r.To));
    }
}

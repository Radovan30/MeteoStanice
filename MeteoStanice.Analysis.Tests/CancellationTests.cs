using Xunit;

namespace MeteoStanice.Analysis.Tests;

public sealed class CancellationTests
{
    [Fact]
    public void CancelledAnalysisStopsBeforeBuildingGrid()
    {
        using var model = IsolationForestModel.Load(Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1"));
        var analyzer = new PeriodAnalyzer(model);
        var ct = new CancellationToken(canceled: true);
        var start = DateTimeOffset.UnixEpoch;

        var error = Assert.Throws<OperationCanceledException>(() => analyzer.Analyze([], [], start, start.AddHours(1), ct));
        Assert.Equal(ct, error.CancellationToken);
        Assert.Throws<OperationCanceledException>(() => model.Score([], ct));
        Assert.Single(model.Score([new FeatureRow("test", start, new float[FeatureBuilder.FeatureNames.Length])]));
    }

    [Fact]
    public void HampelForwardsCancellationToRollingMedian()
    {
        var ct = new CancellationToken(canceled: true);
        var error = Assert.Throws<OperationCanceledException>(() => Detectors.Hampel([1, 2, 3], ct: ct));
        Assert.Equal(ct, error.CancellationToken);
    }
}

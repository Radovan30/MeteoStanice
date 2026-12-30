using System.Globalization;
using MeteoStanice.Quality;
using Xunit;

namespace MeteoStanice.Analysis.Tests;

public class IntervalQualityTests
{
    private static readonly DateTimeOffset End = DateTimeOffset.UnixEpoch.AddHours(2);
    private static readonly Guid Station = Guid.NewGuid();
    private static IEnumerable<PmObservation> Series(int count, Func<int, double?> value) =>
        Enumerable.Range(1, count).Select(i => new PmObservation(Station, End.AddSeconds(-10 * i), value(i), "OK"));

    private static void NoWarnings(IEnumerable<QualityFlagCandidate> result) =>
        Assert.DoesNotContain(result, f => f.Severity == "Warning");

    [Fact]
    public void FlatlineRequiresThirtyContinuousValidValues()
    {
        NoWarnings(IntervalQuality.Evaluate(Station,End,Series(29,_ => 10)));
        Assert.Contains(IntervalQuality.Evaluate(Station,End,Series(30,_ => 10)), f => f.CheckCode == "SampleFlatline");
        NoWarnings(IntervalQuality.Evaluate(Station,End,Series(30,i => i == 4 ? null : 10)));
        NoWarnings(IntervalQuality.Evaluate(Station,End,Series(30,_ => 10).Skip(1)));
    }

    [Fact]
    public void SpikeNeedsHistoryAndCannotSeeTheNextInterval()
    {
        var series = Series(17,i => i == 1 ? 80 : 10);
        NoWarnings(IntervalQuality.Evaluate(Station,End,series.Take(16)));
        Assert.Contains(IntervalQuality.Evaluate(Station,End,series), f => f.CheckCode == "HampelOutlier");
        NoWarnings(IntervalQuality.Evaluate(Station,End,series.Skip(1).Append(new(Station,End,80,"OK"))));
        NoWarnings(IntervalQuality.Evaluate(Station,End,series.Skip(1).Append(series.First() with {Status="Timeout"})));
    }

    [Theory]
    [InlineData("clean")]
    [InlineData("faults")]
    public void AllWindowsAgreeWithPython(string file)
    {
        var folder = Path.Combine(AppContext.BaseDirectory, "pm25");
        Guid[] ids = [Guid.NewGuid(),Guid.NewGuid(),Guid.NewGuid()];
        var samples = File.ReadLines(Path.Combine(folder,file+".csv")).Skip(1).Select(line =>
        {
            var c = line.Split(',');
            return new PmObservation(ids[int.Parse(c[1])-1],DateTimeOffset.Parse(c[0],CultureInfo.InvariantCulture),
                double.Parse(c[2],CultureInfo.InvariantCulture),"OK");
        }).ToArray();
        var rows = File.ReadAllLines(Path.Combine(folder,file+"_expected.csv"));
        var header=rows.First().Split(',');
        Assert.Equal(54,rows.Length-1);
        foreach (var row in rows.Skip(1))
        {
            var c = row.Split(',');
            var expected = header.Skip(2).Take(4).Where((_,i)=>c[i+2]=="True").Order();
            var end = DateTimeOffset.Parse(c[0],CultureInfo.InvariantCulture).AddMinutes(10);
            var outcome = IntervalQuality.Evaluate(ids[int.Parse(c[1])-1],end,samples,ids);
            Assert.Equal(expected,outcome.Where(f=>f.Severity=="Warning").Select(f=>f.CheckCode).Order());
            var skipped = header.Skip(2).Take(4).Where((_,i)=>c[i+2]=="NA");
            Assert.Equal(string.Join(", ", skipped), outcome.SingleOrDefault(f=>f.CheckCode=="StatisticalCoverage")?.Message ?? "");
        }
    }
}

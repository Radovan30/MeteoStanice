using MeteoStanice.Quality;

if (args.Length != 1) throw new ArgumentException("Expected a directory with comparison.bin, cases.csv and intervals.csv");
var dir = args[0];
var codes = new[] { "HampelOutlier", "SampleFlatline", "ExcessiveNoise", "CrossStationDeviation" };
var stations = Enumerable.Range(0, 3).Select(_ => Guid.NewGuid()).ToArray();
var cases = File.ReadAllLines(Path.Combine(dir, "cases.csv"));
var expected = File.ReadAllLines(Path.Combine(dir, "intervals.csv"));
if (cases.Length != 241 || expected.Length != cases.Length)
    throw new InvalidDataException("Expected 240 complete cases");
using var input = new BinaryReader(File.OpenRead(Path.Combine(dir, "comparison.bin")));
using var output = new StreamWriter(Path.Combine(dir, "comparison.csv"));
output.WriteLine(expected[0]);
int windows = 0;
for (var row = 1; row < cases.Length; row++)
{
    int st = input.ReadInt32(), n = input.ReadInt32();
    var key = string.Join(",", cases[row].Split(',').Take(4));
    if (st is < 0 or >= 3 || n is < 420 or > 10000 || n % 60 != 0 ||
        !key.EndsWith($"-{st + 1:D3}") || !expected[row].StartsWith(key + ","))
        throw new InvalidDataException(key);
    // Each event has one hour of previous samples and complete ten-minute windows.
    // Only the order and seconds relative to the window boundary affect the checks.
    bool?[][] Evaluate()
    {
        var series = new PmObservation[n * 3];
        for (var i = 0; i < series.Length; i++)
            series[i] = new(stations[i % 3], DateTimeOffset.UnixEpoch.AddSeconds(10 * (i / 3)), input.ReadDouble(), "OK");
        var data = new List<bool?[]>();
        for (var end = 420; end <= n; end += 60)
        {
            var flags = IntervalQuality.Evaluate(stations[st], DateTimeOffset.UnixEpoch.AddSeconds(end * 10),
                series[((end - 420) * 3)..(end * 3)], stations);
            var skipped = flags.SingleOrDefault(f => f.CheckCode == "StatisticalCoverage")?.Message.Split(", ") ?? [];
            data.Add(codes.Select(c => skipped.Contains(c) ? (bool?)null : flags.Any(f => f.CheckCode == c)).ToArray());
        }
        return data.ToArray();
    }
    var before = Evaluate();
    var after = Evaluate();
    windows += before.Length;
    var actual = key + "," + string.Join(",", Enumerable.Range(0, codes.Length)
        .Select(j => before.Zip(after).Any(w => w.First[j] == false && w.Second[j] == true) ? 1 : 0));
    output.WriteLine(actual);
    if (actual != expected[row]) throw new InvalidDataException($"Mismatch: {actual} vs {expected[row]}");
}
if (input.BaseStream.Position != input.BaseStream.Length) throw new InvalidDataException("Extra records");
Console.WriteLine($"Matched {cases.Length-1} events x 4 checks on {windows} paired station windows.");


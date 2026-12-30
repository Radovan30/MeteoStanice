using System.Globalization;
using MeteoStanice.Analysis;

// Fixed, numeric CSV schema emitted by train_pm_tree.py, no quoted fields.
CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
var input = args.Single();
bool candidate = File.Exists(Path.Combine(input, "run.json"));
var folder = candidate ? input : Path.Combine(AppContext.BaseDirectory, "Models");
if (candidate && (!File.Exists(Path.Combine(folder, "iforest_v1", "model.onnx")) ||
                  !File.Exists(Path.Combine(folder, "pm25_tree_v1", "tree.json"))))
    throw new ArgumentException("Pro kontrolu obou modelů vyberte výstup tréninku both.");
using var forest = IsolationForestModel.Load(Path.Combine(folder, "iforest_v1"));
var tree = PmTree.Load(Path.Combine(folder, "pm25_tree_v1", "tree.json"));
string[] lines = File.ReadAllLines(Path.Combine(input, "evaluation.csv"));
if (lines[0] != "utc,station,log_pm25,rozdil_od_ostatnich,variabilita,rh,pm1_pm25,velikost,max_pm25,peak_above_median,median_abs_step,kind,seed,proposal,share")
    throw new InvalidDataException("Unexpected input schema");
var rows = new List<FeatureRow>();
foreach (string line in lines.Skip(1))
{
    var fields = line.Split(',');
    float[] inputs = fields[2..11].Select(float.Parse).ToArray();
    var prediction = tree.Predict(inputs);
    if (prediction.Kind != fields[13] || Math.Abs(prediction.Share - double.Parse(fields[14])) > 1e-10)
        throw new InvalidDataException($"Tree mismatch at row {rows.Count + 1}");
    rows.Add(new(fields[1], DateTimeOffset.Parse(fields[0]), inputs[..6]));
}
var scores = forest.Score(rows);
using var writer = new StreamWriter(Path.Combine(input, candidate ? "scored_dotnet.csv" : "scored.csv"));
writer.WriteLine(lines[0]+",forest_score,forest_alert,tree_alert");
for (int i = 0; i < scores.Count; i++)
{
    string[] fields = lines[i+1].Split(',');
    bool alert = fields[13] != "background" && double.Parse(fields[14]) >= tree.MinimumShare;
    writer.WriteLine($"{lines[i+1]},{scores[i].Score:R},{(scores[i].IsAnomaly ? 1 : 0)},{(alert ? 1 : 0)}");
}
Console.WriteLine($"OK {rows.Count} tree outputs match sklearn. {forest.Version}, {tree.Version}.");


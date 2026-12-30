using System.Text.Json;

namespace MeteoStanice.Analysis;

/// <summary>Experimentální klasifikace tvaru průběhu PM2,5. Podíl v listu není kalibrovaná pravděpodobnost.</summary>
public sealed class PmTree
{
    private sealed record Node(int Feature, double Threshold, int Left, int Right, string Kind, double Share);
    private sealed record Definition(string Version, string[] Columns, double MinimumShare, Node[] Nodes);
    private readonly Definition data;
    public string Version => data.Version;
    public double MinimumShare => data.MinimumShare;

    private PmTree(Definition definition)
    {
        data = definition;
        string[] columns = [.. FeatureBuilder.FeatureNames, "max_pm25", "peak_above_median", "median_abs_step"];
        if (data.Version != "pm25_tree_v1" || !data.Columns.SequenceEqual(columns) ||
            data.MinimumShare is <= 0.5 or > 1 || data.Nodes.Length == 0)
            throw new InvalidDataException("Neplatná definice stromu PM2,5.");
        for (int i = 0; i < data.Nodes.Length; i++)
        {
            Node n = data.Nodes[i];
            if (n.Share is < 0 or > 1 || n.Kind is not ("background" or "spicka" or "mimo_rozsah" or "sum" or "zamrznuti" or "posun" or "drift") ||
                !(n.Left == -1 && n.Right == -1 || n.Left > i && n.Right > i &&
                  n.Left < data.Nodes.Length && n.Right < data.Nodes.Length && n.Feature >= 0 && n.Feature < columns.Length))
                throw new InvalidDataException($"Neplatný uzel {i}.");
        }
    }

    public static PmTree Load(string path) =>
        new(JsonSerializer.Deserialize<Definition>(File.ReadAllText(path)) ?? throw new InvalidDataException());

    public (string Kind, double Share) Predict(float[] features)
    {
        if (features.Length != data.Columns.Length || !features.All(float.IsFinite))
            throw new ArgumentException("Neúplné vstupy stromu.", nameof(features));
        Node n = data.Nodes[0];
        while (n.Left >= 0)
            n = data.Nodes[features[n.Feature] <= n.Threshold ? n.Left : n.Right];
        return (n.Kind, n.Share);
    }
}


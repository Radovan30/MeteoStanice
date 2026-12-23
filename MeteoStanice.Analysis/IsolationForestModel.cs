using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.Json;
using Microsoft.ML.OnnxRuntime;
using Microsoft.ML.OnnxRuntime.Tensors;

namespace MeteoStanice.Analysis;

/// <summary>Skore jednoho desetiminutoveho intervalu: vyssi = neobvyklejsi; anomalie, kdyz je skore nad prahem.</summary>
public sealed record IntervalScore(string Station, DateTimeOffset IntervalStart, double Score, bool IsAnomaly);

/// <summary>
/// Ulozeny model Isolation Forest (D6) ve formatu ONNX vytvoreny skriptem analysis/detekce/model_export.py.
/// Vstup "priznaky" float32 [N, 6], vystupy "label" (1 / -1) a "scores" (decision_function);
/// skore ve tvaru z diplomove prace je -(scores + onnx_offset).
/// </summary>
public sealed class IsolationForestModel : IDisposable
{
    private readonly Lazy<InferenceSession> session;
    private bool disposed;

    private IsolationForestModel(string modelPath, string version, double offset, double threshold)
    {
        // Při nedostatku stanic nebo vstupů D6 se nákladné načtení ONNX vůbec nespustí.
        session = new Lazy<InferenceSession>(() => new InferenceSession(modelPath));
        Version = version;
        OnnxOffset = offset;
        Threshold = threshold;
    }

    public string Version { get; }

    public double OnnxOffset { get; }

    public double Threshold { get; }

    /// <summary>Nacte model a zkontroluje, ze metadata odpovidaji priznakum, ktere pocita <see cref="FeatureBuilder"/>.</summary>
    public static IsolationForestModel Load(string folder)
    {
        UseBundledNativeLibrary();
        string metaPath = Path.Combine(folder, "model_meta.json");
        using JsonDocument meta = JsonDocument.Parse(File.ReadAllText(metaPath));
        JsonElement root = meta.RootElement;
        string[] features = root.GetProperty("priznaky").EnumerateArray().Select(e => e.GetString() ?? string.Empty).ToArray();
        if (!features.SequenceEqual(FeatureBuilder.FeatureNames))
        {
            throw new InvalidOperationException(
                $"Model ocekava priznaky [{string.Join(", ", features)}], backend pocita [{string.Join(", ", FeatureBuilder.FeatureNames)}].");
        }

        string version = $"{root.GetProperty("model").GetString()}/{root.GetProperty("varianta").GetString()}";
        double offset = root.GetProperty("onnx_offset").GetDouble();
        double threshold = root.GetProperty("prah_skore").GetDouble();
        string modelPath = Path.GetFullPath(Path.Combine(folder, "model.onnx"));
        if (!File.Exists(modelPath))
        {
            throw new FileNotFoundException("Chybí soubor modelu D6.", modelPath);
        }
        return new IsolationForestModel(modelPath, version, offset, threshold);
    }

    public IReadOnlyList<IntervalScore> Score(IReadOnlyList<FeatureRow> rows, CancellationToken ct = default)
    {
        ObjectDisposedException.ThrowIf(disposed, this);
        ct.ThrowIfCancellationRequested();
        if (rows.Count == 0)
        {
            return [];
        }

        int width = FeatureBuilder.FeatureNames.Length;
        var data = new float[rows.Count * width];
        for (int i = 0; i < rows.Count; i++)
        {
            Array.Copy(rows[i].Values, 0, data, i * width, width);
        }

        var input = new DenseTensor<float>(data, [rows.Count, width]);
        using var results = Run(input, ct);
        ct.ThrowIfCancellationRequested();
        long[] labels = results.First(r => r.Name == "label").AsEnumerable<long>().ToArray();
        float[] scores = results.First(r => r.Name == "scores").AsEnumerable<float>().ToArray();

        var output = new IntervalScore[rows.Count];
        for (int i = 0; i < rows.Count; i++)
        {
            double score = -(scores[i] + OnnxOffset);
            output[i] = new IntervalScore(rows[i].Station, rows[i].IntervalStart, score, labels[i] == -1);
        }

        return output;
    }

    private IDisposableReadOnlyCollection<DisposableNamedOnnxValue> Run(DenseTensor<float> input, CancellationToken ct)
    {
        // Session je sdilena, proto se rusi jen konkretni beh modelu.
        InferenceSession current = session.Value;
        ct.ThrowIfCancellationRequested();
        using var options = new RunOptions();
        using var registration = ct.Register(() => options.Terminate = true);
        ct.ThrowIfCancellationRequested();
        try
        {
            return current.Run([NamedOnnxValue.CreateFromTensor("priznaky", input)], ["label", "scores"], options);
        }
        catch (OnnxRuntimeException ex) when (ct.IsCancellationRequested)
        {
            throw new OperationCanceledException("Vyhodnocení modelu bylo zrušeno.", ex, ct);
        }
    }

    public void Dispose()
    {
        if (!disposed && session.IsValueCreated)
        {
            session.Value.Dispose();
        }
        disposed = true;
    }

    private static readonly object NativeLock = new();
    private static bool nativeResolverSet;

    /// <summary>
    /// Windows obsahuje vlastni (starsi) C:\Windows\System32\onnxruntime.dll. Kdyby se nacetla misto knihovny
    /// z balicku Microsoft.ML.OnnxRuntime 1.23.2, proces spadne (ExecutionEngineException), protoze stara knihovna
    /// nema API verze, kterou ocekava spravovana cast. Proto se "onnxruntime" vzdy nacita z adresare aplikace
    /// (runtimes/&lt;rid&gt;/native), a pokud tam neni, nacitani se nezmeni.
    /// </summary>
    private static void UseBundledNativeLibrary()
    {
        lock (NativeLock)
        {
            if (nativeResolverSet)
            {
                return;
            }

            NativeLibrary.SetDllImportResolver(typeof(InferenceSession).Assembly, ResolveOnnxRuntime);
            nativeResolverSet = true;
        }
    }

    private static IntPtr ResolveOnnxRuntime(string libraryName, Assembly assembly, DllImportSearchPath? searchPath)
    {
        if (!libraryName.StartsWith("onnxruntime", StringComparison.OrdinalIgnoreCase) || !OperatingSystem.IsWindows())
        {
            return IntPtr.Zero;
        }

        string fileName = libraryName.EndsWith(".dll", StringComparison.OrdinalIgnoreCase) ? libraryName : libraryName + ".dll";
        string rid = RuntimeInformation.ProcessArchitecture switch
        {
            Architecture.Arm64 => "win-arm64",
            Architecture.X86 => "win-x86",
            _ => "win-x64"
        };
        string[] candidates =
        [
            Path.Combine(AppContext.BaseDirectory, fileName),
            Path.Combine(AppContext.BaseDirectory, "runtimes", rid, "native", fileName),
        ];
        foreach (string candidate in candidates)
        {
            if (File.Exists(candidate) && NativeLibrary.TryLoad(candidate, out IntPtr handle))
            {
                return handle;
            }
        }

        return IntPtr.Zero;
    }
}

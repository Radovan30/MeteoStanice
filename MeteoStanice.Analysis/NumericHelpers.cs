namespace MeteoStanice.Analysis;

/// <summary>
/// Pomocne vypocty se stejnou semantikou jako pandas/numpy v analytickych skriptech:
/// chybejici hodnota = double.NaN, agregace NaN ignoruji, porovnani s NaN je nepravdive.
/// </summary>
public static class NumericHelpers
{
    /// <summary>Median hodnot, ktere nejsou NaN (numpy.nanmedian). Pro prazdny vstup NaN.</summary>
    public static double NanMedian(IEnumerable<double> values)
    {
        var list = new List<double>();
        foreach (double v in values)
        {
            if (!double.IsNaN(v))
            {
                list.Add(v);
            }
        }

        return MedianInPlace(list);
    }

    /// <summary>Median seznamu bez NaN; seznam se seradi.</summary>
    public static double MedianInPlace(List<double> list)
    {
        if (list.Count == 0)
        {
            return double.NaN;
        }

        list.Sort();
        int n = list.Count;
        return n % 2 == 1 ? list[n / 2] : (list[n / 2 - 1] + list[n / 2]) / 2.0;
    }

    /// <summary>Prumer hodnot bez NaN; prazdny vstup NaN.</summary>
    public static double NanMean(IEnumerable<double> values)
    {
        double sum = 0;
        int count = 0;
        foreach (double v in values)
        {
            if (!double.IsNaN(v))
            {
                sum += v;
                count++;
            }
        }

        return count == 0 ? double.NaN : sum / count;
    }

    /// <summary>Vyberova smerodatna odchylka (ddof = 1) hodnot bez NaN; pro mene nez 2 hodnoty NaN (pandas std).</summary>
    public static double NanStd(IEnumerable<double> values)
    {
        var list = new List<double>();
        foreach (double v in values)
        {
            if (!double.IsNaN(v))
            {
                list.Add(v);
            }
        }

        if (list.Count < 2)
        {
            return double.NaN;
        }

        double mean = 0;
        foreach (double v in list)
        {
            mean += v;
        }

        mean /= list.Count;
        double ss = 0;
        foreach (double v in list)
        {
            ss += (v - mean) * (v - mean);
        }

        return Math.Sqrt(ss / (list.Count - 1));
    }

    /// <summary>
    /// Centrovany klouzavy median pres pocet prvku (pandas rolling(window, center=True, min_periods)):
    /// okno [i - window/2, i + window/2], NaN se nepocitaji, mene nez minPeriods platnych hodnot = NaN.
    /// </summary>
    public static double[] RollingCenteredMedian(double[] x, int window, int minPeriods, CancellationToken ct = default)
    {
        int half = window / 2;
        return RollingMedian(x, half, half, minPeriods, ct);
    }

    /// <summary>
    /// Klouzavy median v okne [i - before, i + after] (vcetne krajnich prvku), NaN se nepocitaji.
    /// Pro casove centrovane okno pandas rolling("6h", center=True) na minutove rade plati before = 179, after = 180.
    /// </summary>
    public static double[] RollingMedian(double[] x, int before, int after, int minPeriods, CancellationToken ct = default)
    {
        var result = new double[x.Length];
        var buffer = new List<double>(before + after + 1);
        for (int i = 0; i < x.Length; i++)
        {
            ct.ThrowIfCancellationRequested();
            buffer.Clear();
            int from = Math.Max(0, i - before);
            int to = Math.Min(x.Length - 1, i + after);
            for (int j = from; j <= to; j++)
            {
                if (!double.IsNaN(x[j]))
                {
                    buffer.Add(x[j]);
                }
            }

            result[i] = buffer.Count >= minPeriods ? MedianInPlace(buffer) : double.NaN;
        }

        return result;
    }

    /// <summary>numpy.maximum: NaN v kteremkoli argumentu da NaN.</summary>
    public static double NanPropagatingMax(double a, double b) =>
        double.IsNaN(a) || double.IsNaN(b) ? double.NaN : Math.Max(a, b);
}

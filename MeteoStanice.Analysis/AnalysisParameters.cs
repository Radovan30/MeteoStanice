namespace MeteoStanice.Analysis;

/// <summary>
/// Parametry detektoru prevzate beze zmeny z analysis/detekce/parametry.py (PARAMS),
/// aby vysledky backendu odpovidaly analytickym skriptum a diplomove praci.
/// </summary>
public static class AnalysisParameters
{
    /// <summary>Interval vzorkovani stanic (s).</summary>
    public const int SampleSeconds = 10;

    /// <summary>Stavy SPS30, pri kterych je hodnota PM platna (Python: OK = {"OK", "None", ""}).</summary>
    public static readonly HashSet<string> ValidSps30Status = new(StringComparer.Ordinal) { "OK", "None", "" };

    /// <summary>Platne cteni libovolneho senzoru (SPS30, SHT40, BMP280): stejne stavy jako u SPS30.</summary>
    public static IReadOnlySet<string> ValidSensorStatus => ValidSps30Status;

    // D1 kontrola rozsahu
    public const double RangeLow = 0.0;
    public const double RangeHigh = 1000.0;

    // D2 Hampeluv filtr
    public const int HampelWindowSamples = 31;      // 5 min, centrovane
    public const double HampelK = 4.0;
    public const double HampelMinNoise = 0.5;       // ug/m3
    public const double HampelMinNoiseRelative = 0.05;

    // D3 porovnani stanic
    public const int CrossBaselineHalfMinutes = 180; // okno 6 h centrovane: (t - 3 h, t + 3 h]
    public const int CrossBaselineMinPeriods = 30;
    public const double CrossK = 6.0;
    public const double CrossAbs = 5.0;             // ug/m3
    public const double CrossMinScale = 0.03;

    // D4 zamrzla hodnota
    public const int FlatlineSamples = 30;

    // D7 vypadky a pozdni doruceni
    public const double GapSeconds = 60.0;
    public const double LateDeliverySeconds = 60.0;

    // Slucovani do segmentu a epizod
    public const double SegmentMergeSeconds = 60.0;
    public const double EpisodeGapSeconds = 300.0;

    // Podpeti (prepare_db_export.py)
    public const double UndervoltageVolts = 3.2;
    public const double UndervoltageMergeSeconds = 60.0;
    public const double UndervoltageTailSeconds = 60.0;

    /// <summary>Okraj dat nactenych navic pred a za obdobim (polovina okna D3).</summary>
    public static readonly TimeSpan LoadMargin = TimeSpan.FromHours(3);
}

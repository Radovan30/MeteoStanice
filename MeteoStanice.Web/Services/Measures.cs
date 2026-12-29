using System.Globalization;
using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Contracts.Measurements;
using MeteoStanice.Contracts.Samples;

namespace MeteoStanice.Web.Services;

/// <summary>
/// Spolecne vypocty pro zobrazeni: platnost cteni senzoru, korekce SPS30, prepocet tlaku a formatovani.
/// Puvodni hodnoty z API se nemeni, korekce a prepocet se pouziji jen pri zobrazeni (stejne jako v Monitoru).
/// </summary>
public static class Measures
{
    public static readonly CultureInfo Czech = CultureInfo.GetCultureInfo("cs-CZ");

    /// <summary>Platne cteni senzoru: stejne jako v analyze (OK, None nebo prazdny stav).</summary>
    public static bool SensorOk(string? status)
        => string.IsNullOrWhiteSpace(status)
           || status.Equals("OK", StringComparison.OrdinalIgnoreCase)
           || status.Equals("None", StringComparison.OrdinalIgnoreCase);

    public static double CorrectionFactor(double correctionPercent) => 1.0 + correctionPercent / 100.0;

    /// <summary>Hmotnostni koncentrace z 10s vzorku vcetne korekce SPS30 stanice; null pri neplatnem cteni SPS30.</summary>
    public static double? SamplePm(SensorSampleDto sample, string code, double correctionPercent)
    {
        if (!SensorOk(sample.Sps30Status))
        {
            return null;
        }

        double? raw = code switch
        {
            "pm1" => sample.Pm1,
            "pm25" => sample.Pm25,
            "pm4" => sample.Pm4,
            "pm10" => sample.Pm10,
            _ => null
        };
        return raw * CorrectionFactor(correctionPercent);
    }

    /// <summary>Hmotnostni koncentrace z 10min agregatu (backend uz korekci uplatnil v Corrected*).</summary>
    public static double? AggregatePm(MeasurementDto measurement, string code) => code switch
    {
        "pm1" => measurement.CorrectedPm1,
        "pm25" => measurement.CorrectedPm25,
        "pm4" => measurement.CorrectedPm4,
        "pm10" => measurement.CorrectedPm10,
        _ => null
    };

    /// <summary>Prepocet tlaku na hladinu more (barometricka rovnice, stejne jako PressureReduction v Monitoru).</summary>
    public static double? SeaLevelPressure(double? stationPressureHpa, double? temperatureCelsius, double altitudeMeters)
    {
        if (stationPressureHpa is not { } pressure || double.IsNaN(pressure))
        {
            return null;
        }

        const double gravity = 9.80665;
        const double gasConstant = 287.05;
        const double lapseRate = 0.0065;
        double temperature = temperatureCelsius is { } t && !double.IsNaN(t) ? t : 15.0;
        double meanColumnKelvin = temperature + 273.15 + lapseRate * altitudeMeters / 2.0;
        return pressure * Math.Exp(gravity * altitudeMeters / (gasConstant * meanColumnKelvin));
    }

    public static string Format(double? value, int decimals)
        => value is { } v && !double.IsNaN(v) ? v.ToString("N" + decimals, Czech) : "–";

    public static string FormatCompleteness(StationAnalysisSummaryDto row)
    {
        if (row.ExpectedSamples <= 0) return "–";

        // API už procenta zaokrouhluje na dvě místa. O úplnosti rozhodují počty vzorků.
        if (row.CompletenessPercent == 100 && row.ReceivedSamples != row.ExpectedSamples)
        {
            return row.ReceivedSamples < row.ExpectedSamples ? "< 100,00 %" : "> 100,00 %";
        }

        return Format(row.CompletenessPercent, 2) + " %";
    }

    /// <summary>Cislo pro SVG a CSS (vzdy s teckou).</summary>
    public static string Inv(double value) => value.ToString("0.###", CultureInfo.InvariantCulture);

    public static long ToUnixMs(DateTimeOffset value) => value.ToUnixTimeMilliseconds();

    /// <summary>Svetlejsi odstin barvy #RRGGBB (podklad ukazatele).</summary>
    public static string Lighten(string hex, double amount)
    {
        if (hex.Length != 7 || hex[0] != '#')
        {
            return "#e0e0e0";
        }

        int r = Convert.ToInt32(hex.Substring(1, 2), 16);
        int g = Convert.ToInt32(hex.Substring(3, 2), 16);
        int b = Convert.ToInt32(hex.Substring(5, 2), 16);
        int Mix(int c) => (int)Math.Round(c + (255 - c) * amount);
        return $"#{Mix(r):X2}{Mix(g):X2}{Mix(b):X2}";
    }

    /// <summary>Barva #RRGGBB s pruhlednosti pro vyznacene useky v grafu.</summary>
    public static string WithAlpha(string hex, double alpha)
    {
        if (hex.Length != 7 || hex[0] != '#')
        {
            return $"rgba(128,128,128,{Inv(alpha)})";
        }

        int r = Convert.ToInt32(hex.Substring(1, 2), 16);
        int g = Convert.ToInt32(hex.Substring(3, 2), 16);
        int b = Convert.ToInt32(hex.Substring(5, 2), 16);
        return $"rgba({r},{g},{b},{Inv(alpha)})";
    }
}

using MeteoStanice.Analysis;
using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Data;
using Microsoft.EntityFrameworkCore;

namespace MeteoStanice.Api.Services;

/// <summary>
/// Nacte desetisekundove vzorky stanic za obdobi (s okrajem 3 h) a anotace poruch senzoru
/// a spusti nad nimi <see cref="PeriodAnalyzer"/>. Puvodni data se nemeni a vysledek se neuklada.
/// </summary>
public sealed class PeriodAnalysisService(MeteoDbContext dbContext, PeriodAnalyzer analyzer)
{
    /// <summary>Kategorie deniku zasahu, ktere se projevuji v hodnotach (Python: oblast "senzor").</summary>
    private static readonly string[] SensorCategories = ["InducedAnomaly", "SensorFault"];

    public async Task<AnalysisResultDto?> AnalyzeAsync(DateTimeOffset from, DateTimeOffset to, IReadOnlyCollection<string>? stationCodes, CancellationToken ct)
    {
        DateTimeOffset loadFrom = (from - AnalysisParameters.LoadMargin).ToUniversalTime();
        DateTimeOffset loadTo = (to + AnalysisParameters.LoadMargin).ToUniversalTime();

        var query = dbContext.SensorSamples
            .AsNoTracking()
            .Where(s => s.Station.IsActive && s.MeasuredAt >= loadFrom && s.MeasuredAt < loadTo);
        if (stationCodes is { Count: > 0 })
        {
            string[] codes = stationCodes.ToArray();
            query = query.Where(s => codes.Contains(s.Station.StationCode));
        }

        List<AnalysisSample> samples = await query
            .Select(s => new AnalysisSample(
                s.Station.StationCode,
                s.MeasuredAt,
                s.CreatedAt,
                s.Pm1,
                s.Pm25,
                s.TypicalParticleSize,
                s.HumidityPercent,
                s.BatteryVoltage,
                s.Sps30Status,
                s.Pm4,
                s.Pm10,
                s.TemperatureCelsius,
                s.PressureHpa,
                s.Sht40Status,
                s.Bmp280Status,
                s.PowerSource))
            .ToListAsync(ct);
        if (samples.Count == 0)
        {
            return null;
        }

        string[] stations = samples.Select(s => s.StationCode).Distinct().ToArray();
        var annotations = await dbContext.StationAnnotations
            .AsNoTracking()
            .Where(a => a.IsAnomaly && SensorCategories.Contains(a.Category)
                        && a.StartsAt < loadTo && (a.EndsAt == null || a.EndsAt >= loadFrom))
            .Select(a => new { StationCode = a.Station != null ? a.Station.StationCode : null, a.StartsAt, a.EndsAt, a.Title, a.AffectedChannels })
            .ToListAsync(ct);
        var documented = annotations
            .SelectMany(a => (a.StationCode is null ? stations : new[] { a.StationCode })
                .Select(code => new DocumentedAnomaly(code, a.StartsAt, a.EndsAt ?? a.StartsAt.AddMinutes(10), a.Title,
                    a.AffectedChannels.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))))
            .ToList();

        AnalysisResultDto result = analyzer.Analyze(samples, documented, from.ToUniversalTime(), to.ToUniversalTime(), ct);

        // Priznaky kvality ulozene pri tvorbe 10min agregatu (MeteoStanice.Quality); jen se ctou, nic se nepocita znovu.
        DateTimeOffset fromUtc = from.ToUniversalTime();
        DateTimeOffset toUtc = to.ToUniversalTime();
        result.QualityFlags = await dbContext.MeasurementQualityFlags
            .AsNoTracking()
            .Where(f => f.Measurement.Station.IsActive && stations.Contains(f.Measurement.Station.StationCode)
                        && f.Measurement.MeasuredAt > fromUtc && f.Measurement.MeasuredAt <= toUtc)
            .OrderBy(f => f.Measurement.MeasuredAt)
            .Select(f => new AnalysisQualityFlagDto
            {
                StationCode = f.Measurement.Station.StationCode,
                IntervalEnd = f.Measurement.MeasuredAt,
                Channel = f.SensorChannel.Code,
                Check = f.QualityCheck.Code,
                Severity = f.Severity,
                Message = f.Message,
            })
            .ToListAsync(ct);
        foreach (StationAnalysisSummaryDto station in result.Stations)
        {
            station.QualityFlagCount = result.QualityFlags.Count(f => f.StationCode == station.StationCode);
        }

        return result;
    }
}

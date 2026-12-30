using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Data;
using Microsoft.EntityFrameworkCore;

namespace MeteoStanice.Api.Services;

public static class QualityHistory
{
    // Aggregates are stamped at the exclusive end. The query selects end times in (from, to].
    public static async Task<List<AnalysisQualityFlagDto>> ReadAsync(MeteoDbContext dbContext,
        DateTimeOffset from, DateTimeOffset to, string[]? stations, CancellationToken ct)
    {
        DateTimeOffset fromUtc = from.ToUniversalTime();
        DateTimeOffset toUtc = to.ToUniversalTime();
        var flags = dbContext.MeasurementQualityFlags.AsNoTracking();
        if (stations != null)
            flags = flags.Where(f => stations.Contains(f.Measurement.Station.StationCode));
        return await flags.Where(f => f.Measurement.MeasuredAt > fromUtc && f.Measurement.MeasuredAt <= toUtc)
            .OrderBy(f => f.Measurement.MeasuredAt).ThenBy(f => f.Id)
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
    }
}

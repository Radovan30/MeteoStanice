using MeteoStanice.Contracts.Stations;
using MeteoStanice.Data;
using Microsoft.EntityFrameworkCore;

namespace MeteoStanice.Api.Services;

/// <summary>Latest measurement age is distinct from station activity and the retrospective D7 gap.</summary>
public sealed class AvailabilityWorker(IServiceScopeFactory factory, ILogger<AvailabilityWorker> logger) : BackgroundService
{
    private volatile StationAvailabilityDto[] current = [];
    public IReadOnlyList<StationAvailabilityDto> Current => current;

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(30));
        do
        {
            try
            {
                await using var scope = factory.CreateAsyncScope();
                var db = scope.ServiceProvider.GetRequiredService<MeteoDbContext>();
                var rows = await ReadAsync(db, DateTimeOffset.UtcNow, stoppingToken);
                foreach (var row in rows)
                {
                    var previous = current.FirstOrDefault(x => x.StationGuid == row.StationGuid);
                    if (row.Stale && previous?.Stale != true)
                        logger.LogWarning("No fresh samples for {Station}, last measurement {Last}",
                            row.StationGuid, row.LastSample);
                    else if (!row.Stale && previous?.Stale == true)
                        logger.LogInformation("Fresh samples resumed for {Station}", row.StationGuid);
                }
                current = rows;
            }
            catch (Exception ex) when (!stoppingToken.IsCancellationRequested)
            {
                logger.LogError(ex, "Station availability check failed");
            }
        } while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    public static async Task<StationAvailabilityDto[]> ReadAsync(MeteoDbContext db, DateTimeOffset now, CancellationToken ct)
    {
        var stations = await db.Stations.AsNoTracking().Where(s => s.IsActive)
            .Select(s => new { s.Id, s.StationGuid, s.CreatedAt }).ToListAsync(ct);
        List<StationAvailabilityDto> result = [];
        foreach (var station in stations)
        {
            var last = await db.SensorSamples.AsNoTracking().Where(s => s.StationId == station.Id && s.MeasuredAt <= now)
                .OrderByDescending(s => s.MeasuredAt).Select(s => (DateTimeOffset?)s.MeasuredAt).FirstOrDefaultAsync(ct);
            var measurement = await db.Measurements.AsNoTracking().Where(m => m.StationId == station.Id)
                .OrderByDescending(m => m.MeasuredAt)
                .Select(m => new { m.MeasuredAt, Skipped = m.QualityFlags.Where(q => q.QualityCheck.Code == "StatisticalCoverage")
                    .Select(q => q.Message).FirstOrDefault(), Codes = m.QualityFlags.Where(q => q.Severity == "Warning")
                    .Select(q => q.QualityCheck.Code).ToList() }).FirstOrDefaultAsync(ct);
            result.Add(new(station.StationGuid, now, last, now - (last ?? station.CreatedAt) > TimeSpan.FromSeconds(120),
                measurement?.MeasuredAt, measurement?.Codes.Distinct().Order().ToArray() ?? [],
                measurement?.Skipped?.Split(", ") ?? []));
        }
        return result.ToArray();
    }
}

using MeteoStanice.Data;
using MeteoStanice.Data.Entities;
using Microsoft.EntityFrameworkCore;

namespace MeteoStanice.Api.Services;

/// <summary>Close UTC windows and recover missing or incompletely aggregated sample batches.</summary>
public sealed class SensorSampleAggregationWorker(
    IServiceScopeFactory scopeFactory,
    ILogger<SensorSampleAggregationWorker> logger) : BackgroundService
{
    private static readonly TimeSpan Interval = TimeSpan.FromMinutes(10);
    private static readonly TimeSpan BoundaryDelay = TimeSpan.FromSeconds(15);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        DateTimeOffset fullScan = DateTimeOffset.MinValue;
        while (!stoppingToken.IsCancellationRequested)
        {
            var now = DateTimeOffset.UtcNow;
            var until = SensorSampleAggregationService.AlignIntervalStart(now - BoundaryDelay);
            try
            {
                var since = now >= fullScan ? DateTimeOffset.UnixEpoch : until.AddDays(-1);
                await using var scope = scopeFactory.CreateAsyncScope();
                var db = scope.ServiceProvider.GetRequiredService<MeteoDbContext>();
                var ids = await db.Stations.Where(s => s.IsActive).Select(s => s.Id).ToListAsync(stoppingToken);
                foreach (var id in ids)
                {
                    try
                    {
                        await RepairAsync(id, since, until, stoppingToken);
                    }
                    catch (Exception ex) when (!stoppingToken.IsCancellationRequested)
                    {
                        logger.LogError(ex, "Aggregation failed for station {StationId}", id);
                    }
                }
                if (now >= fullScan) fullScan = now.AddDays(1);
            }
            catch (Exception ex) when (!stoppingToken.IsCancellationRequested)
            {
                logger.LogError(ex, "Periodic sensor sample aggregation failed.");
            }
            var next = until + Interval + BoundaryDelay;
            var delay = next - DateTimeOffset.UtcNow;
            await Task.Delay(delay > TimeSpan.Zero ? delay : TimeSpan.FromSeconds(1), stoppingToken);
        }
    }

    private async Task RepairAsync(Guid stationId, DateTimeOffset since, DateTimeOffset until, CancellationToken ct)
    {
        await using var scope = scopeFactory.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<MeteoDbContext>();
        var station = await db.Stations.SingleAsync(s => s.Id == stationId, ct);
        var service = scope.ServiceProvider.GetRequiredService<SensorSampleAggregationService>();
        await service.CloseAsync(station, until - Interval, ct);
        // No zero-filled measurements for intervals with no samples. Count actual rows, not SPS30 successes.
        var missing = await FindIncompleteAsync(db, stationId, since, until - Interval, ct);
        if (missing.Count > 0)
        {
            logger.LogInformation("Repairing {Count} windows on {Station}", missing.Count, station.StationCode);
            await service.RebuildAffectedIntervalsAsync(station, missing, ct);
        }
    }

    public static Task<List<DateTimeOffset>> FindIncompleteAsync(MeteoDbContext db, Guid id,
        DateTimeOffset since, DateTimeOffset until, CancellationToken ct)
        => db.Database.SqlQuery<DateTimeOffset>($"""
            SELECT w.t AS "Value" FROM (
                SELECT date_bin(interval '10 minutes', "MeasuredAt", timestamptz '1970-01-01 00:00:00+00') t,
                       count(*) n
                FROM "SensorSamples"
                WHERE "StationId" = {id} AND "MeasuredAt" >= {since} AND "MeasuredAt" < {until}
                GROUP BY 1
            ) w LEFT JOIN "Measurements" m
            ON m."StationId" = {id} AND m."MeasuredAt" = w.t + interval '10 minutes'
            WHERE m."ReceivedSampleCount" IS DISTINCT FROM w.n
            ORDER BY w.t
            """).ToListAsync(ct);
}

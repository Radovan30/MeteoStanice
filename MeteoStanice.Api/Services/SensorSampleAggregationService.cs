using System.Globalization;
using MeteoStanice.Api.Hubs;
using MeteoStanice.Contracts.Measurements;
using MeteoStanice.Contracts.Statuses;
using MeteoStanice.Data;
using MeteoStanice.Data.Entities;
using MeteoStanice.Quality;
using Microsoft.AspNetCore.SignalR;
using Microsoft.EntityFrameworkCore;

namespace MeteoStanice.Api.Services;

/// <summary>
/// Rebuilds completed ten-minute measurements from the authoritative raw samples.
/// </summary>
public sealed class SensorSampleAggregationService(
    MeteoDbContext dbContext,
    MeasurementQualityService qualityService,
    IHubContext<MeteoHub> meteoHubContext,
    IConfiguration? configuration = null)
{
    private const long AggregationLockKey = 0x4D4554454F414747L;
    private static readonly TimeSpan Interval = TimeSpan.FromMinutes(10);
    private const int SamplePeriodSeconds = 10;
    private const int ExpectedSampleCount = (10 * 60) / SamplePeriodSeconds;

    public async Task RebuildAffectedIntervalsAsync(
        Station station,
        IEnumerable<DateTimeOffset> sampleTimes,
        CancellationToken ct)
    {
        var closed = sampleTimes.Select(AlignIntervalStart).Where(t => t < AlignIntervalStart(DateTimeOffset.UtcNow))
            .Distinct().ToArray();
        if (closed.Length == 0) return;
        // Save the source window and its dependants atomically. After a rollback the
        // raw-count mismatch is still visible to the recovery scan. Newest chunks first
        // so dependencies in a later chunk have already been repaired if interrupted.
        foreach (var batch in closed.OrderDescending().Chunk(36))
            await PersistAsync(station, batch, true, ct);
    }

    private async Task<Station[]> GetGroupAsync(Station station, CancellationToken ct)
    {
        string[] codes = (configuration?["Quality:CoLocatedStations"] ?? "").Split(',',
            StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (codes.Distinct().Count() != 3 || !codes.Contains(station.StationCode) || !station.IsActive)
            return [station];
        var stations = await dbContext.Stations.Where(s => s.IsActive && codes.Contains(s.StationCode)).ToArrayAsync(ct);
        return stations.Length == 3 ? stations : [station];
    }

    public async Task CloseAsync(Station station, DateTimeOffset start, CancellationToken ct)
    {
        if (start != AlignIntervalStart(start) || start.Add(Interval) > DateTimeOffset.UtcNow)
            throw new ArgumentOutOfRangeException(nameof(start));
        await PersistAsync(station, [start], false, ct);
    }

    private async Task<Microsoft.EntityFrameworkCore.Storage.IDbContextTransaction> LockSnapshotAsync(CancellationToken ct)
    {
        // Waiting inside a repeatable-read snapshot could read pre-lock aggregates.
        // On contention discard that snapshot and try with a fresh transaction.
        while (true)
        {
            var tx = await dbContext.Database.BeginTransactionAsync(System.Data.IsolationLevel.RepeatableRead, ct);
            try
            {
                if (await dbContext.Database.SqlQuery<bool>(
                    $"SELECT pg_try_advisory_xact_lock({AggregationLockKey}) AS \"Value\"").SingleAsync(ct))
                    return tx;
            }
            catch
            {
                await tx.DisposeAsync();
                throw;
            }
            await tx.DisposeAsync();
            await Task.Delay(100, ct);
        }
    }

    private async Task PersistAsync(Station station, DateTimeOffset[] batch, bool repair, CancellationToken ct)
    {
        dbContext.ChangeTracker.Clear();
        await using var transaction = await LockSnapshotAsync(ct);
        var group = await GetGroupAsync(station, ct);
        Guid[] ids = group.Select(x => x.Id).ToArray();
        int last = group.Length == 3 ? IntervalQuality.HistoryMinutes / 10 : 1;
        var until = AlignIntervalStart(DateTimeOffset.UtcNow);
        // The worker can cross another boundary while waiting for the lock.
        bool cascade = repair || batch[0].Add(Interval) < until;
        var starts = new SortedSet<DateTimeOffset>(batch.Where(t => t < until));
        void AddDependants(DateTimeOffset t)
        {
            for (int i = 1; i <= last && t.AddMinutes(i * 10) < until; i++)
                starts.Add(t.AddMinutes(i * 10));
        }
        if (cascade)
            foreach (var t in batch) AddDependants(t);
        List<MeasurementDto> changed = [];
        while (starts.Count != 0)
        {
            var start = starts.Min;
            starts.Remove(start);
            foreach (var member in group)
            {
                var (dto, countChanged) = await RebuildIntervalAsync(member, start, start.Add(Interval), ids, ct);
                // Fixing B as a side effect of A also consumes B's recovery marker.
                // Its own forward dependencies must be repaired in the same commit.
                if (countChanged) AddDependants(start);
                if (dto != null) changed.Add(dto);
                dbContext.ChangeTracker.Clear();
            }
        }
        await transaction.CommitAsync(ct);
        foreach (var dto in changed)
            await meteoHubContext.Clients.All.SendAsync(MeteoHub.MeasurementReceivedMethod, dto, ct);
    }

    private async Task<(MeasurementDto? Dto, bool CountChanged)> RebuildIntervalAsync(
        Station station,
        DateTimeOffset intervalStart,
        DateTimeOffset intervalEnd,
        Guid[] group,
        CancellationToken ct)
    {
        List<SensorSample> samples = await dbContext.SensorSamples
                .AsNoTracking()
                .Where(item => item.StationId == station.Id
                    && item.MeasuredAt >= intervalStart
                    && item.MeasuredAt < intervalEnd)
                .OrderBy(item => item.MeasuredAt)
                .ToListAsync(ct);

        if (samples.Count == 0) return (null, false);

        long sequenceNumber = CreateSequenceNumber(intervalEnd);
        Measurement? measurement = await dbContext.Measurements
                .Include(item => item.QualityFlags).ThenInclude(f => f.QualityCheck)
                .Include(item => item.QualityFlags).ThenInclude(f => f.SensorChannel)
                .SingleOrDefaultAsync(item => item.StationId == station.Id
                    && item.SequenceNumber == sequenceNumber, ct);

        bool isNew = measurement is null;
        int previousSampleCount = measurement?.ReceivedSampleCount ?? 0;
        if (measurement is null)
        {
            measurement = new Measurement
            {
                StationId = station.Id,
                SequenceNumber = sequenceNumber,
                CreatedAt = DateTimeOffset.UtcNow
            };
            dbContext.Measurements.Add(measurement);
        }
        ApplyAggregate(measurement, samples, intervalEnd);

        // Jump and repeated-constant checks compare only with the directly preceding interval;
        // after an outage there is no meaningful "previous" value.
        Measurement? previousMeasurement = await dbContext.Measurements
                .AsNoTracking()
                .Where(item => item.StationId == station.Id && item.MeasuredAt == intervalStart)
                .FirstOrDefaultAsync(ct);

        var flags = qualityService.Evaluate(measurement, previousMeasurement).ToList();
        var since = intervalStart.AddMinutes(group.Length == 3 ? -IntervalQuality.HistoryMinutes : -6);
        var context = await dbContext.SensorSamples.AsNoTracking()
            .Where(x => group.Contains(x.StationId) && x.MeasuredAt >= since && x.MeasuredAt < intervalEnd)
            .Select(x => new PmObservation(x.StationId, x.MeasuredAt, x.Pm25, x.Sps30Status)).ToListAsync(ct);
        flags.AddRange(IntervalQuality.Evaluate(station.Id, intervalEnd, context, group));
        var old = measurement.QualityFlags.Select(f => f.Id).ToHashSet();
        int storedFlagCount = await AddQualityFlagsAsync(measurement, flags, ct);
        await dbContext.SaveChangesAsync(ct);


        // A late sample on another station can change flags without changing the sample count.
        bool changed = isNew || previousSampleCount != measurement.ReceivedSampleCount ||
            !old.SetEquals(measurement.QualityFlags.Select(f => f.Id));
        return (changed ? MeasurementMapper.ToDto(measurement, station, storedFlagCount) : null,
            isNew || previousSampleCount != measurement.ReceivedSampleCount);
    }

    private static void ApplyAggregate(
        Measurement measurement,
        IReadOnlyList<SensorSample> samples,
        DateTimeOffset intervalEnd)
    {
        Statistics temperature = Statistics.From(samples.Select(item => item.TemperatureCelsius));
        Statistics humidity = Statistics.From(samples.Select(item => item.HumidityPercent));
        Statistics pressure = Statistics.From(samples.Select(item => item.PressureHpa));
        Statistics pm1 = Statistics.From(samples.Select(item => item.Pm1));
        Statistics pm25 = Statistics.From(samples.Select(item => item.Pm25));
        Statistics pm4 = Statistics.From(samples.Select(item => item.Pm4));
        Statistics pm10 = Statistics.From(samples.Select(item => item.Pm10));
        Statistics numberPm05 = Statistics.From(samples.Select(item => item.NumberPm05));
        Statistics numberPm1 = Statistics.From(samples.Select(item => item.NumberPm1));
        Statistics numberPm25 = Statistics.From(samples.Select(item => item.NumberPm25));
        Statistics numberPm4 = Statistics.From(samples.Select(item => item.NumberPm4));
        Statistics numberPm10 = Statistics.From(samples.Select(item => item.NumberPm10));
        Statistics particleSize = Statistics.From(samples.Select(item => item.TypicalParticleSize));
        Statistics batteryVoltage = Statistics.From(samples.Select(item => item.BatteryVoltage));

        int sht40Ok = samples.Count(item => IsOk(item.Sht40Status));
        int bmp280Ok = samples.Count(item => IsOk(item.Bmp280Status));
        int sps30Ok = samples.Count(item => IsOk(item.Sps30Status));
        int sps30Wait = samples.Count(item => IsStatus(item.Sps30Status, nameof(SensorErrorCode.Timeout)));
        int sps30BatterySkipped = samples.Count(item => IsStatus(item.Sps30Status, nameof(SensorErrorCode.DisabledOnBattery)));

        measurement.MeasuredAt = intervalEnd;
        measurement.TemperatureCelsius = temperature.Mean;
        measurement.HumidityPercent = humidity.Mean;
        measurement.PressureHpa = pressure.Mean;
        measurement.Pm1 = pm1.Mean;
        measurement.Pm25 = pm25.Mean;
        measurement.Pm4 = pm4.Mean;
        measurement.Pm10 = pm10.Mean;
        measurement.NumberPm05 = numberPm05.Mean;
        measurement.NumberPm1 = numberPm1.Mean;
        measurement.NumberPm25 = numberPm25.Mean;
        measurement.NumberPm4 = numberPm4.Mean;
        measurement.NumberPm10 = numberPm10.Mean;
        measurement.TypicalParticleSize = particleSize.Mean;
        measurement.BatteryVoltage = batteryVoltage.Mean;
        measurement.PowerSource = samples.Any(item => string.Equals(item.PowerSource, "BAT", StringComparison.OrdinalIgnoreCase))
            ? "BAT"
            : "SRC";
        measurement.ExpectedSampleCount = ExpectedSampleCount;
        measurement.ReceivedSampleCount = samples.Count;
        measurement.Sht40OkCount = sht40Ok;
        measurement.Sht40ErrorCount = samples.Count - sht40Ok;
        measurement.Bmp280OkCount = bmp280Ok;
        measurement.Bmp280ErrorCount = samples.Count - bmp280Ok;
        measurement.Sps30OkCount = sps30Ok;
        measurement.Sps30WaitCount = sps30Wait;
        measurement.Sps30BatterySkippedCount = sps30BatterySkipped;
        measurement.Sps30ErrorCount = samples.Count - sps30Ok - sps30Wait - sps30BatterySkipped;
        measurement.TemperatureMin = temperature.Minimum;
        measurement.TemperatureMax = temperature.Maximum;
        measurement.TemperatureStdDev = temperature.StandardDeviation;
        measurement.HumidityMin = humidity.Minimum;
        measurement.HumidityMax = humidity.Maximum;
        measurement.HumidityStdDev = humidity.StandardDeviation;
        measurement.PressureMin = pressure.Minimum;
        measurement.PressureMax = pressure.Maximum;
        measurement.PressureStdDev = pressure.StandardDeviation;
        measurement.Pm25Min = pm25.Minimum;
        measurement.Pm25Max = pm25.Maximum;
        measurement.Pm25StdDev = pm25.StandardDeviation;
        measurement.Pm10Min = pm10.Minimum;
        measurement.Pm10Max = pm10.Maximum;
        measurement.Pm10StdDev = pm10.StandardDeviation;
        measurement.Status = ResolveStatus(measurement);
    }

    private static string ResolveStatus(Measurement measurement)
    {
        if (measurement.Sht40ErrorCount > 0) return nameof(MeasurementStatusCode.Sht40ReadFailed);
        if (measurement.Bmp280ErrorCount > 0) return nameof(MeasurementStatusCode.Bmp280ReadFailed);
        if (measurement.Sps30ErrorCount > 0) return nameof(MeasurementStatusCode.Sps30ReadFailed);
        if (measurement.Sps30BatterySkippedCount > 0) return nameof(MeasurementStatusCode.Sps30DisabledOnBattery);
        if (string.Equals(measurement.PowerSource, "BAT", StringComparison.OrdinalIgnoreCase)) return nameof(MeasurementStatusCode.BackupPowerActive);
        if (measurement.ReceivedSampleCount < ExpectedSampleCount / 2) return nameof(MeasurementStatusCode.InsufficientSamples);
        return nameof(MeasurementStatusCode.Ok);
    }

    /// <summary>
    /// Stores quality flags; channels and checks are created on first use and a check
    /// switched off in <c>QualityChecks.Enabled</c> is skipped. Returns the number of stored flags.
    /// </summary>
    private async Task<int> AddQualityFlagsAsync(
        Measurement measurement,
        IReadOnlyList<QualityFlagCandidate> flags,
        CancellationToken ct)
    {
        Dictionary<string, SensorChannel> channels = new(StringComparer.OrdinalIgnoreCase);
        Dictionary<string, QualityCheck> checks = new(StringComparer.OrdinalIgnoreCase);
        var remaining = measurement.QualityFlags.ToDictionary(f => (f.SensorChannel.Code, f.QualityCheck.Code));
        int stored = 0;

        foreach (QualityFlagCandidate flag in flags)
        {
            if (!checks.TryGetValue(flag.CheckCode, out QualityCheck? check))
            {
                check = await dbContext.QualityChecks.SingleOrDefaultAsync(item => item.Code == flag.CheckCode, ct);
                if (check is null)
                {
                    check = new QualityCheck
                    {
                        Code = flag.CheckCode,
                        Name = flag.CheckCode,
                        Description = QualityCatalog.DescribeCheck(flag.CheckCode),
                        DefaultSeverity = flag.Severity,
                        Enabled = true
                    };
                    dbContext.QualityChecks.Add(check);
                }

                checks.Add(flag.CheckCode, check);
            }

            if (!check.Enabled)
            {
                continue;
            }

            if (!channels.TryGetValue(flag.ChannelCode, out SensorChannel? channel))
            {
                channel = await dbContext.SensorChannels.SingleOrDefaultAsync(item => item.Code == flag.ChannelCode, ct);
                if (channel is null)
                {
                    (string name, string unit) = QualityCatalog.DescribeChannel(flag.ChannelCode);
                    channel = new SensorChannel { Code = flag.ChannelCode, Name = name, Unit = unit };
                    dbContext.SensorChannels.Add(channel);
                }

                channels.Add(flag.ChannelCode, channel);
            }

            if (remaining.Remove((channel.Code, check.Code), out var existing))
            {
                existing.Message = flag.Message;
                existing.Severity = flag.Severity;
                stored++;
                continue;
            }

            dbContext.MeasurementQualityFlags.Add(new MeasurementQualityFlag
            {
                Measurement = measurement,
                SensorChannel = channel,
                QualityCheck = check,
                Severity = flag.Severity,
                Message = flag.Message,
                CreatedAt = DateTimeOffset.UtcNow
            });
            stored++;
        }

        dbContext.MeasurementQualityFlags.RemoveRange(remaining.Values);
        return stored;
    }

    private static bool IsOk(string value)
        => IsStatus(value, "OK") || IsStatus(value, nameof(SensorErrorCode.None));

    private static bool IsStatus(string value, string expected)
        => string.Equals(value, expected, StringComparison.OrdinalIgnoreCase);

    internal static DateTimeOffset AlignIntervalStart(DateTimeOffset value)
    {
        long ticks = value.ToUniversalTime().Ticks;
        long intervalTicks = Interval.Ticks;
        return new DateTimeOffset(ticks - (ticks % intervalTicks), TimeSpan.Zero);
    }

    private static long CreateSequenceNumber(DateTimeOffset timestamp)
        => long.Parse(timestamp.UtcDateTime.ToString("yyyyMMddHHmmss", CultureInfo.InvariantCulture), CultureInfo.InvariantCulture);

    private sealed class Statistics
    {
        public double? Mean { get; private init; }
        public double? Minimum { get; private init; }
        public double? Maximum { get; private init; }
        public double? StandardDeviation { get; private init; }

        public static Statistics From(IEnumerable<double?> source)
        {
            double[] values = source.Where(value => value.HasValue).Select(value => value!.Value).ToArray();
            if (values.Length == 0) return new Statistics();

            // Sample standard deviation (Bessel correction, n - 1); 0 for a single value.
            double mean = values.Average();
            double variance = values.Length < 2
                ? 0
                : values.Sum(value => (value - mean) * (value - mean)) / (values.Length - 1);

            return new Statistics
            {
                Mean = mean,
                Minimum = values.Min(),
                Maximum = values.Max(),
                StandardDeviation = Math.Sqrt(variance)
            };
        }
    }
}

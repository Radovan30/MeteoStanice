using System.Collections.Concurrent;
using MeteoStanice.Contracts.Events;
using MeteoStanice.Contracts.Measurements;
using MeteoStanice.Contracts.Samples;
using MeteoStanice.Contracts.Stations;
using MeteoStanice.Web.Options;
using Microsoft.AspNetCore.SignalR.Client;
using Microsoft.Extensions.Options;

namespace MeteoStanice.Web.Services;

/// <summary>Aktualni stav jedne stanice pro stranku Monitoring.</summary>
public sealed class StationSnapshot
{
    public required StationDto Station { get; init; }
    public required int Index { get; init; }
    public StationAvailabilityDto? Availability { get; init; }
    public SensorSampleDto? Live { get; init; }
    public MeasurementDto? Aggregate { get; init; }
    public IReadOnlyList<DeviceEventDto> RecentEvents { get; init; } = [];
}

/// <summary>
/// Jedno sdilene spojeni na API pro vsechny prohlizece: posledni 10s vzorky se nacitaji kazdych
/// LivePollSeconds (API nema notifikaci o 10s vzorcich), 10min agregaty prichazeji zive pres SignalR hub
/// /hubs/meteo a zalozne se nacitaji kazdych 5 min. Stranky se prihlasi k udalosti <see cref="Changed"/>.
/// </summary>
public sealed class LiveUpdates(
    IServiceScopeFactory scopeFactory,
    IOptions<WebOptions> options,
    ILogger<LiveUpdates> logger) : BackgroundService
{
    private static readonly TimeSpan SlowRefresh = TimeSpan.FromMinutes(5);
    private static readonly TimeSpan EventRefresh = TimeSpan.FromMinutes(1);
    private static readonly TimeSpan HubRetry = TimeSpan.FromSeconds(30);

    private readonly ConcurrentDictionary<Guid, MeasurementDto> aggregates = new();
    private readonly ConcurrentDictionary<Guid, IReadOnlyList<DeviceEventDto>> events = new();
    private volatile IReadOnlyList<StationDto> stations = [];
    private volatile IReadOnlyList<SensorSampleDto> latestSamples = [];
    private volatile StationAvailabilityDto[] availability = [];
    private HubConnection? hub;
    private DateTimeOffset lastHubAttempt = DateTimeOffset.MinValue;
    private DateTimeOffset lastSlowRefresh = DateTimeOffset.MinValue;
    private DateTimeOffset lastEventRefresh = DateTimeOffset.MinValue;

    public event Action? Changed;

    public DateTimeOffset? LastSuccessfulPoll { get; private set; }

    public string? LastError { get; private set; }

    public bool HubConnected => hub?.State == HubConnectionState.Connected;

    public IReadOnlyList<StationDto> Stations => stations;

    public IReadOnlyList<StationSnapshot> Snapshots
    {
        get
        {
            IReadOnlyList<SensorSampleDto> samples = latestSamples;
            return stations
                .Where(station => station.IsActive)
                .Select((station, index) => new StationSnapshot
                {
                    Station = station,
                    Index = index,
                    Availability = availability.FirstOrDefault(a => a.StationGuid == station.StationGuid),
                    Live = samples.FirstOrDefault(sample => sample.StationGuid == station.StationGuid),
                    Aggregate = aggregates.GetValueOrDefault(station.StationGuid),
                    RecentEvents = events.GetValueOrDefault(station.StationGuid) ?? [],
                })
                .ToList();
        }
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        WebOptions settings = options.Value;
        hub = new HubConnectionBuilder()
            .WithUrl(new Uri(new Uri(settings.ApiBaseUrl), "hubs/meteo"))
            .WithAutomaticReconnect()
            .Build();
        hub.On<MeasurementDto>("measurementReceived", OnMeasurementReceived);
        hub.Reconnected += _ => { Raise(); return Task.CompletedTask; };
        hub.Closed += _ => { Raise(); return Task.CompletedTask; };

        using PeriodicTimer timer = new(TimeSpan.FromSeconds(Math.Max(2, settings.LivePollSeconds)));
        do
        {
            await PollAsync(stoppingToken);
            await EnsureHubAsync(stoppingToken);
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    public override async Task StopAsync(CancellationToken cancellationToken)
    {
        await base.StopAsync(cancellationToken);
        if (hub is not null)
        {
            await hub.DisposeAsync();
        }
    }

    private void OnMeasurementReceived(MeasurementDto measurement)
    {
        aggregates.AddOrUpdate(
            measurement.StationGuid,
            measurement,
            (_, current) => measurement.MeasuredAt >= current.MeasuredAt ? measurement : current);
        Raise();
    }

    private async Task PollAsync(CancellationToken ct)
    {
        try
        {
            using IServiceScope scope = scopeFactory.CreateScope();
            MeteoApiClient api = scope.ServiceProvider.GetRequiredService<MeteoApiClient>();
            DateTimeOffset now = DateTimeOffset.UtcNow;

            if (now - lastSlowRefresh >= SlowRefresh || stations.Count == 0)
            {
                stations = await api.GetStationsAsync(ct);
                foreach (StationDto station in stations.Where(item => item.IsActive))
                {
                    MeasurementDto? latest = (await api.GetRecentMeasurementsAsync(station.StationGuid, 1, ct)).FirstOrDefault();
                    if (latest is not null)
                    {
                        OnMeasurementReceivedQuiet(latest);
                    }
                }

                lastSlowRefresh = now;
            }

            if (now - lastEventRefresh >= EventRefresh)
            {
                foreach (StationDto station in stations.Where(item => item.IsActive))
                {
                    events[station.StationGuid] = await api.GetRecentEventsAsync(station.StationGuid, 20, ct);
                }

                lastEventRefresh = now;
            }

            latestSamples = await api.GetLatestSamplesAsync(ct);
            try
            {
                availability = await api.GetAvailabilityAsync(ct);
            }
            catch (Exception ex) when (!ct.IsCancellationRequested)
            {
                availability = [];
                logger.LogDebug(ex, "Availability endpoint unavailable");
            }
            LastSuccessfulPoll = now;
            LastError = null;
        }
        catch (Exception ex) when (!ct.IsCancellationRequested)
        {
            LastError = $"API není dostupné ({ex.Message}).";
            logger.LogWarning(ex, "Nacteni aktualnich dat z API selhalo.");
        }

        Raise();
    }

    private void OnMeasurementReceivedQuiet(MeasurementDto measurement)
        => aggregates.AddOrUpdate(
            measurement.StationGuid,
            measurement,
            (_, current) => measurement.MeasuredAt >= current.MeasuredAt ? measurement : current);

    private async Task EnsureHubAsync(CancellationToken ct)
    {
        if (hub is null || hub.State != HubConnectionState.Disconnected || DateTimeOffset.UtcNow - lastHubAttempt < HubRetry)
        {
            return;
        }

        lastHubAttempt = DateTimeOffset.UtcNow;
        try
        {
            await hub.StartAsync(ct);
            Raise();
        }
        catch (Exception ex) when (!ct.IsCancellationRequested)
        {
            logger.LogInformation("SignalR hub neni dostupny ({Message}), zkusim znovu za {Seconds} s.", ex.Message, HubRetry.TotalSeconds);
        }
    }

    private void Raise()
    {
        try
        {
            Changed?.Invoke();
        }
        catch (Exception ex)
        {
            logger.LogDebug(ex, "Obsluha zmeny dat selhala.");
        }
    }
}

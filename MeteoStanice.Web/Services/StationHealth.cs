using MeteoStanice.Contracts.Events;
using MeteoStanice.Web.Options;

namespace MeteoStanice.Web.Services;

public enum Health
{
    Ok = 0,
    Warning = 1,
    Error = 2,
    Offline = 3
}

public sealed record StationIssue(Health Severity, string Text);

public sealed record StationEvaluation(Health Health, IReadOnlyList<StationIssue> Issues)
{
    public string Label => Health switch
    {
        Health.Ok => "V POŘÁDKU",
        Health.Warning => "VAROVÁNÍ",
        Health.Error => "CHYBA",
        _ => "NEMĚŘÍ"
    };

    public string CssClass => Health switch
    {
        Health.Ok => "health-ok",
        Health.Warning => "health-warning",
        Health.Error => "health-error",
        _ => "health-offline"
    };
}

/// <summary>
/// Zjednodusene hodnoceni stavu stanice podle StationHealthEvaluator v Monitoru: aktualnost dat,
/// stav posledniho 10min agregatu, stav senzoru v poslednim 10s vzorku, baterie a nedavne chyby z firmwaru.
/// Serverová varování se vztahují pouze k poslednímu agregátu.
/// </summary>
public static class StationHealthEvaluator
{
    public static StationEvaluation Evaluate(StationSnapshot snapshot, WebOptions options, DateTimeOffset now)
    {
        List<StationIssue> issues = [];
        TimeSpan? liveAge = snapshot.Live is null ? null : now - snapshot.Live.MeasuredAt;
        TimeSpan? aggregateAge = snapshot.Aggregate is null ? null : now - snapshot.Aggregate.MeasuredAt;

        bool liveMissing = liveAge is null || liveAge.Value.TotalSeconds > options.LiveOfflineAfterSeconds;
        bool aggregateMissing = aggregateAge is null || aggregateAge.Value.TotalMinutes > options.AggregateOfflineMinutes;
        if (liveMissing && aggregateMissing)
        {
            string since = liveAge is { } age ? $" (poslední vzorek před {TimeDisplay.Age(age)})" : string.Empty;
            issues.Add(new(Health.Offline, $"Chybí aktuální měření{since}."));
            return new(Health.Offline, issues);
        }

        if (snapshot.Availability is { } status && now - status.CheckedAt <= TimeSpan.FromSeconds(90))
        {
            if (status.Stale && (snapshot.Live is null || snapshot.Live.MeasuredAt <= status.CheckedAt.AddSeconds(-120)))
                issues.Add(new(Health.Warning, "Server nemá čerstvé měření déle než 120 s. Příčina zatím není známá."));
            if (status.Warnings.Length > 0 && status.IntervalEnd == snapshot.Aggregate?.MeasuredAt)
                issues.Add(new(Health.Warning, "Poslední agregát obsahuje varování."));
        }

        if (liveMissing)
        {
            issues.Add(new(Health.Warning, "Chybí aktuální 10s vzorky, zobrazují se hodnoty z 10min průměru."));
        }

        if (liveAge is { } future && future < TimeSpan.FromMinutes(-5))
        {
            issues.Add(new(Health.Warning, "Čas měření je v budoucnosti – zkontrolujte synchronizaci času (NTP)."));
        }

        if (snapshot.Live is { } live && !liveMissing)
        {
            AddSensor(issues, "SHT40", live.Sht40Status);
            AddSensor(issues, "BMP280", live.Bmp280Status);
            AddSensor(issues, "SPS30", live.Sps30Status);
            if (live.BatteryLow || live.PowerSource.Equals("BAT", StringComparison.OrdinalIgnoreCase))
            {
                string voltage = live.BatteryVoltage is { } v ? $" ({Measures.Format(v, 2)} V)" : string.Empty;
                issues.Add(new(Health.Warning, $"Napájení z baterie{voltage} – hodnoty mohou být ovlivněné."));
            }
        }

        if (snapshot.Aggregate is { } aggregate && !aggregateMissing)
        {
            switch (aggregate.Status)
            {
                case "":
                case "Ok":
                    break;
                case "InsufficientSamples":
                    issues.Add(new(Health.Warning, "Poslední 10min interval měl nedostatek platných vzorků."));
                    break;
                case "Sht40ReadFailed":
                    issues.Add(new(Health.Error, "Chyba čtení SHT40 (teplota a vlhkost)."));
                    break;
                case "Bmp280ReadFailed":
                    issues.Add(new(Health.Error, "Chyba čtení BMP280 (tlak)."));
                    break;
                case "Sps30ReadFailed":
                    issues.Add(new(Health.Error, "Chyba čtení SPS30 – koncentrace částic nejsou spolehlivé."));
                    break;
                case "BackupPowerActive":
                    issues.Add(new(Health.Warning, "V posledním intervalu hlášeno napájení z baterie."));
                    break;
                case "Sps30DisabledOnBattery":
                    issues.Add(new(Health.Warning, "Běh na baterii – SPS30 je vypnutý, PM se neměří."));
                    break;
                default:
                    issues.Add(new(Health.Warning, $"Neznámý stav intervalu z firmwaru: {aggregate.Status}"));
                    break;
            }
        }

        foreach (DeviceEventDto deviceEvent in snapshot.RecentEvents
                     .Where(item => now - item.OccurredAt <= TimeSpan.FromMinutes(options.RecentEventMinutes)
                                    && now - item.OccurredAt >= TimeSpan.FromMinutes(-5)
                                    && item.Severity is "Error" or "Critical")
                     .Take(3))
        {
            string text = string.IsNullOrWhiteSpace(deviceEvent.Message) ? deviceEvent.Code : deviceEvent.Message;
            issues.Add(new(Health.Warning, $"Událost firmwaru ({TimeDisplay.Age(now - deviceEvent.OccurredAt)}): {text}"));
        }

        Health health = issues.Count == 0 ? Health.Ok : issues.Max(issue => issue.Severity);
        return new(health, issues.OrderByDescending(issue => issue.Severity).ToList());
    }

    private static void AddSensor(List<StationIssue> issues, string sensor, string? status)
    {
        if (!Measures.SensorOk(status))
        {
            string hint = sensor == "SPS30" && status == "Timeout" ? " (po startu senzor nabíhá)" : string.Empty;
            issues.Add(new(Health.Warning, $"{sensor} v posledním 10s vzorku: {status}{hint}."));
        }
    }
}

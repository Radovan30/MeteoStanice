using MeteoStanice.Web.Options;
using Microsoft.Extensions.Options;

namespace MeteoStanice.Web.Services;

/// <summary>
/// Prevod casu na mistni cas stanic (Europe/Prague) nezavisle na casovem pasmu serveru.
/// </summary>
public sealed class TimeDisplay
{
    private readonly TimeZoneInfo zone;

    public TimeDisplay(IOptions<WebOptions> options)
    {
        try
        {
            zone = TimeZoneInfo.FindSystemTimeZoneById(options.Value.TimeZone);
        }
        catch (Exception ex) when (ex is TimeZoneNotFoundException or InvalidTimeZoneException)
        {
            zone = TimeZoneInfo.Local;
        }
    }

    public DateTimeOffset ToLocal(DateTimeOffset value) => TimeZoneInfo.ConvertTime(value, zone);

    /// <summary>Mistni cas bez pasma (pro vstup datetime-local) na okamzik.</summary>
    public DateTimeOffset FromLocal(DateTime local)
    {
        DateTime unspecified = DateTime.SpecifyKind(local, DateTimeKind.Unspecified);
        return new DateTimeOffset(unspecified, zone.GetUtcOffset(unspecified));
    }

    public DateTimeOffset[] LocalChoices(DateTime? local)
    {
        if (local is null) return [];
        var clock = DateTime.SpecifyKind(local.Value, DateTimeKind.Unspecified);
        return zone.IsAmbiguousTime(clock)
            ? zone.GetAmbiguousTimeOffsets(clock).Select(offset => new DateTimeOffset(clock, offset)).Order().ToArray()
            : [];
    }

    public DateTimeOffset Resolve(DateTime local, DateTimeOffset? previous)
    {
        if (previous is { } value)
        {
            var old = ToLocal(value);
            if (old.DateTime == local) return value;
            foreach (var choice in LocalChoices(local))
                if (choice.Offset == old.Offset) return choice;
        }
        return FromLocal(local);
    }

    public DateTime NowLocal() => ToLocal(DateTimeOffset.UtcNow).DateTime;

    public string Time(DateTimeOffset value) => ToLocal(value).ToString("HH:mm:ss", Measures.Czech);

    public string Full(DateTimeOffset value) => ToLocal(value).ToString("d. M. yyyy HH:mm", Measures.Czech);

    public string Short(DateTimeOffset value) => ToLocal(value).ToString("d. M. HH:mm", Measures.Czech);

    public static string Age(TimeSpan age)
    {
        if (age.TotalSeconds < 0)
        {
            return "v budoucnosti";
        }

        if (age.TotalMinutes < 1)
        {
            return $"{(int)age.TotalSeconds} s";
        }

        if (age.TotalHours < 1)
        {
            return $"{(int)age.TotalMinutes} min";
        }

        if (age.TotalDays < 1)
        {
            return age.Minutes == 0 ? $"{(int)age.TotalHours} h" : $"{(int)age.TotalHours} h {age.Minutes} min";
        }

        return $"{(int)age.TotalDays} d {age.Hours} h";
    }

    public static string Duration(TimeSpan duration)
    {
        if (duration.TotalMinutes < 1)
        {
            return $"{Math.Max(0, (int)Math.Round(duration.TotalSeconds))} s";
        }

        if (duration.TotalHours < 1)
        {
            return $"{(int)Math.Round(duration.TotalMinutes)} min";
        }

        return duration.Minutes == 0 ? $"{(int)duration.TotalHours} h" : $"{(int)duration.TotalHours} h {duration.Minutes} min";
    }
}

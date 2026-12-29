using MeteoStanice.Contracts.Annotations;

namespace MeteoStanice.Web.Services;

public static class Journal
{
    public static string Category(string code) => code switch
    {
        AnnotationCategories.Maintenance => "Servis a výměna senzoru",
        AnnotationCategories.Cleaning => "Čištění",
        AnnotationCategories.Calibration => "Kalibrace",
        AnnotationCategories.FirmwareUpdate => "Aktualizace firmwaru",
        AnnotationCategories.PowerIntervention => "Napájení",
        AnnotationCategories.NetworkIntervention => "Síť a server",
        AnnotationCategories.Colocation => "Společné měření",
        AnnotationCategories.Placement => "Umístění",
        AnnotationCategories.Relocation => "Přemístění",
        AnnotationCategories.EnvironmentalEvent => "Změna prostředí",
        AnnotationCategories.SensorFault => "Porucha senzoru",
        AnnotationCategories.InducedAnomaly => "Vyvolaná anomálie",
        AnnotationCategories.Other => "Ostatní",
        _ => code
    };

    public static string Station(StationAnnotationDto entry) =>
        entry.StationGuid is null ? "Všechny stanice" : entry.StationCode;

    public static string Time(TimeDisplay times, DateTimeOffset from, DateTimeOffset? to)
    {
        var start = times.ToLocal(from);
        string text = start.ToString("d. M. yyyy HH:mm:ss", Measures.Czech);
        if (to is null) return text + " – dosud";
        if (to == from) return text;
        var end = times.ToLocal(to.Value);
        return text + " – " + end.ToString(start.Date == end.Date ? "HH:mm:ss" : "d. M. yyyy HH:mm:ss", Measures.Czech);
    }

    public sealed record ChartEntry(StationAnnotationDto Source, DateTimeOffset StartsAt, DateTimeOffset? EndsAt, string Title)
    {
        public (Guid, DateTimeOffset) Key => (Source.Id, StartsAt);
        public bool Overlaps(DateTimeOffset from, DateTimeOffset to)
            => StartsAt < to && (EndsAt is null || EndsAt >= from);
    }

    public static IEnumerable<ChartEntry> ForChart(StationAnnotationDto entry)
    {
        // Kolokace popisuje podmínky měření. Do obou grafů patří pouze její hranice.
        if (entry.Category == AnnotationCategories.Colocation)
        {
            yield return new(entry, entry.StartsAt, entry.StartsAt, $"Začátek kolokace · {entry.Title}");
            if (entry.EndsAt is { } end && end > entry.StartsAt)
                yield return new(entry, end, end, $"Konec kolokace · {entry.Title}");
            yield break;
        }
        yield return new(entry, entry.StartsAt, entry.EndsAt, entry.Title);
    }
}

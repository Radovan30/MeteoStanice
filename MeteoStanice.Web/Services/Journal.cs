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

    public static bool Overlaps(StationAnnotationDto entry, DateTimeOffset from, DateTimeOffset to)
        => entry.StartsAt < to && (entry.EndsAt is null || entry.EndsAt >= from);
}

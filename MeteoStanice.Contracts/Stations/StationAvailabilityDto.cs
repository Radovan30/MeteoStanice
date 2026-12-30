namespace MeteoStanice.Contracts.Stations;

public sealed record StationAvailabilityDto(Guid StationGuid, DateTimeOffset CheckedAt,
    DateTimeOffset? LastSample, bool Stale, DateTimeOffset? IntervalEnd, string[] Warnings, string[] Skipped);

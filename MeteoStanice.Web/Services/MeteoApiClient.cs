using System.Net.Http.Json;
using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Contracts.Annotations;
using MeteoStanice.Contracts.Events;
using MeteoStanice.Contracts.Measurements;
using MeteoStanice.Contracts.Samples;
using MeteoStanice.Contracts.Stations;

namespace MeteoStanice.Web.Services;

/// <summary>
/// Klient REST API MeteoStanice.Api.
/// </summary>
public sealed class MeteoApiClient(HttpClient http)
{
    public async Task<StationAvailabilityDto[]> GetAvailabilityAsync(CancellationToken ct)
        => await http.GetFromJsonAsync<StationAvailabilityDto[]>("api/stations/availability", ct) ?? [];

    public async Task<List<AnalysisQualityFlagDto>> GetQualityHistoryAsync(DateTimeOffset from, DateTimeOffset to, CancellationToken ct)
        => await http.GetFromJsonAsync<List<AnalysisQualityFlagDto>>(
            $"api/quality-flags?from={Q(from)}&to={Q(to)}", ct) ?? [];

    private const int PageSize = 1000;

    /// <summary>Pojistka proti nechtene velkym dotazum: 60 stranek = 60 000 vzorku (asi 7 dni jedne stanice).</summary>
    private const int MaxPages = 60;

    public async Task<List<StationDto>> GetStationsAsync(CancellationToken ct)
        => await http.GetFromJsonAsync<List<StationDto>>("api/stations", ct) ?? [];

    public async Task<List<SensorSampleDto>> GetLatestSamplesAsync(CancellationToken ct)
        => await http.GetFromJsonAsync<List<SensorSampleDto>>("api/samples/latest", ct) ?? [];

    public async Task<List<MeasurementDto>> GetRecentMeasurementsAsync(Guid stationGuid, int take, CancellationToken ct)
        => await http.GetFromJsonAsync<List<MeasurementDto>>($"api/measurements/{stationGuid}/recent?take={take}", ct) ?? [];

    /// <summary>10min agregaty za obdobi (endpoint GET /api/measurements/{guid}?from&amp;to), vzestupne podle casu.</summary>
    public async Task<List<MeasurementDto>> GetMeasurementsAsync(Guid stationGuid, DateTimeOffset from, DateTimeOffset to, CancellationToken ct)
    {
        List<MeasurementDto> items = await http.GetFromJsonAsync<List<MeasurementDto>>(
            $"api/measurements/{stationGuid}?from={Q(from)}&to={Q(to)}", ct) ?? [];
        return items.OrderBy(item => item.MeasuredAt).ToList();
    }

    public async Task<List<DeviceEventDto>> GetRecentEventsAsync(Guid stationGuid, int take, CancellationToken ct)
        => await http.GetFromJsonAsync<List<DeviceEventDto>>($"api/events/{stationGuid}/recent?take={take}", ct) ?? [];

    /// <summary>Vsechny 10s vzorky stanice za obdobi, vzestupne podle casu mereni (strankovane po 1000).</summary>
    public async Task<List<SensorSampleDto>> GetSamplesAsync(Guid stationGuid, DateTimeOffset from, DateTimeOffset to, CancellationToken ct)
    {
        List<SensorSampleDto> all = [];
        for (int page = 1; page <= MaxPages; page++)
        {
            ct.ThrowIfCancellationRequested();
            SensorSamplePageDto? result = await http.GetFromJsonAsync<SensorSamplePageDto>(
                $"api/samples?stationGuid={stationGuid}&from={Q(from)}&to={Q(to)}&page={page}&pageSize={PageSize}", ct);
            if (result is null || result.Items.Count == 0)
            {
                break;
            }

            all.AddRange(result.Items);
            if (all.Count >= result.TotalCount || result.Items.Count < PageSize)
            {
                break;
            }
        }

        return all.OrderBy(item => item.MeasuredAt).ToList();
    }

    /// <summary>Vyhodnoceni obdobi (GET /api/analysis). Pri chybe vraci text odpovedi API.</summary>
    public async Task<(AnalysisResultDto? Result, string? Error)> GetAnalysisAsync(
        DateTimeOffset from, DateTimeOffset to, IEnumerable<string> stationCodes, CancellationToken ct,
        string model = ModelModes.Default)
    {
        string stations = string.Concat(stationCodes.Select(code => $"&stanice={Uri.EscapeDataString(code)}"));
        using HttpResponseMessage response = await http.GetAsync($"api/analysis?od={Q(from)}&do={Q(to)}&model={Uri.EscapeDataString(model)}{stations}", ct);
        if (!response.IsSuccessStatusCode)
        {
            string body = await response.Content.ReadAsStringAsync(ct);
            return (null, string.IsNullOrWhiteSpace(body)
                ? $"API vrátilo chybu {(int)response.StatusCode}."
                : body.Trim().Trim('"'));
        }

        return (await response.Content.ReadFromJsonAsync<AnalysisResultDto>(ct), null);
    }

    public async Task<List<StationAnnotationDto>> GetJournalAsync(DateTimeOffset from, DateTimeOffset to, CancellationToken ct)
        => await http.GetFromJsonAsync<List<StationAnnotationDto>>($"api/annotations?from={Q(from)}&to={Q(to)}", ct) ?? [];

    public async Task<List<StationAnnotationDto>> GetJournalAsync(CancellationToken ct)
        => await http.GetFromJsonAsync<List<StationAnnotationDto>>("api/annotations", ct) ?? [];

    public Task<string?> SaveJournalEntryAsync(StationAnnotationDto? original, StationAnnotationRequest entry,
        string password, CancellationToken ct)
        => WriteJournalAsync(original is null ? HttpMethod.Post : HttpMethod.Put, original, entry, password, ct);

    public Task<string?> DeleteJournalEntryAsync(StationAnnotationDto original, string password, CancellationToken ct)
        => WriteJournalAsync(HttpMethod.Delete, original, null, password, ct);

    private async Task<string?> WriteJournalAsync(HttpMethod method, StationAnnotationDto? original,
        StationAnnotationRequest? entry, string password, CancellationToken ct)
    {
        bool admin = original?.IsAnomaly == true || entry?.IsAnomaly == true;
        var path = admin ? "api/annotations" : "api/annotations/journal";
        if (original is not null)
            path += $"/{original.Id}?version={Q(original.UpdatedAt ?? original.CreatedAt)}";
        else if (!admin && entry?.EndsAt is null)
            path += "?ongoing=true";
        using var request = new HttpRequestMessage(method, path);
        if (entry is not null) request.Content = JsonContent.Create(entry);
        request.Headers.Add(admin ? "X-Admin-Key" : "X-Journal-Password", password);
        using var response = await http.SendAsync(request, ct);
        if (response.IsSuccessStatusCode) return null;
        return response.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => admin ? "Nesprávný administrátorský klíč." : "Nesprávné heslo deníku.",
            System.Net.HttpStatusCode.Forbidden => admin ? "Na serveru není nastaven administrátorský klíč."
                : "Zápis není povolen. Obnovte deník a zkontrolujte nastavení hesla v API.",
            System.Net.HttpStatusCode.Conflict => "Záznam se mezitím změnil. Zavřete formulář a obnovte deník.",
            System.Net.HttpStatusCode.TooManyRequests => "Příliš mnoho pokusů. Zkuste to za minutu.",
            System.Net.HttpStatusCode.BadRequest => "Zkontrolujte stanici, čas a název zásahu.",
            System.Net.HttpStatusCode.NotFound => "Záznam už neexistuje nebo server potřebuje aktualizovat API.",
            _ => "Zápis se nepodařilo potvrdit. Před opakováním zkontrolujte deník."
        };
    }

    private static string Q(DateTimeOffset value) => Uri.EscapeDataString(value.ToUniversalTime().ToString("O"));
}

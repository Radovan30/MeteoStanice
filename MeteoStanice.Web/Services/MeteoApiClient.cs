using System.Net.Http.Json;
using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Contracts.Events;
using MeteoStanice.Contracts.Measurements;
using MeteoStanice.Contracts.Samples;
using MeteoStanice.Contracts.Stations;

namespace MeteoStanice.Web.Services;

/// <summary>
/// Klient REST API MeteoStanice.Api. Web cte pouze GET endpointy (bez klice).
/// </summary>
public sealed class MeteoApiClient(HttpClient http)
{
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
        DateTimeOffset from, DateTimeOffset to, IEnumerable<string> stationCodes, CancellationToken ct)
    {
        string stations = string.Concat(stationCodes.Select(code => $"&stanice={Uri.EscapeDataString(code)}"));
        using HttpResponseMessage response = await http.GetAsync($"api/analysis?od={Q(from)}&do={Q(to)}{stations}", ct);
        if (!response.IsSuccessStatusCode)
        {
            string body = await response.Content.ReadAsStringAsync(ct);
            return (null, string.IsNullOrWhiteSpace(body)
                ? $"API vrátilo chybu {(int)response.StatusCode}."
                : body.Trim().Trim('"'));
        }

        return (await response.Content.ReadFromJsonAsync<AnalysisResultDto>(ct), null);
    }

    private static string Q(DateTimeOffset value) => Uri.EscapeDataString(value.ToUniversalTime().ToString("O"));
}

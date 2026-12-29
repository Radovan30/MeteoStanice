using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using MeteoStanice.Api.Security;
using MeteoStanice.Contracts.Annotations;
using MeteoStanice.Data;
using MeteoStanice.Data.Entities;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.EntityFrameworkCore;

namespace MeteoStanice.Api.Controllers;

/// <summary>
/// Intervention log and reference annotations. The journal password is restricted
/// to ordinary entries. Reference anomalies require the separate administrator key.
/// </summary>
[ApiController]
[Route("api/annotations")]
public sealed class AnnotationsController(MeteoDbContext dbContext, IConfiguration configuration) : ControllerBase
{
    /// <summary>
    /// Returns annotations overlapping the time range, optionally for one station
    /// (annotations valid for all stations are always included).
    /// </summary>
    [HttpGet]
    public async Task<ActionResult<IReadOnlyList<StationAnnotationDto>>> Get(
        Guid? stationGuid = null,
        DateTimeOffset? from = null,
        DateTimeOffset? to = null,
        CancellationToken ct = default)
    {
        List<StationAnnotation> items = await Query(stationGuid, from, to).ToListAsync(ct);
        return items.Select(Map).ToList();
    }

    /// <summary>
    /// Allowed categories.
    /// </summary>
    [HttpGet("categories")]
    public ActionResult<IReadOnlyList<string>> GetCategories() => Ok(AnnotationCategories.All);

    /// <summary>
    /// Exports annotations as CSV for the analysis (ground truth for detector evaluation).
    /// </summary>
    [HttpGet("export.csv")]
    public async Task ExportCsv(
        Guid? stationGuid = null,
        DateTimeOffset? from = null,
        DateTimeOffset? to = null,
        CancellationToken ct = default)
    {
        List<StationAnnotation> items = await Query(stationGuid, from, to).ToListAsync(ct);
        Response.ContentType = "text/csv; charset=utf-8";
        Response.Headers.ContentDisposition =
            $"attachment; filename=meteostanice-annotations-{DateTime.UtcNow:yyyyMMdd-HHmmss}.csv";

        await using StreamWriter writer = new(Response.Body, new UTF8Encoding(false), 16 * 1024, leaveOpen: true);
        await writer.WriteLineAsync("Id,StationCode,StartsAtUtc,EndsAtUtc,Category,IsAnomaly,AffectedChannels,Title,Description,Author".AsMemory(), ct);
        foreach (StationAnnotation item in items)
        {
            await writer.WriteLineAsync(string.Join(",",
                Csv(item.Id.ToString()),
                Csv(item.Station?.StationCode ?? string.Empty),
                Csv(item.StartsAt.UtcDateTime.ToString("O", CultureInfo.InvariantCulture)),
                Csv(item.EndsAt?.UtcDateTime.ToString("O", CultureInfo.InvariantCulture)),
                Csv(item.Category),
                item.IsAnomaly ? "true" : "false",
                Csv(item.AffectedChannels),
                Csv(item.Title),
                Csv(item.Description),
                Csv(item.Author)).AsMemory(), ct);
        }

        await writer.FlushAsync(ct);
    }

    [HttpPost]
    [AdminApiKey]
    public Task<ActionResult<StationAnnotationDto>> Create(StationAnnotationRequest request, CancellationToken ct)
        => InsertAsync(request, ct);

    private ActionResult? CheckJournalAccess()
    {
        string? password = configuration["Journal:Password"];
        if (string.IsNullOrWhiteSpace(password))
        {
            return StatusCode(StatusCodes.Status403Forbidden);
        }

        if (!Request.Headers.TryGetValue("X-Journal-Password", out var submitted) || submitted.Count != 1
            || !CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(password), Encoding.UTF8.GetBytes(submitted.ToString())))
        {
            return Unauthorized();
        }

        return null;
    }

    [HttpPost("journal")]
    [EnableRateLimiting("journal")]
    public async Task<ActionResult<StationAnnotationDto>> AddJournalEntry(
        StationAnnotationRequest request, CancellationToken ct, bool ongoing = false)
    {
        if (CheckJournalAccess() is { } error) return error;
        request.IsAnomaly = false;
        if (!ongoing) request.EndsAt ??= request.StartsAt;
        return await InsertAsync(request, ct);
    }

    [HttpPut("journal/{id:guid}")]
    [EnableRateLimiting("journal")]
    public async Task<ActionResult<StationAnnotationDto>> EditJournalEntry(
        Guid id, StationAnnotationRequest request, DateTimeOffset version, CancellationToken ct)
    {
        if (CheckJournalAccess() is { } error) return error;
        request.IsAnomaly = false;
        return await UpdateAsync(id, request, version, journalOnly: true, ct);
    }

    [HttpDelete("journal/{id:guid}")]
    [EnableRateLimiting("journal")]
    public async Task<IActionResult> RemoveJournalEntry(Guid id, DateTimeOffset version, CancellationToken ct)
    {
        if (CheckJournalAccess() is { } error) return error;
        return await DeleteAsync(id, version, journalOnly: true, ct);
    }

    private async Task<ActionResult<StationAnnotationDto>> InsertAsync(StationAnnotationRequest request, CancellationToken ct)
    {
        StationAnnotation annotation = new() { CreatedAt = DatabaseNow() };
        ActionResult? error = await ApplyAsync(annotation, request, ct);
        if (error is not null)
        {
            return error;
        }

        dbContext.StationAnnotations.Add(annotation);
        await dbContext.SaveChangesAsync(ct);
        return CreatedAtAction(nameof(Get), new { }, Map(annotation));
    }

    [HttpPut("{id:guid}")]
    [AdminApiKey]
    public Task<ActionResult<StationAnnotationDto>> Update(Guid id, StationAnnotationRequest request,
        CancellationToken ct, DateTimeOffset? version = null)
        => UpdateAsync(id, request, version, journalOnly: false, ct);

    // Test the version and permission in the write itself, even if an administrator
    // has just promoted the record to a reference anomaly in a different window.
    private IQueryable<StationAnnotation> Writable(Guid id, DateTimeOffset? version, bool journalOnly)
    {
        var query = dbContext.StationAnnotations.Where(a => a.Id == id);
        if (journalOnly) query = query.Where(a => !a.IsAnomaly);
        if (version.HasValue)
        {
            var utc = version.Value.ToUniversalTime();
            query = query.Where(a => (a.UpdatedAt ?? a.CreatedAt) == utc);
        }
        return query;
    }

    private async Task<ActionResult<StationAnnotationDto>> UpdateAsync(Guid id, StationAnnotationRequest request,
        DateTimeOffset? version, bool journalOnly, CancellationToken ct)
    {
        var query = Writable(id, version, journalOnly);
        var annotation = await query.AsNoTracking().SingleOrDefaultAsync(ct);
        if (annotation is null) return await WriteFailureAsync(id, journalOnly, ct);
        ActionResult? error = await ApplyAsync(annotation, request, ct);
        if (error is not null)
        {
            return error;
        }

        annotation.UpdatedAt = DatabaseNow();
        int changed = await query.ExecuteUpdateAsync(set => set
            .SetProperty(a => a.StationId, annotation.StationId)
            .SetProperty(a => a.StartsAt, annotation.StartsAt)
            .SetProperty(a => a.EndsAt, annotation.EndsAt)
            .SetProperty(a => a.Category, annotation.Category)
            .SetProperty(a => a.Title, annotation.Title)
            .SetProperty(a => a.Description, annotation.Description)
            .SetProperty(a => a.AffectedChannels, annotation.AffectedChannels)
            .SetProperty(a => a.IsAnomaly, annotation.IsAnomaly)
            .SetProperty(a => a.Author, annotation.Author)
            .SetProperty(a => a.UpdatedAt, annotation.UpdatedAt), ct);
        if (changed == 0) return await WriteFailureAsync(id, journalOnly, ct);
        return Map(annotation);
    }

    [HttpDelete("{id:guid}")]
    [AdminApiKey]
    public Task<IActionResult> Delete(Guid id, CancellationToken ct, DateTimeOffset? version = null)
        => DeleteAsync(id, version, journalOnly: false, ct);

    private async Task<IActionResult> DeleteAsync(Guid id, DateTimeOffset? version, bool journalOnly, CancellationToken ct)
    {
        int deleted = await Writable(id, version, journalOnly).ExecuteDeleteAsync(ct);
        return deleted == 0 ? await WriteFailureAsync(id, journalOnly, ct) : NoContent();
    }

    private async Task<ActionResult> WriteFailureAsync(Guid id, bool journalOnly, CancellationToken ct)
    {
        bool? reference = await dbContext.StationAnnotations.Where(a => a.Id == id)
            .Select(a => (bool?)a.IsAnomaly).SingleOrDefaultAsync(ct);
        if (reference is null) return NotFound();
        if (journalOnly && reference.Value) return StatusCode(StatusCodes.Status403Forbidden);
        return Conflict();
    }

    private IQueryable<StationAnnotation> Query(Guid? stationGuid, DateTimeOffset? from, DateTimeOffset? to)
    {
        IQueryable<StationAnnotation> query = dbContext.StationAnnotations.AsNoTracking().Include(item => item.Station);
        if (stationGuid.HasValue)
        {
            query = query.Where(item => item.StationId == null || item.Station!.StationGuid == stationGuid.Value);
        }

        if (to.HasValue)
        {
            DateTimeOffset toUtc = to.Value.ToUniversalTime();
            query = query.Where(item => item.StartsAt < toUtc);
        }

        if (from.HasValue)
        {
            DateTimeOffset fromUtc = from.Value.ToUniversalTime();
            query = query.Where(item => item.EndsAt == null || item.EndsAt >= fromUtc);
        }

        return query.OrderBy(item => item.StartsAt);
    }

    private async Task<ActionResult?> ApplyAsync(StationAnnotation annotation, StationAnnotationRequest request, CancellationToken ct)
    {
        string category = AnnotationCategories.All.FirstOrDefault(item => string.Equals(item, request.Category?.Trim(), StringComparison.OrdinalIgnoreCase)) ?? string.Empty;
        if (category.Length == 0)
        {
            return BadRequest(new { message = "Unknown category.", allowed = AnnotationCategories.All });
        }

        if (request.StartsAt == default)
        {
            return BadRequest(new { message = "StartsAt is required." });
        }

        if (request.EndsAt.HasValue && request.EndsAt.Value < request.StartsAt)
        {
            return BadRequest(new { message = "EndsAt must not be earlier than StartsAt." });
        }

        if (string.IsNullOrWhiteSpace(request.Title))
        {
            return BadRequest(new { message = "Title is required." });
        }

        Station? station = null;
        if (request.StationGuid.HasValue)
        {
            station = await dbContext.Stations.SingleOrDefaultAsync(item => item.StationGuid == request.StationGuid.Value, ct);
            if (station is null)
            {
                return BadRequest(new { message = "Unknown station." });
            }
        }

        annotation.Station = station;
        annotation.StationId = station?.Id;
        annotation.StartsAt = request.StartsAt.ToUniversalTime();
        annotation.EndsAt = request.EndsAt?.ToUniversalTime();
        annotation.Category = category;
        annotation.Title = Truncate(request.Title, 160);
        annotation.Description = Truncate(request.Description, 2000);
        annotation.AffectedChannels = Truncate(request.AffectedChannels?.Replace(" ", string.Empty), 200);
        annotation.IsAnomaly = request.IsAnomaly ?? AnnotationCategories.IsAnomalyByDefault(category);
        annotation.Author = Truncate(request.Author, 80);
        return null;
    }

    private static DateTimeOffset DatabaseNow()
    {
        // The response must match the microsecond precision stored by PostgreSQL.
        var now = DateTimeOffset.UtcNow;
        return now.AddTicks(-(now.Ticks % 10));
    }

    private static StationAnnotationDto Map(StationAnnotation item)
        => new()
        {
            Id = item.Id,
            StationGuid = item.Station?.StationGuid,
            StationCode = item.Station?.StationCode ?? string.Empty,
            StartsAt = item.StartsAt,
            EndsAt = item.EndsAt,
            Category = item.Category,
            Title = item.Title,
            Description = item.Description,
            AffectedChannels = item.AffectedChannels,
            IsAnomaly = item.IsAnomaly,
            Author = item.Author,
            CreatedAt = item.CreatedAt,
            UpdatedAt = item.UpdatedAt
        };

    private static string Truncate(string? value, int maximumLength)
    {
        string text = value?.Trim() ?? string.Empty;
        return text.Length > maximumLength ? text[..maximumLength] : text;
    }

    private static string Csv(string? value)
        => $"\"{(value ?? string.Empty).Replace("\"", "\"\"")}\"";
}

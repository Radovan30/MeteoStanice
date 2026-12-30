using MeteoStanice.Api.Services;
using MeteoStanice.Contracts.Analysis;
using MeteoStanice.Data;
using Microsoft.AspNetCore.Mvc;

namespace MeteoStanice.Api.Controllers;

[ApiController]
[Route("api/quality-flags")]
public sealed class QualityHistoryController(MeteoDbContext db) : ControllerBase
{
    [HttpGet]
    public async Task<ActionResult<List<AnalysisQualityFlagDto>>> Get(
        [FromQuery] DateTimeOffset from, [FromQuery] DateTimeOffset to, CancellationToken ct)
    {
        if (from == default || to <= from || to - from > TimeSpan.FromDays(31))
            return BadRequest("Vyberte období v délce nejvýše 31 dnů.");
        return await QualityHistory.ReadAsync(db, from, to, null, ct);
    }
}

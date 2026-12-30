using MeteoStanice.Api.Services;
using MeteoStanice.Contracts.Analysis;
using Microsoft.AspNetCore.Mvc;

namespace MeteoStanice.Api.Controllers;

/// <summary>
/// Vyhodnoceni dat za zvolene obdobi: detektory D1-D5 a D7, zvolený model PM2,5
/// a urceni typu vady. Pouze cteni; vysledek se pocita na vyzadani a neuklada se.
/// </summary>
[ApiController]
[Route("api/[controller]")]
public sealed class AnalysisController(PeriodAnalysisService analysisService) : ControllerBase
{
    private static readonly TimeSpan MaxPeriod = TimeSpan.FromDays(31);

    /// <summary>
    /// Vyhodnoti obdobi [od, do) pro aktivni stanice nebo vybrane stanice.
    /// </summary>
    /// <param name="od">Zacatek obdobi (ISO 8601, napr. 2026-12-08T00:00:00Z).</param>
    /// <param name="do">Konec obdobi bez posledniho okamziku; nejvyse 31 dni po zacatku.</param>
    /// <param name="stanice">Volitelne kody stanic (napr. meteostanice-001); bez nich vsechny aktivni.</param>
    /// <param name="model">Výchozí je rozhodovací strom (tree). Další volby jsou iforest a hybrid.</param>
    [HttpGet]
    [ProducesResponseType<AnalysisResultDto>(StatusCodes.Status200OK)]
    [ProducesResponseType(StatusCodes.Status400BadRequest)]
    [ProducesResponseType(StatusCodes.Status404NotFound)]
    public async Task<ActionResult<AnalysisResultDto>> Get(
        [FromQuery] DateTimeOffset od,
        [FromQuery(Name = "do")] DateTimeOffset doTime,
        [FromQuery] string[]? stanice,
        CancellationToken ct,
        [FromQuery] string model = ModelModes.Default)
    {
        if (!ModelModes.IsValid(model))
            return BadRequest("Zvolte model iforest, tree nebo hybrid.");

        if (doTime <= od)
        {
            return BadRequest("Konec obdobi musi byt po jeho zacatku.");
        }

        if (doTime - od > MaxPeriod)
        {
            return BadRequest($"Nejdelsi vyhodnocovane obdobi je {MaxPeriod.TotalDays:0} dni.");
        }

        AnalysisResultDto? result = await analysisService.AnalyzeAsync(od, doTime, stanice, ct, model);
        if (result is null)
        {
            return NotFound("Za zvolene obdobi nejsou zadne vzorky.");
        }

        return result;
    }
}

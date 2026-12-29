using MeteoStanice.Contracts.Annotations;
using MeteoStanice.Web.Components.Charts;
using MeteoStanice.Web.Services;

namespace MeteoStanice.Web.Components.Pages;

public partial class Vyhodnoceni
{
    private bool showJournal, journalLoading;
    private string? journalError, journalNotice;
    private Guid? focusedEntry;
    private List<StationAnnotationDto> journal = [], visibleJournal = [];
    private CancellationTokenSource? journalCts;

    private void ResetJournal()
    {
        journalCts?.Cancel();
        journalCts = null;
        journalLoading = false;
        journalError = null;
        journal = [];
        visibleJournal = [];
        focusedEntry = null;
    }

    private async Task RefreshJournalAsync()
    {
        ResetJournal();
        BuildCharts();
        if (!showJournal || result is null || lifetime.IsCancellationRequested) return;

        using var request = CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token);
        journalCts = request;
        journalLoading = true;
        var bounds = Bounds;
        var targets = chartStations.Select(s => s.StationGuid).ToHashSet();
        try
        {
            var entries = await Api.GetJournalAsync(bounds.From, bounds.To, request.Token);
            request.Token.ThrowIfCancellationRequested();
            journal = entries
                .Where(a => a.StationGuid is null || targets.Contains(a.StationGuid.Value))
                .Where(a => Journal.Overlaps(a, bounds.From, bounds.To))
                .OrderBy(a => a.StartsAt).ThenBy(a => a.Id).ToList();
            BuildCharts();
        }
        catch (OperationCanceledException) when (request.IsCancellationRequested) { }
        catch (Exception) when (!request.IsCancellationRequested)
        {
            journalError = "Deník se nepodařilo načíst. Výsledky vyhodnocení jsou dostupné i bez něj.";
        }
        finally
        {
            if (journalCts == request)
            {
                journalCts = null;
                journalLoading = false;
            }
        }
    }

    private async Task JournalSavedAsync(StationAnnotationRequest entry)
    {
        journalNotice = "Záznam byl uložen do deníku.";
        if (result is null) return;
        if ((entry.StationGuid.HasValue && !chartStations.Any(s => s.StationGuid == entry.StationGuid))
            || entry.StartsAt >= Bounds.To || entry.EndsAt < Bounds.From)
        {
            journalNotice += " Je mimo vyhodnocené období nebo výběr stanic.";
            return;
        }
        if (!showJournal)
        {
            journalNotice += " Pro zobrazení v grafu zapněte deník zásahů.";
            return;
        }
        if (zoom is { } range && (entry.StartsAt >= range.To || entry.EndsAt < range.From))
            journalNotice += " Je mimo aktuální přiblížení grafu.";
        await RefreshJournalAsync();
    }

    private string JournalTime(StationAnnotationDto entry)
    {
        var start = Times.ToLocal(entry.StartsAt);
        string text = start.ToString("d. M. yyyy HH:mm:ss", Measures.Czech);
        if (entry.EndsAt is null) return text + " – dosud";
        if (entry.EndsAt == entry.StartsAt) return text;
        var end = Times.ToLocal(entry.EndsAt.Value);
        return text + " – " + end.ToString(start.Date == end.Date ? "HH:mm:ss" : "d. M. yyyy HH:mm:ss", Measures.Czech);
    }

    private async Task FocusEntryAsync(StationAnnotationDto entry)
    {
        if (result is null) return;
        focusedEntry = entry.Id;
        selectedEvent = null;
        var from = entry.StartsAt < Bounds.From ? Bounds.From : entry.StartsAt;
        var to = entry.EndsAt is { } end && end < Bounds.To ? end : Bounds.To;
        await FocusRangeAsync(from, to);
    }
}

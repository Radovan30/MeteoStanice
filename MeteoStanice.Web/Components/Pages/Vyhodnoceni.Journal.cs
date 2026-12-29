using MeteoStanice.Web.Components.Charts;
using MeteoStanice.Web.Services;

namespace MeteoStanice.Web.Components.Pages;

public partial class Vyhodnoceni
{
    private bool showJournal, journalLoading;
    private string? journalError;
    private (Guid, DateTimeOffset)? focusedEntry;
    private List<Journal.ChartEntry> journal = [], visibleJournal = [];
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
                .SelectMany(Journal.ForChart)
                .Where(a => a.Overlaps(bounds.From, bounds.To))
                .OrderBy(a => a.StartsAt).ThenBy(a => a.Source.Id).ToList();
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

    private async Task FocusEntryAsync(Journal.ChartEntry entry)
    {
        if (result is null) return;
        focusedEntry = entry.Key;
        selectedEvent = null;
        var from = entry.StartsAt < Bounds.From ? Bounds.From : entry.StartsAt;
        var to = entry.EndsAt is { } end && end < Bounds.To ? end : Bounds.To;
        await FocusRangeAsync(from, to);
    }
}

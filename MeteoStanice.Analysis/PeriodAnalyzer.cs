using System.Globalization;
using MeteoStanice.Contracts.Analysis;

namespace MeteoStanice.Analysis;

/// <summary>Kompletni vystup detektoru za nactena data (i s okrajem pred a za obdobim).</summary>
public sealed class DetectionRun
{
    public required SampleGrid Grid { get; init; }

    public required CrossStationResult? Cross { get; init; }

    public required IReadOnlySet<string> ComparedChannels { get; init; }

    public required List<Segment> Segments { get; init; }

    public required List<Segment> Undervoltage { get; init; }

    public required List<FeatureRow> Features { get; init; }

    public required IReadOnlyList<IntervalScore> Scores { get; init; }

    public required List<Episode> Episodes { get; init; }
}

/// <summary>
/// Vyhodnoceni dat za obdobi: detektory D1-D5 a D7, zvolený model PM2,5 a urceni typu vady.
/// Data se nacitaji s okrajem 3 h pred a za obdobim, aby centrovana okna mela stejny kontext jako v analytickych skriptech.
/// </summary>
public sealed class PeriodAnalyzer(IsolationForestModel model)
{
    private static readonly Lazy<PmTree> Tree = new(() =>
        PmTree.Load(Path.Combine(AppContext.BaseDirectory, "Models", "pm25_tree_v1", "tree.json")));
    private static readonly CultureInfo Cz = CultureInfo.GetCultureInfo("cs-CZ");
    private static readonly string[] ParticleChannels = Channels.All.Where(c => c.IsParticle).Select(c => c.Code).ToArray();

    /// <summary>Spusti vsechny detektory nad nactenymi vzorky (bez orezu na obdobi).</summary>
    public DetectionRun Detect(IReadOnlyCollection<AnalysisSample> samples, IReadOnlyList<DocumentedAnomaly> annotations,
        CancellationToken ct = default)
        => Detect(SampleGrid.Build(samples, ct), annotations, ct, ModelModes.Forest);

    private DetectionRun Detect(SampleGrid grid, IReadOnlyList<DocumentedAnomaly> annotations, CancellationToken ct,
        string mode)
    {
        bool compare = grid.Stations.Count(code => grid.SamplesByStation[code].Any(s => grid.InPeriod(s.MeasuredAt))) >= 3;
        var comparedChannels = new HashSet<string>();
        CrossStationResult? cross = null;
        var segments = new List<Segment>();
        foreach (ChannelDefinition channel in Channels.All)
        {
            CrossStationResult? channelCross = compare ? Detectors.CrossStation(grid, channel, ct) : null;
            if (channelCross is not null && !HasComparison(channelCross, grid))
            {
                channelCross = null;
            }
            if (channelCross is not null)
            {
                comparedChannels.Add(channel.Code);
                if (channel.Code == Channels.Pm25.Code)
                {
                    cross = channelCross;
                }
            }
            double[][] values = grid.Of(channel);
            for (int k = 0; k < grid.Stations.Length; k++)
            {
                ct.ThrowIfCancellationRequested();
                double[] v = values[k];
                segments.AddRange(SegmentBuilder.FromFlags(grid, k, Detectors.Range(v, channel), DetectionMethod.Range, channel));
                segments.AddRange(SegmentBuilder.FromFlags(grid, k, Detectors.Hampel(v, channel, ct: ct), DetectionMethod.Hampel, channel));
                if (channelCross is not null)
                {
                    segments.AddRange(SegmentBuilder.FromFlags(grid, k, Detectors.CrossStationOnGrid(grid, channelCross, k), DetectionMethod.CrossStation, channel));
                }
                segments.AddRange(SegmentBuilder.FromFlags(grid, k, Detectors.Flatline(v), DetectionMethod.Flatline, channel));
            }
        }

        segments.AddRange(Detectors.Gaps(grid, ct));
        segments.AddRange(Detectors.SensorErrors(grid, ct));
        segments.AddRange(Detectors.BatteryPower(grid, ct));
        segments.AddRange(Detectors.ParticleOrder(grid, ct));
        List<Segment> undervoltage = Detectors.Undervoltage(grid, ct);
        List<FeatureRow> features = cross is null ? [] : FeatureBuilder.Build(grid, cross, ct, mode != ModelModes.Forest);
        IReadOnlyList<IntervalScore> scores = mode == ModelModes.Tree || features.Count == 0 ? [] : model.Score(features, ct);

        var documented = undervoltage
            .Select(u => new DocumentedAnomaly(u.Station, u.From, u.To, "podpětí", ParticleChannels))
            .Concat(annotations)
            .ToList();
        List<Episode> episodes = SegmentBuilder.Episodes(segments, documented, ct);
        return new DetectionRun
        {
            Grid = grid,
            Cross = cross,
            ComparedChannels = comparedChannels,
            Segments = segments,
            Undervoltage = undervoltage,
            Features = features,
            Scores = scores,
            Episodes = episodes,
        };
    }

    private static bool HasComparison(CrossStationResult cross, SampleGrid grid)
    {
        for (int m = 0; m < cross.MinuteCount; m++)
        {
            long start = cross.MinuteStartTicks + m * TimeSpan.TicksPerMinute;
            if (start < grid.PeriodTo.UtcTicks && start + TimeSpan.TicksPerMinute > grid.PeriodFrom.UtcTicks
                && cross.Residual.All(row => double.IsFinite(row[m])))
            {
                return true;
            }
        }

        return false;
    }

    /// <summary>Vyhodnoti obdobi [from, to) a vrati souhrn po stanicich a seznam udalosti s typem vady.</summary>
    public AnalysisResultDto Analyze(IReadOnlyCollection<AnalysisSample> samples, IReadOnlyList<DocumentedAnomaly> annotations,
        DateTimeOffset from, DateTimeOffset to, CancellationToken ct = default, string mode = ModelModes.Default)
    {
        if (!ModelModes.IsValid(mode)) throw new ArgumentOutOfRangeException(nameof(mode));
        DetectionRun run = Detect(SampleGrid.Build(samples, from, to, ct), annotations, ct, mode);
        bool InWindow(DateTimeOffset a, DateTimeOffset b) => a < to && b >= from;

        var result = new AnalysisResultDto
        {
            From = from,
            To = to,
            GeneratedAt = DateTimeOffset.UtcNow,
            ModelMode = mode,
            Cusum = CusumDetector.Evaluate(run.Grid, ct),
            ModelVersion = mode == ModelModes.Tree ? Tree.Value.Version : model.Version,
            ModelThreshold = mode == ModelModes.Tree ? Tree.Value.MinimumShare : model.Threshold,
        };

        // D6: navazujici intervaly nad prahem jedne stanice tvori segment
        var interval = TimeSpan.FromMinutes(10);
        var d6Segments = new List<(string Station, DateTimeOffset From, DateTimeOffset To, double MaxScore)>();
        foreach (IGrouping<string, IntervalScore> g in run.Scores.Where(s => s.IsAnomaly).GroupBy(s => s.Station))
        {
            (string Station, DateTimeOffset From, DateTimeOffset To, double MaxScore)? cur = null;
            foreach (IntervalScore s in g.OrderBy(s => s.IntervalStart))
            {
                if (cur is { } c && s.IntervalStart <= c.To)
                {
                    cur = (c.Station, c.From, s.IntervalStart + interval, Math.Max(c.MaxScore, s.Score));
                    continue;
                }

                if (cur is { } done)
                {
                    d6Segments.Add(done);
                }

                cur = (s.Station, s.IntervalStart, s.IntervalStart + interval, s.Score);
            }

            if (cur is { } last)
            {
                d6Segments.Add(last);
            }
        }

        // Epizody D1-D4 s urcenym typem
        foreach (Episode e in run.Episodes.Where(e => InWindow(e.From, e.To)))
        {
            ct.ThrowIfCancellationRequested();
            var methods = e.Methods.Select(Code).ToList();
            // Model D6 pracuje s PM2,5 a pomocnymi priznaky, proto se prirazuje jen k epizodam PM2,5.
            var overlappingD6 = e.Channel == Channels.Pm25.Code
                ? d6Segments.Where(d => e.Stations.Contains(d.Station) && d.From <= e.To && d.To > e.From).ToList()
                : [];
            if (overlappingD6.Count > 0)
            {
                methods.Add("D6");
            }

            AnalysisEventDto dto = Describe(e, run);
            dto.Methods = methods;
            dto.MaxScore = overlappingD6.Count > 0 ? overlappingD6.Max(d => d.MaxScore) : null;
            result.Events.Add(dto);
        }

        // Vypadky a pozdni doruceni
        foreach (Segment s in run.Segments.Where(s => s.Method is DetectionMethod.Gap or DetectionMethod.LateDelivery && InWindow(s.From, s.To)))
        {
            bool gap = s.Method == DetectionMethod.Gap;
            result.Events.Add(new AnalysisEventDto
            {
                From = s.From,
                To = gap ? s.From.AddSeconds(s.DurationSeconds) : s.To,
                Stations = [s.Station],
                Methods = ["D7"],
                Kind = gap ? "gap" : "late_delivery",
                Severity = "warning",
                Title = gap ? "Výpadek dat" : "Pozdní doručení",
                Description = gap
                    ? $"Stanice neposlala vzorky {Minutes(s.DurationSeconds)}."
                    : $"Vzorky doručeny se zpožděním až {Minutes(s.MaxValue)} (stanice je doposílala z fronty).",
            });
        }

        // Chyby cteni senzoru, beh na baterii a poradi frakci PM
        foreach (Segment s in run.Segments.Where(s => s.Method is DetectionMethod.SensorError or DetectionMethod.BatteryPower
                                                      or DetectionMethod.ParticleOrder && InWindow(s.From, s.To)))
        {
            result.Events.Add(DescribeStationEvent(s));
        }

        // Neobvykle intervaly modelu D6 mimo epizody
        foreach (var d in d6Segments.Where(d => InWindow(d.From, d.To)))
        {
            ct.ThrowIfCancellationRequested();
            bool covered = result.Events.Any(ev => ev.Stations.Contains(d.Station) && ev.From < d.To && ev.To >= d.From && ev.Methods.Contains("D6"));
            if (covered)
            {
                continue;
            }

            result.Events.Add(new AnalysisEventDto
            {
                From = d.From,
                To = d.To,
                Stations = [d.Station],
                Channel = Channels.Pm25.Code,
                Methods = ["D6"],
                Kind = "unusual_interval",
                Severity = "info",
                Title = "Neobvyklý interval (model)",
                Description = "Model označil neobvyklou kombinaci hodnot (úroveň a kolísání PM, odchylka od stanic, vlhkost, poměr PM1/PM2,5, velikost částic). Typ vady model neurčuje.",
                MaxScore = d.MaxScore,
            });
        }

        result.Events = result.Events.OrderBy(e => e.From).ThenBy(e => e.Stations.FirstOrDefault()).ToList();

        // Souhrn po stanicich
        long expected = (long)Math.Round((to - from).TotalSeconds / AnalysisParameters.SampleSeconds);
        for (int k = 0; k < run.Grid.Stations.Length; k++)
        {
            ct.ThrowIfCancellationRequested();
            string station = run.Grid.Stations[k];
            AnalysisSample[] own = run.Grid.SamplesByStation[station];
            int received = own.Where(s => s.MeasuredAt >= from && s.MeasuredAt < to).Select(s => s.MeasuredAt).Distinct().Count();
            int valid = 0;
            for (int i = 0; i < run.Grid.Length; i++)
            {
                DateTimeOffset t = run.Grid.TimeAt(i);
                if (t >= from && t < to && !double.IsNaN(run.Grid.Pm25[k][i]))
                {
                    valid++;
                }
            }

            List<Segment> mine = run.Segments.Where(s => s.Station == station && InWindow(s.From, s.To)).ToList();
            var scores = run.Scores.Where(s => s.Station == station && s.IntervalStart >= from && s.IntervalStart < to).ToList();
            result.Stations.Add(new StationAnalysisSummaryDto
            {
                StationCode = station,
                ExpectedSamples = (int)expected,
                ReceivedSamples = received,
                ValidPmSamples = valid,
                CompletenessPercent = expected > 0 ? Math.Round(100.0 * received / expected, 2) : 0,
                GapCount = mine.Count(s => s.Method == DetectionMethod.Gap),
                GapMinutes = Math.Round(mine.Where(s => s.Method == DetectionMethod.Gap).Sum(s => s.DurationSeconds) / 60.0, 1),
                LateDeliveryCount = mine.Count(s => s.Method == DetectionMethod.LateDelivery),
                UndervoltageWindows = run.Undervoltage.Count(u => u.Station == station && InWindow(u.From, u.To)),
                OutOfRange = mine.Count(s => s.Method == DetectionMethod.Range),
                Spikes = mine.Count(s => s.Method == DetectionMethod.Hampel),
                CrossStationDeviations = mine.Count(s => s.Method == DetectionMethod.CrossStation),
                Flatlines = mine.Count(s => s.Method == DetectionMethod.Flatline),
                UnusualIntervals = scores.Count(s => s.IsAnomaly),
                MaxScore = scores.Count > 0 ? Math.Round(scores.Max(s => s.Score), 4) : null,
                Sht40ErrorSamples = CountInWindow(own, from, to, x => !AnalysisParameters.ValidSensorStatus.Contains(x.Sht40Status ?? string.Empty)),
                Bmp280ErrorSamples = CountInWindow(own, from, to, x => !AnalysisParameters.ValidSensorStatus.Contains(x.Bmp280Status ?? string.Empty)),
                Sps30ErrorSamples = CountInWindow(own, from, to, x => !AnalysisParameters.ValidSensorStatus.Contains(x.Sps30Status ?? string.Empty)),
                BatteryWindows = run.Segments.Count(x => x.Station == station && x.Method == DetectionMethod.BatteryPower && InWindow(x.From, x.To)),
                ParticleOrderViolations = (int)run.Segments
                    .Where(x => x.Station == station && x.Method == DetectionMethod.ParticleOrder && InWindow(x.From, x.To))
                    .Sum(x => x.MaxValue),
                Channels = Channels.All.Select(channel => ChannelSummary(run, k, channel, from, to)).ToList(),
            });

            result.Scores.AddRange(scores.Select(s => new AnalysisIntervalScoreDto
            {
                StationCode = s.Station,
                IntervalStart = s.IntervalStart,
                Score = Math.Round(s.Score, 4),
                IsAnomaly = s.IsAnomaly,
            }));
        }

        // Preserve the established D6 series and rule-based events. Show experimental suggestions
        // separately so they can neither remove a real warning nor overwrite a documented diagnosis.
        if (mode != ModelModes.Forest)
        {
            PmTree tree = Tree.Value;
            result.TreeVersion = tree.Version;
            result.TreeThreshold = tree.MinimumShare;
            var forestAlerts = run.Scores.Where(s => s.IsAnomaly)
                .Select(s => (s.Station, s.IntervalStart)).ToHashSet();
            foreach (FeatureRow row in run.Features)
            {
                ct.ThrowIfCancellationRequested();
                bool forest = forestAlerts.Contains((row.Station, row.IntervalStart));
                string? kind = null;
                double? share = null;
                if (row.TreeInputs is { } inputs)
                {
                    result.TreeIntervals++;
                    var prediction = tree.Predict(inputs);
                    if (prediction.Kind != "background" && prediction.Share >= tree.MinimumShare)
                    {
                        kind = prediction.Kind;
                        share = prediction.Share;
                    }
                }
                if (forest || kind != null)
                    result.ModelFindings.Add(new(row.Station, row.IntervalStart, forest, row.TreeInputs != null, kind, share));
            }
            result.ModelFindings = result.ModelFindings.OrderByDescending(x => x.Start).ThenBy(x => x.StationCode).ToList();
            if (result.TreeIntervals == 0)
                result.Notes.Add("Strom nebylo možné vyhodnotit. Potřebuje tři souběžné stanice a platné vstupy včetně sousedních vzorků PM2,5.");
            else if (result.TreeIntervals < run.Features.Count)
                result.Notes.Add($"Pro {run.Features.Count - result.TreeIntervals} intervalů chybějí vstupy stromu.");
        }

        if (result.Stations.Count(s => s.ReceivedSamples > 0) < 3)
        {
            result.Notes.Add(mode == ModelModes.Tree
                ? "D3 vyžaduje alespoň tři sousední stanice."
                : "D3 a D6 nebyly vyhodnoceny. Potřebují data alespoň tří stanic umístěných vedle sebe.");
        }
        else
        {
            if (run.ComparedChannels.Count < Channels.All.Count)
            {
                result.Notes.Add("Pomlčka u D3 znamená, že pro danou veličinu chybí dostatek souběžných platných měření.");
            }
            if (mode != ModelModes.Tree && result.Scores.Count == 0)
            {
                result.Notes.Add("Pro model D6 chybí ve zvoleném období celý desetiminutový interval s potřebnými vstupy.");
            }
        }

        result.Notes.Add("Detektory pracují dávkově s centrovanými okny; data byla načtena s okrajem 3 h před a za obdobím.");
        return result;
    }

    private static AnalysisEventDto Describe(Episode e, DetectionRun run)
    {
        var dto = new AnalysisEventDto
        {
            From = e.From,
            To = e.To,
            Stations = e.Stations.ToList(),
            Channel = e.Channel,
            MaxPm25 = e.Channel == Channels.Pm25.Code && !double.IsNaN(e.MaxPm25) ? Math.Round(e.MaxPm25, 1) : null,
            MaxValue = double.IsNaN(e.MaxPm25) ? null : Math.Round(e.MaxPm25, 2),
        };
        string where = string.Join(", ", e.Stations);
        ChannelDefinition channel = Channels.Get(e.Channel);
        string label = channel.Label;
        bool particle = channel.IsParticle;
        // U jinych velicin nez PM2,5 se k nazvu pripoji velicina (PM2,5 zustava jako v diplomove praci).
        string suffix = channel.Code == Channels.Pm25.Code ? string.Empty : $" – {label}";
        switch (e.Kind)
        {
            case EpisodeKind.TechnicalDocumented:
                Segment? uv = particle
                    ? run.Undervoltage.FirstOrDefault(u => e.Stations.Contains(u.Station) && u.From <= e.To && u.To >= e.From)
                    : null;
                if (uv is not null)
                {
                    dto.Kind = "undervoltage";
                    dto.Title = "Podpětí napájení" + suffix;
                    dto.Description = $"Napětí záložního článku stanice {uv.Station} kleslo pod {AnalysisParameters.UndervoltageVolts.ToString(Cz)} V; hodnoty SPS30 jsou v tomto úseku neplatné.";
                }
                else
                {
                    dto.Kind = "documented";
                    dto.Title = "Doložená porucha" + suffix;
                    dto.Description = $"Úsek se překrývá s anotovanou poruchou v deníku zásahů (stanice {where}).";
                }

                dto.Severity = "error";
                break;
            case EpisodeKind.CommonEvent:
                dto.Kind = "common_event";
                dto.Severity = "info";
                dto.Title = "Společná událost stanic" + suffix;
                dto.Description = particle
                    ? $"Změna {label} se projevila současně u stanic {where}: pravděpodobně skutečná změna ovzduší (např. kouř), ne vada senzoru."
                    : $"Změna veličiny {label} se projevila současně u stanic {where}: pravděpodobně skutečná změna počasí, ne vada senzoru.";
                break;
            case EpisodeKind.TechnicalOutOfRange:
                dto.Kind = "out_of_range";
                dto.Severity = "error";
                dto.Title = "Hodnota mimo rozsah" + suffix;
                dto.Description = $"{label} stanice {where} mimo rozsah {channel.RangeLow.ToString("N0", Cz)}–{channel.RangeHigh.ToString("N0", Cz)} {channel.Unit} jen u jedné stanice: pravděpodobně technická vada.";
                break;
            default:
                bool cross = e.Methods.Contains(DetectionMethod.CrossStation);
                bool flat = e.Methods.Contains(DetectionMethod.Flatline);
                dto.Severity = "warning";
                if (flat)
                {
                    dto.Kind = "flatline";
                    dto.Title = "Zamrzlá hodnota" + suffix;
                    dto.Description = $"Stanice {where} hlásila alespoň 5 min stejnou hodnotu {label}.";
                }
                else if (cross)
                {
                    dto.Kind = "cross_station";
                    dto.Title = "Odchylka jedné stanice" + suffix;
                    dto.Description = particle
                        ? $"Stanice {where} se odchyluje od ostatních stanic, které změnu neukazují: místní zdroj nebo vada senzoru, k ověření."
                        : $"{label} stanice {where} se odchyluje od ostatních stanic: jiné umístění (slunce, vítr) nebo vada senzoru, k ověření.";
                }
                else
                {
                    dto.Kind = "spikes";
                    dto.Title = "Krátké špičky" + suffix;
                    dto.Description = particle
                        ? $"Krátké špičky jen u stanice {where}: šum senzoru nebo krátký místní zdroj."
                        : $"Krátké skoky {label} jen u stanice {where}: šum senzoru, náraz větru nebo slunce, k ověření.";
                }

                break;
        }

        return dto;
    }

    private static int CountInWindow(AnalysisSample[] samples, DateTimeOffset from, DateTimeOffset to, Func<AnalysisSample, bool> predicate)
        => samples.Count(x => x.MeasuredAt >= from && x.MeasuredAt < to && predicate(x));

    private static ChannelAnalysisSummaryDto ChannelSummary(DetectionRun run, int stationIndex, ChannelDefinition channel,
        DateTimeOffset from, DateTimeOffset to)
    {
        string station = run.Grid.Stations[stationIndex];
        double[] values = run.Grid.Of(channel)[stationIndex];
        int valid = 0;
        double min = double.NaN, max = double.NaN;
        for (int i = 0; i < run.Grid.Length; i++)
        {
            DateTimeOffset t = run.Grid.TimeAt(i);
            double v = values[i];
            if (t < from || t >= to || double.IsNaN(v))
            {
                continue;
            }

            valid++;
            min = double.IsNaN(min) || v < min ? v : min;
            max = double.IsNaN(max) || v > max ? v : max;
        }

        var mine = run.Segments
            .Where(x => x.Station == station && x.Channel == channel.Code && x.From < to && x.To >= from)
            .ToList();
        return new ChannelAnalysisSummaryDto
        {
            Channel = channel.Code,
            Label = channel.Label,
            Unit = channel.Unit,
            ValidSamples = valid,
            CrossStationAvailable = run.ComparedChannels.Contains(channel.Code),
            OutOfRange = mine.Count(x => x.Method == DetectionMethod.Range),
            Spikes = mine.Count(x => x.Method == DetectionMethod.Hampel),
            CrossStationDeviations = mine.Count(x => x.Method == DetectionMethod.CrossStation),
            Flatlines = mine.Count(x => x.Method == DetectionMethod.Flatline),
            Min = double.IsNaN(min) ? null : Math.Round(min, 3),
            Max = double.IsNaN(max) ? null : Math.Round(max, 3),
        };
    }

    /// <summary>Udalost cele stanice nebo senzoru: chyba cteni senzoru, beh na baterii, poradi frakci PM.</summary>
    private static AnalysisEventDto DescribeStationEvent(Segment s)
    {
        var dto = new AnalysisEventDto
        {
            From = s.From,
            To = s.To,
            Stations = [s.Station],
            Channel = s.Channel,
            MaxValue = double.IsNaN(s.MaxValue) ? null : Math.Round(s.MaxValue, 2),
        };
        switch (s.Method)
        {
            case DetectionMethod.SensorError:
                string sensor = s.Channel.ToUpperInvariant();
                string measures = s.Channel switch
                {
                    "sht40" => "teplota a vlhkost",
                    "bmp280" => "tlak",
                    _ => "koncentrace částic",
                };
                dto.Kind = "sensor_error";
                dto.Severity = "error";
                dto.Methods = ["stav senzoru"];
                dto.Title = $"Chyba čtení {sensor}";
                dto.Description = $"Senzor {sensor} stanice {s.Station} hlásil {s.MaxValue.ToString("0", Cz)}× neplatné čtení (nejčastěji {s.Detail}); {measures} v tomto úseku chybí.";
                break;
            case DetectionMethod.BatteryPower:
                dto.Kind = "battery_power";
                dto.Severity = "warning";
                dto.Methods = ["napájení"];
                dto.Title = "Běh na baterii";
                dto.Description = double.IsNaN(s.MaxValue)
                    ? $"Stanice {s.Station} běžela na záložní baterii."
                    : $"Stanice {s.Station} běžela na záložní baterii, nejnižší napětí {s.MaxValue.ToString("0.00", Cz)} V.";
                dto.MaxValue = double.IsNaN(s.MaxValue) ? null : Math.Round(s.MaxValue, 2);
                break;
            default:
                dto.Kind = "particle_order";
                dto.Severity = "warning";
                dto.Methods = ["pořadí frakcí"];
                dto.Title = "Porušené pořadí frakcí PM";
                dto.Description = $"U stanice {s.Station} neplatilo PM1 ≤ PM2,5 ≤ PM4 ≤ PM10 ({s.MaxValue.ToString("0", Cz)} vzorků): chyba přenosu nebo senzoru.";
                break;
        }

        return dto;
    }

    private static string Code(DetectionMethod m) => m switch
    {
        DetectionMethod.Range => "D1",
        DetectionMethod.Hampel => "D2",
        DetectionMethod.CrossStation => "D3",
        DetectionMethod.Flatline => "D4",
        DetectionMethod.IsolationForest => "D6",
        _ => "D7",
    };

    private static string Minutes(double seconds) => $"{Math.Round(seconds / 60.0, 1).ToString(Cz)} min";
}

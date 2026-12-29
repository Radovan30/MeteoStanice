namespace MeteoStanice.Web.Components.Charts;

/// <summary>Bod casove rady: X v milisekundach od 1. 1. 1970 (UTC), Y null = preruseni krivky.</summary>
public sealed record ChartPoint(long X, double? Y);

public sealed record JournalMark(long Start, long? End, string Label, bool Selected);

public sealed class ChartSeries
{
    public string Label { get; init; } = string.Empty;
    public string Color { get; init; } = "#3949AB";
    public IReadOnlyList<ChartPoint> Points { get; init; } = [];
    public double Width { get; init; } = 1.5;
    public bool Dashed { get; init; }
    public bool ShowLine { get; init; } = true;
    public double PointRadius { get; init; }
}

/// <summary>Vyznaceny usek na casove ose (napr. epizoda vady).</summary>
public sealed class ChartBox
{
    public long XMin { get; init; }
    public long XMax { get; init; }
    public string Color { get; init; } = "rgba(198,40,40,0.15)";
    public string? BorderColor { get; init; }
    public string? Label { get; init; }
}

/// <summary>Oznaceny bod, napr. vrchol krivky s popiskem.</summary>
public sealed class ChartMarker
{
    public long X { get; init; }
    public double Y { get; init; }
    public string Color { get; init; } = "#333333";
    public string Label { get; init; } = string.Empty;
}

/// <summary>Vodorovna cara, napr. prah modelu nebo orientacni limit.</summary>
public sealed class ChartHLine
{
    public double Y { get; init; }
    public string Color { get; init; } = "#C62828";
    public string? Label { get; init; }
    public bool Dashed { get; init; } = true;
}

public sealed class ChartSpec
{
    public string Unit { get; init; } = string.Empty;
    public int Decimals { get; init; } = 1;
    public IReadOnlyList<ChartSeries> Series { get; init; } = [];
    public IReadOnlyList<ChartBox> Boxes { get; init; } = [];
    public IReadOnlyList<JournalMark> Journal { get; init; } = [];
    public IReadOnlyList<ChartMarker> Markers { get; init; } = [];
    public IReadOnlyList<ChartHLine> HLines { get; init; } = [];
    public long? XMin { get; init; }
    public long? XMax { get; init; }
    public double? YMin { get; init; }
    public double? YMax { get; init; }
    public bool BeginAtZero { get; init; }

    /// <summary>Objekt pro JS modul charts.js (Blazor ho serializuje do JSON s camelCase nazvy).</summary>
    public object ToJs() => new
    {
        unit = Unit,
        journal = Journal,
        decimals = Decimals,
        xMin = XMin,
        xMax = XMax,
        yMin = YMin,
        yMax = YMax,
        beginAtZero = BeginAtZero,
        series = Series.Select(series => new
        {
            label = series.Label,
            color = series.Color,
            width = series.Width,
            dashed = series.Dashed,
            showLine = series.ShowLine,
            pointRadius = series.PointRadius,
            points = series.Points.Select(point => new { x = point.X, y = point.Y }).ToArray()
        }).ToArray(),
        boxes = Boxes.Select(box => new { xMin = box.XMin, xMax = box.XMax, color = box.Color, borderColor = box.BorderColor, label = box.Label }).ToArray(),
        markers = Markers.Select(marker => new { x = marker.X, y = marker.Y, color = marker.Color, label = marker.Label }).ToArray(),
        hLines = HLines.Select(line => new { y = line.Y, color = line.Color, label = line.Label, dashed = line.Dashed }).ToArray()
    };

    /// <summary>Vrchol (maximum) kazde rady jako oznaceny bod s popiskem "max …".</summary>
    public static IReadOnlyList<ChartMarker> Peaks(IEnumerable<ChartSeries> series, int decimals, string? unit = null)
    {
        List<ChartMarker> markers = [];
        foreach (ChartSeries item in series)
        {
            ChartPoint? peak = item.Points.Where(point => point.Y.HasValue).MaxBy(point => point.Y!.Value);
            if (peak?.Y is not { } y || y <= 0)
            {
                continue;
            }

            string suffix = string.IsNullOrEmpty(unit) ? string.Empty : " " + unit;
            markers.Add(new ChartMarker
            {
                X = peak.X,
                Y = y,
                Color = item.Color,
                Label = $"max {Services.Measures.Format(y, decimals)}{suffix}"
            });
        }

        return markers;
    }
}

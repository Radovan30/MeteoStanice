namespace MeteoStanice.Web.Components.Charts;

/// <summary>Časový výřez sdílený grafy na stránce. Souřadnice v JS jsou v milisekundách UTC.</summary>
public readonly record struct ChartRange(DateTimeOffset From, DateTimeOffset To)
{
    public TimeSpan Duration => To - From;
    public bool Contains(ChartRange other) => From <= other.From && To >= other.To;
    public bool Includes(DateTimeOffset time) => time >= From && time <= To;

    public static ChartRange FromMilliseconds(long min, long max) =>
        new(DateTimeOffset.FromUnixTimeMilliseconds(min), DateTimeOffset.FromUnixTimeMilliseconds(max));

    public ChartRange Fit(ChartRange bounds)
    {
        if (Duration >= bounds.Duration)
        {
            return bounds;
        }

        if (From < bounds.From) return new(bounds.From, bounds.From + Duration);
        if (To > bounds.To) return new(bounds.To - Duration, bounds.To);
        return this;
    }

    public ChartRange Scale(double factor, double anchor = 0.5)
    {
        long start = From.ToUnixTimeMilliseconds();
        long length = To.ToUnixTimeMilliseconds() - start;
        long next = (long)Math.Round(length * factor);
        long left = start + (long)Math.Round((length - next) * anchor);
        return FromMilliseconds(left, left + next);
    }

    public ChartRange Shift(int direction)
    {
        var offset = TimeSpan.FromMilliseconds(Math.Round(Duration.TotalMilliseconds * direction / 2));
        return new(From + offset, To + offset);
    }
}

namespace MeteoStanice.Analysis;

/// <summary>
/// Jeden desetisekundovy vzorek stanice v podobe potrebne pro vyhodnoceni (odpovida radku SensorSamples).
/// Prvnich devet polozek stacilo pro PM2,5 a model D6; dalsi (s vychozi hodnotou) pridava vyhodnoceni vsech velicin.
/// </summary>
public sealed record AnalysisSample(
    string StationCode,
    DateTimeOffset MeasuredAt,
    DateTimeOffset CreatedAt,
    double? Pm1,
    double? Pm25,
    double? TypicalParticleSize,
    double? HumidityPercent,
    double? BatteryVoltage,
    string Sps30Status,
    double? Pm4 = null,
    double? Pm10 = null,
    double? TemperatureCelsius = null,
    double? PressureHpa = null,
    string Sht40Status = "",
    string Bmp280Status = "",
    string PowerSource = "");

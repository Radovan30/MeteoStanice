#!/usr/bin/env python3
"""
Prevod exportu tabulek PostgreSQL (CSV bez hlavicky, napr. z pgAdmin) do formatu,
ktery cte reference_station.py (stejny jako /api/samples/export.csv).

Vstup (slozka):  SensorSamples*.csv, Stations*.csv, DeviceEvents*.csv
Vystup:          jeden CSV se sloupcem StationCode a sloupcem ExcludedReason.

ExcludedReason oznaci vzorky, ktere se NEMAJI pouzit pro porovnani stanic, protoze vznikly
za doloženého technickeho stavu stanice:
  - podpeti clanku (BatteryVoltage < 3,2 V ve vzorku): SPS30 pak vraci nesmyslne hodnoty
    (19. 11. a 15. 12. 2026 az desitky tisic ug/m3). Prah a duvod viz UNDERVOLTAGE_V.
Puvodni vzorky se NEMAZOU ani nemeni; jen se oznaci. Pocty oznacenych vzorku vypise skript.

Poradi sloupcu odpovida schematu databaze (migrace AddSensorSamples, AddSampleNumberConcentrations,
AddUploadDiagnosticsAndAnnotations). Soubor s hlavickou (zacina "Id,") se nacte podle hlavicky.

Pouziti:
  python prepare_db_export.py "C:\\...\\Databaze_csv" data\\vzorky.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

SAMPLE_COLUMNS = [
    "Id", "StationId", "SequenceNumber", "MeasuredAt", "TemperatureCelsius", "HumidityPercent", "PressureHpa",
    "Bmp280TemperatureCelsius", "Pm1", "Pm25", "Pm4", "Pm10", "TypicalParticleSize", "BatteryVoltage", "BatteryLow",
    "PowerSource", "Sht40Status", "Bmp280Status", "Sps30Status", "Status", "CreatedAt",
    "NumberPm05", "NumberPm1", "NumberPm25", "NumberPm4", "NumberPm10", "ReceiveCount", "LastReceivedAt",
]
STATION_COLUMNS = ["StationGuid", "StationCode", "Name", "LocationText", "HardwareId", "FirmwareVersion", "CreatedAt",
                   "LastSeenAt", "IsActive", "Id", "ProtocolVersion", "Sps30CorrectionPercent"]
EVENT_COLUMNS = ["SequenceNumber", "OccurredAt", "Severity", "Category", "Code", "Component", "Message", "CreatedAt",
                 "ResolvedAt", "Id", "StationId", "EventGuid"]
TEXT_COLUMNS = {"Id", "StationId", "BatteryLow", "PowerSource", "Sht40Status", "Bmp280Status", "Sps30Status",
                "Status", "LastReceivedAt", "MeasuredAt", "CreatedAt"}


def read_table(path: Path, columns: list[str]) -> pd.DataFrame:
    with path.open(encoding="utf-8-sig") as src:
        first = src.readline(200)
    has_header = first.startswith("Id,") or first.startswith(columns[0] + ",")
    if has_header:
        return pd.read_csv(path, keep_default_na=False, low_memory=False)
    return pd.read_csv(path, header=None, names=columns, keep_default_na=False, low_memory=False)


# Alternativni nazvy souboru exportu (napr. preklep "SensorsSample" v rucnim exportu).
ALIASES = {"SensorSamples": ["SensorSamples", "SensorsSample", "SensorSample"]}


def single(folder: Path, prefix: str) -> Path:
    files = sorted(f for name in ALIASES.get(prefix, [prefix]) for f in folder.glob(f"{name}*.csv"))
    if not files:
        sys.exit(f"Ve slozce {folder} chybi {prefix}*.csv")
    return files[-1]


# Udalost napajeni vznika az po nekolika ctenich napeti (debounce), proto interval zacina o tuto dobu drive.
POWER_EVENT_LEAD = pd.Timedelta(seconds=30)


def power_windows(events: pd.DataFrame) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    """Intervaly od MainsPowerLost/BatteryLow (minus POWER_EVENT_LEAD) do MainsPowerRestored (nebo restartu)."""
    windows = []
    events = events.sort_values("OccurredAt")
    for station, group in events.groupby("StationId"):
        start = None
        for _, row in group.iterrows():
            if row["Code"] in ("MainsPowerLost", "BatteryLow") and start is None:
                start = row["OccurredAt"] - POWER_EVENT_LEAD
            elif row["Code"] in ("MainsPowerRestored", "DeviceStarted", "DeviceRestarted") and start is not None:
                windows.append((station, start, row["OccurredAt"]))
                start = None
        if start is not None:
            windows.append((station, start, pd.Timestamp.max.tz_localize("UTC")))
    return windows


# Podpeti: SPS30 pri napeti clanku pod asi 3,15 V vraci nesmyslne koncentrace (az desitky tisic ug/m3),
# overeno 19. 11. a 15. 12. 2026. Pod 3,0 V firmware navic chybne hlasi napajeni z kabelu (SRC),
# proto se vylucuje podle napeti ve vzorku, ne podle zdroje napajeni ani udalosti.
UNDERVOLTAGE_V = 3.2
UNDERVOLTAGE_MERGE = pd.Timedelta(seconds=60)
# SPS30 se po obnoveni napeti ustaluje (19. 11. 2026 jeste 10 s po obnoveni 1 748 ug/m3), proto se usek prodluzuje.
UNDERVOLTAGE_TAIL = pd.Timedelta(seconds=60)


def undervoltage_mask(samples: pd.DataFrame) -> pd.Series:
    voltage = pd.to_numeric(samples["BatteryVoltage"].replace("", pd.NA), errors="coerce")
    return voltage < UNDERVOLTAGE_V


def undervoltage_windows(samples: pd.DataFrame) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    """Souvisle useky vzorku s napetim clanku pod UNDERVOLTAGE_V (StationId, od, do); mezery do 60 s se slucuji."""
    low = samples.loc[undervoltage_mask(samples), ["StationId", "MeasuredAt"]].sort_values(["StationId", "MeasuredAt"])
    windows = []
    for station, group in low.groupby("StationId"):
        times = group["MeasuredAt"]
        breaks = times.diff() > UNDERVOLTAGE_MERGE
        for _, seg in times.groupby(breaks.cumsum()):
            windows.append((station, seg.iloc[0], seg.iloc[-1] + UNDERVOLTAGE_TAIL))
    return windows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="slozka s CSV exporty tabulek")
    parser.add_argument("out", type=Path, help="vystupni CSV pro reference_station.py")
    args = parser.parse_args()

    samples = read_table(single(args.folder, "SensorSamples"), SAMPLE_COLUMNS)
    stations = read_table(single(args.folder, "Stations"), STATION_COLUMNS)
    events = read_table(single(args.folder, "DeviceEvents"), EVENT_COLUMNS)

    samples["StationCode"] = samples["StationId"].map(dict(zip(stations["Id"], stations["StationCode"])))
    if samples["StationCode"].isna().any():
        sys.exit("Nektere vzorky nemaji stanici v Stations*.csv - zkontrolujte poradi sloupcu exportu.")
    samples["MeasuredAt"] = pd.to_datetime(samples["MeasuredAt"], utc=True, format="ISO8601")
    samples["CreatedAt"] = pd.to_datetime(samples["CreatedAt"], utc=True, format="ISO8601")
    events["OccurredAt"] = pd.to_datetime(events["OccurredAt"], utc=True, format="ISO8601")

    samples["ExcludedReason"] = ""
    for station, start, end in undervoltage_windows(samples):
        mask = (samples["StationId"] == station) & (samples["MeasuredAt"] >= start) & (samples["MeasuredAt"] <= end)
        samples.loc[mask, "ExcludedReason"] = "undervoltage"
        code = samples.loc[samples["StationId"] == station, "StationCode"].iloc[0]
        print(f"{code}: {start:%Y-%m-%d %H:%M:%S} - {end:%Y-%m-%d %H:%M:%S} UTC podpeti clanku "
              f"(< {UNDERVOLTAGE_V} V), oznaceno {int(mask.sum())} vzorku")

    out = pd.DataFrame({
        "Id": samples["Id"],
        "StationGuid": samples["StationId"],
        "StationCode": samples["StationCode"],
        "SequenceNumber": samples["SequenceNumber"],
        "MeasuredAtUtc": samples["MeasuredAt"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ReceivedAtUtc": samples["CreatedAt"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ReceiveCount": samples["ReceiveCount"],
    })
    for column in ["TemperatureCelsius", "HumidityPercent", "PressureHpa", "Bmp280TemperatureCelsius", "Pm1", "Pm25",
                   "Pm4", "Pm10", "NumberPm05", "NumberPm1", "NumberPm25", "NumberPm4", "NumberPm10",
                   "TypicalParticleSize", "BatteryVoltage", "PowerSource", "Sht40Status", "Bmp280Status",
                   "Sps30Status", "Status", "ExcludedReason"]:
        out[column] = samples[column]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    out.sort_values(["MeasuredAtUtc", "StationCode"]).to_csv(args.out, index=False)
    print(f"Ulozeno {len(out)} vzorku do {args.out}")


if __name__ == "__main__":
    main()

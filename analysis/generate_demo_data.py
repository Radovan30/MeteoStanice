#!/usr/bin/env python3
"""
SIMULOVANA data ve formatu exportu /api/samples/export.csv - jen pro otestovani skriptu.
Nejsou to namerena data a nesmi se pouzit ve vysledcich prace.

Tri stanice merici tentyz "skutecny" prubeh:
  meteostanice-001  bez systematicke chyby, bezny sum
  meteostanice-002  zesileni +15 % (gain error)
  meteostanice-003  vyssi sum a pomaly drift +0,5 ug/m3 za den, obcasne vypadky
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=float, default=6)
    parser.add_argument("--out", type=Path, default=Path("demo_vzorky_SIMULACE.csv"))
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)

    times = pd.date_range("2026-11-20", periods=int(args.days * 8640), freq="10s", tz="UTC")
    hours = (times.hour + times.minute / 60).to_numpy()
    days = np.arange(len(times)) / 8640
    # Skutecny prubeh: denni chod (vecerni topeni) + nahodne epizody + pomala zmena pocasi.
    true_pm25 = 12 + 8 * np.exp(-((hours - 19) % 24 - 0) ** 2 / 8) + 6 * np.sin(2 * np.pi * days / 4)
    episodes = np.convolve(rng.random(len(times)) < 0.0004, np.ones(360), mode="same") * 15
    true_pm25 = np.clip(true_pm25 + episodes, 1, None)
    temperature = 2 + 4 * np.sin(2 * np.pi * (hours - 9) / 24) + rng.normal(0, 0.05, len(times))
    humidity = np.clip(80 - 15 * np.sin(2 * np.pi * (hours - 9) / 24), 30, 99)
    pressure = 990 + 4 * np.sin(2 * np.pi * days / 5)

    stations = {
        "meteostanice-001": dict(gain=1.00, noise=0.6, drift=0.0, dropout=0.002),
        "meteostanice-002": dict(gain=1.15, noise=0.6, drift=0.0, dropout=0.002),
        "meteostanice-003": dict(gain=1.00, noise=1.8, drift=0.5, dropout=0.02),
    }
    rows = []
    for code, p in stations.items():
        pm25 = p["gain"] * true_pm25 + p["drift"] * days + rng.normal(0, p["noise"], len(times))
        pm25 = np.clip(pm25, 0, None)
        keep = rng.random(len(times)) > p["dropout"]
        status = np.where(rng.random(len(times)) < 0.003, "Timeout", "None")
        frame = pd.DataFrame({
            "Id": [f"sim-{code}-{i}" for i in range(len(times))],
            "StationGuid": code,
            "StationCode": code,
            "SequenceNumber": times.strftime("%Y%m%d%H%M%S"),
            "MeasuredAtUtc": times.strftime("%Y-%m-%dT%H:%M:%S.0000000Z"),
            "ReceivedAtUtc": times.strftime("%Y-%m-%dT%H:%M:%S.0000000Z"),
            "ReceiveCount": 1,
            "LastReceivedAtUtc": "",
            "TemperatureCelsius": temperature + rng.normal(0, 0.1, len(times)),
            "HumidityPercent": humidity + rng.normal(0, 0.5, len(times)),
            "PressureHpa": pressure + rng.normal(0, 0.05, len(times)),
            "Bmp280TemperatureCelsius": temperature + 1,
            "Pm1": pm25 * 0.8, "Pm25": pm25, "Pm4": pm25 * 1.05, "Pm10": pm25 * 1.1,
            "NumberPm05": pm25 * 6, "NumberPm1": pm25 * 7, "NumberPm25": pm25 * 7.2,
            "NumberPm4": pm25 * 7.25, "NumberPm10": pm25 * 7.3, "TypicalParticleSize": 0.6,
            "BatteryVoltage": 4.1, "BatteryLow": "false", "PowerSource": "USB",
            "Sht40Status": "None", "Bmp280Status": "None", "Sps30Status": status, "Status": "OK",
        })[keep]
        frame.loc[frame["Sps30Status"] != "None", ["Pm1", "Pm25", "Pm4", "Pm10"]] = np.nan
        rows.append(frame)
    pd.concat(rows).sort_values("MeasuredAtUtc").to_csv(args.out, index=False)
    print(f"SIMULOVANA data: {args.out}")


if __name__ == "__main__":
    main()

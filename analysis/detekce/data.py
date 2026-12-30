"""Nacteni exportu tabulek z databaze, referencni anotace a 10s mrizka hodnot.

  load()              SensorSamples, Stations, DeviceEvents (+ StationAnnotations) -> vzorky, udalosti, anotace
  reference_labels()  referencni anomalie pro vyhodnoceni (podpeti z napeti baterie + rucni anotace)
  grid()              tabulka cas x stanice na pravidelne 10s mrizce; chybejici vzorek = NaN

Popis: docs/metody/data_a_anotace.md
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from prepare_db_export import (EVENT_COLUMNS, SAMPLE_COLUMNS, STATION_COLUMNS, read_table, single,
                               undervoltage_windows)

from .parametry import OK, SAMPLE_SECONDS


def load(folder: Path, date_from: str | None, date_to: str | None):
    samples = read_table(single(folder, "SensorSamples"), SAMPLE_COLUMNS)
    stations = read_table(single(folder, "Stations"), STATION_COLUMNS)
    events = read_table(single(folder, "DeviceEvents"), EVENT_COLUMNS)
    code = dict(zip(stations["Id"], stations["StationCode"]))
    guid = dict(zip(stations["StationGuid"], stations["StationCode"]))
    samples["StationCode"] = samples["StationId"].map(code)
    events["StationCode"] = events["StationId"].map(code)
    samples["MeasuredAt"] = pd.to_datetime(samples["MeasuredAt"], utc=True, format="ISO8601")
    samples["CreatedAt"] = pd.to_datetime(samples["CreatedAt"], utc=True, format="ISO8601")
    events["OccurredAt"] = pd.to_datetime(events["OccurredAt"], utc=True, format="ISO8601")
    for column in ("Pm1", "Pm25", "Pm4", "Pm10", "HumidityPercent", "TemperatureCelsius", "TypicalParticleSize"):
        samples[column] = pd.to_numeric(samples[column].replace("", np.nan), errors="coerce")
    if date_from:
        samples = samples[samples["MeasuredAt"] >= pd.Timestamp(date_from, tz="UTC")]
    if date_to:
        samples = samples[samples["MeasuredAt"] < pd.Timestamp(date_to, tz="UTC")]
    labels = reference_labels(folder, events, code, guid, samples)
    if len(labels):
        labels = labels[(labels["do"] >= samples["MeasuredAt"].min()) & (labels["od"] <= samples["MeasuredAt"].max())]
    return samples.sort_values(["StationCode", "MeasuredAt"]).reset_index(drop=True), events, labels


def reference_labels(folder: Path, events: pd.DataFrame, code: dict, guid: dict, samples: pd.DataFrame,
                     *, annotation_file: Path | None = None) -> pd.DataFrame:  # noqa: ARG001
    """Referencni anomalie: technicke stavy z DeviceEvents + rucni anotace (InducedAnomaly, SensorFault)."""
    rows = []
    stations = sorted(samples["StationCode"].dropna().unique())
    for station_id, start, end in undervoltage_windows(samples):
        rows.append({"stanice": code.get(station_id), "od": start, "do": min(end, samples["MeasuredAt"].max()),
                     "zdroj": "SensorSamples.BatteryVoltage", "typ": "podpeti_napajeni", "oblast": "senzor"})
    files = [annotation_file] if annotation_file is not None else sorted(folder.glob("StationAnnotations*.csv"))
    if files and files[-1].stat().st_size > 0:
        first = files[-1].read_text(encoding="utf-8-sig")[:3]
        if first == "Id,":
            # export z API /api/annotations/export.csv (se zahlavim, kod stanice, casy UTC)
            ann = pd.read_csv(files[-1], keep_default_na=False).rename(
                columns={"StartsAtUtc": "StartsAt", "EndsAtUtc": "EndsAt"})
            if "StationCode" not in ann and "StationId" in ann:
                # export tabulky z databaze se zahlavim (StationId misto kodu)
                ann["StationCode"] = ann["StationId"].map(code).fillna("")
        else:
            # export tabulky z databaze bez zahlavi (poradi podle migrace AddUploadDiagnosticsAndAnnotations)
            ann = pd.read_csv(files[-1], header=None, keep_default_na=False,
                              names=["Id", "StationId", "StartsAt", "EndsAt", "Category", "Title", "Description",
                                     "AffectedChannels", "IsAnomaly", "Author", "CreatedAt", "UpdatedAt"])
            ann["StationCode"] = ann["StationId"].map(code).fillna("")
        sensor = {"InducedAnomaly", "SensorFault"}
        if "IsAnomaly" in ann:
            ann = ann[ann.IsAnomaly.astype(str).str.strip().str.lower().isin(["true", "t", "1"])]
        else:
            ann = ann[ann.Category.isin(sensor)]
        for _, a in ann.iterrows():
            start = pd.Timestamp(a["StartsAt"])
            start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
            if a.get("EndsAt"):
                end = pd.Timestamp(a["EndsAt"])
                end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
            else:
                end = start + pd.Timedelta("10min")
            target = a.get("StationCode") or None
            if not target and a.get("StationId"):
                raise ValueError(f"Unknown station: {a['StationId']}")
            for station in ([target] if target else stations):
                rows.append({"stanice": station, "od": start, "do": end, "zdroj": "StationAnnotations",
                             "oblast": "senzor" if a["Category"] in sensor else "provoz",
                             "typ": a["Category"] + ": " + str(a.get("Title", ""))})
    frame = pd.DataFrame(rows, columns=["stanice", "od", "do", "zdroj", "typ", "oblast"])
    # Useky tehoz typu u tehoz stanice oddelene nejvyse 60 min (napr. kolisani napeti pri vybijeni baterie,
    # opakovane restarty) tvori jednu udalost.
    merged = []
    for (_, _), group in frame.sort_values("od").groupby(["stanice", "typ"], sort=False):
        cur = None
        for _, r in group.iterrows():
            if cur is not None and r["typ"] == "podpeti_napajeni" and r["od"] - cur["do"] <= pd.Timedelta("60min"):
                cur["do"] = max(cur["do"], r["do"])
            else:
                if cur is not None:
                    merged.append(cur)
                cur = r.to_dict()
        if cur is not None:
            merged.append(cur)
    return pd.DataFrame(merged, columns=frame.columns).sort_values(["stanice", "od"]).reset_index(drop=True)


def grid(samples: pd.DataFrame, column: str) -> pd.DataFrame:
    ok = samples["Sps30Status"].isin(OK) if column.startswith(("Pm", "Number", "Typical")) else True
    s = samples[ok]
    w = s.pivot_table(index="MeasuredAt", columns="StationCode", values=column, aggfunc="mean").sort_index()
    full = pd.date_range(samples.MeasuredAt.min(), samples.MeasuredAt.max(), freq=f"{SAMPLE_SECONDS}s", tz="UTC")
    return w.reindex(index=full, columns=sorted(samples.StationCode.unique()))

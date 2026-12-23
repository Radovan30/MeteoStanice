"""D7 Vypadky a zpozdeni: mezera v casove rade vzorku delsi nez 60 s a vzorky dorucene na server
pozdeji nez 60 s po zmereni (CreatedAt - MeasuredAt).

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d7_vypadky <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D7_vypadky.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import SAMPLE_SECONDS


def d7_gaps(samples: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for station, g in samples.groupby("StationCode"):
        t = g["MeasuredAt"].drop_duplicates().sort_values().reset_index(drop=True)
        d = t.diff().dt.total_seconds()
        for i in np.flatnonzero(d.to_numpy() > 60):
            step = pd.Timedelta(seconds=SAMPLE_SECONDS)
            rows.append({"stanice": station, "metoda": "D7 výpadek", "od": t[i - 1] + step, "do": t[i] - step,
                         "trvani_s": d[i] - SAMPLE_SECONDS, "max_hodnota": np.nan})
        delay = (g["CreatedAt"] - g["MeasuredAt"]).dt.total_seconds()
        late = g[delay > 60]
        if len(late):
            for _, part in late.groupby((late["MeasuredAt"].diff().dt.total_seconds() > SAMPLE_SECONDS).cumsum()):
                rows.append({"stanice": station, "metoda": "D7 pozdní doručení", "od": part["MeasuredAt"].min(),
                             "do": part["MeasuredAt"].max(), "trvani_s": (part["MeasuredAt"].max() - part["MeasuredAt"].min()).total_seconds() + SAMPLE_SECONDS,
                             "max_hodnota": float(delay[part.index].max())})
    return pd.DataFrame(rows, columns=["stanice", "metoda", "od", "do", "trvani_s", "max_hodnota"])


from . import samostatne


def main() -> None:
    args, samples, labels, pm = samostatne.prepare("D7 výpadky a zpoždění")
    samostatne.finish(args, d7_gaps(samples), labels, pm, "D7 výpadky a zpoždění")


if __name__ == "__main__":
    main()

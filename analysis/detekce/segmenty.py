"""Prevod priznaku detektoru na segmenty, klasifikace Hampelovych segmentu a skladani epizod.

  segments()     souvisle useky oznacenych vzorku (mezery do PARAMS["slouceni_segmentu_s"] se slouci)
  classify()     segment D2: spolecna udalost / lokalni-technicka / jedna stanice
  episodes()     segmenty D1-D4 vsech stanic prekryvajici se v case -> epizody a jejich klasifikace
  local_times()  sloupce od/do v mistnim case pro vystupni tabulky

Popis: docs/metody/segmenty_a_epizody.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import LOCAL_TZ, PARAMS, SAMPLE_SECONDS


def segments(flags: pd.DataFrame, values: pd.DataFrame, method: str) -> pd.DataFrame:
    merge = pd.Timedelta(seconds=PARAMS["slouceni_segmentu_s"])
    rows = []
    for station in flags.columns:
        times = flags.index[flags[station].fillna(False).to_numpy()]
        if len(times) == 0:
            continue
        start = prev = times[0]
        for t in list(times[1:]) + [None]:
            if t is not None and t - prev <= merge:
                prev = t
                continue
            part = values.loc[start:prev, station]
            rows.append({"stanice": station, "metoda": method, "od": start, "do": prev,
                         "trvani_s": (prev - start).total_seconds() + SAMPLE_SECONDS,
                         "max_hodnota": float(part.max()) if part.notna().any() else np.nan})
            if t is not None:
                start = prev = t
    return pd.DataFrame(rows, columns=["stanice", "metoda", "od", "do", "trvani_s", "max_hodnota"])


def classify(seg: pd.DataFrame, cross: pd.DataFrame) -> pd.DataFrame:
    """Hampel segment: spolecna udalost (>= 2 stanice soucasne, bez D3) nebo lokalni/technicka."""
    hampel = seg[seg["metoda"] == "D2 Hampel"].copy()
    tolerance = pd.Timedelta("1min")
    labels = []
    for _, row in hampel.iterrows():
        others = hampel[(hampel["stanice"] != row["stanice"]) & (hampel["od"] <= row["do"] + tolerance)
                        & (hampel["do"] >= row["od"] - tolerance)]
        has_cross = bool(cross.loc[row["od"] - tolerance: row["do"] + tolerance, row["stanice"]].any())
        if has_cross:
            labels.append("lokální/technická (odchylka od ostatních)")
        elif others["stanice"].nunique() >= 1:
            labels.append("společná událost (≥ 2 stanice)")
        else:
            labels.append("jen jedna stanice, malá odchylka")
    hampel["klasifikace"] = labels
    return hampel


def episodes(seg: pd.DataFrame, labels: pd.DataFrame, gap: str = "5min") -> pd.DataFrame:
    """Slouci segmenty D1-D4 vsech stanic, ktere se v case prekryvaji (s toleranci `gap`), do epizod
    a epizodu klasifikuje:
      technicka (dolozena)      prekryv s referencni technickou anomalii nebo hodnota mimo rozsah senzoru (D1)
      jedna stanice             priznaky jen u jedne stanice, ostatni bez priznaku => lokalni zdroj nebo
                                technicka anomalie, k overeni (podezrela)
      spolecna udalost          priznaky u >= 2 stanic => skutecna zmena ovzdusi; priznak D3 zde jen ukazuje,
                                ze se stanice na kratkem meritku lisi (nehomogenni oblak, ruzne zpozdeni)"""
    parts = seg[seg["metoda"].isin(["D1 rozsah", "D2 Hampel", "D3 mezi stanicemi", "D4 zamrzlá hodnota"])]
    # Izolovany jeden 10s vzorek oznaceny jen Hamplem je prevazne chvost sumu senzoru; do epizod nevstupuje
    # (pocet se vykazuje zvlast v hodnoceni metod).
    single = (parts["metoda"] == "D2 Hampel") & (parts["trvani_s"] <= SAMPLE_SECONDS)
    parts = parts[~single].sort_values("od").reset_index(drop=True)
    tol = pd.Timedelta(gap)
    rows, current = [], None
    for _, s in parts.iterrows():
        if current is not None and s["od"] <= current["do"] + tol:
            current["do"] = max(current["do"], s["do"])
            current["stanice"].add(s["stanice"])
            current["metody"].add(s["metoda"].split()[0])
            current["max"] = np.nanmax([current["max"], s["max_hodnota"]])
            current["segmenty"].append(s)
        else:
            if current is not None:
                rows.append(current)
            current = {"od": s["od"], "do": s["do"], "stanice": {s["stanice"]}, "metody": {s["metoda"].split()[0]},
                       "max": s["max_hodnota"], "segmenty": [s]}
    if current is not None:
        rows.append(current)
    out = []
    for e in rows:
        documented = len(labels) and bool(((labels["od"] <= e["do"]) & (labels["do"] >= e["od"])
                                           & labels["stanice"].isin(e["stanice"])).any())
        if documented:
            kind = "technická (doložená)"
        elif len(e["stanice"]) >= 2:
            # soucasne u vice stanic = skutecna zmena ovzdusi, i kdyz presahne rozsah senzoru (D1)
            kind = "společná událost (≥ 2 stanice)"
        elif "D1" in e["metody"]:
            kind = "technická (hodnota mimo rozsah senzoru)"
        elif len(e["stanice"]) == 1:
            kind = "jedna stanice (podezřelá, k ověření)"
        else:
            kind = "společná událost (≥ 2 stanice)"
        out.append({"od": e["od"], "do": e["do"], "trvani_min": round((e["do"] - e["od"]).total_seconds() / 60 + 1 / 6, 1),
                    "stanice": ", ".join(sorted(e["stanice"])), "metody": ", ".join(sorted(e["metody"])),
                    "max_pm25": round(float(e["max"]), 1), "klasifikace": kind})
    return pd.DataFrame(out)


def local_times(frame: pd.DataFrame) -> pd.DataFrame:
    """Sloupce od/do (UTC) jako text v mistnim case (SEC/SELC) pro vystupni CSV."""
    if frame.empty:
        return frame
    return frame.assign(**{c: pd.to_datetime(frame[c], utc=True).dt.tz_convert(LOCAL_TZ).dt.strftime("%Y-%m-%d %H:%M:%S")
                           for c in ("od", "do") if c in frame})

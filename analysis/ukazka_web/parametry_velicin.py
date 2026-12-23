"""Parametry detektoru D1-D4 pro vsechny merene veliciny (jen pro webovou ukazku, NE pro diplomovou praci).

Odvozeni z exportu dat (stejna data jako v praci, od 18. 11. 2026 19:40 UTC):
  * D1 rozsah: PM 0-1000 ug/m3 (merici rozsah SPS30); teplota, vlhkost a tlak stejne meze jako MeteoStanice.Quality.
  * D2 Hampel: okno 31 vzorku a k = 4 jako u PM2,5. Minimalni sum PM2,5 0,5 ug/m3 odpovida kvantilu q lokalni
    robustni skaly (1,4826*MAD v okne). Pro kazdou velicinu se vezme stejny kvantil jeji skaly; u teploty, vlhkosti
    a tlaku se pak nasobek 1-4x zvysuje, dokud pocet useku D2 za den neni nejvyse jako u PM2,5.
    Relativni slozka (5 % medianu) jen u PM, kde sum roste s koncentraci.
  * D3 porovnani stanic: PM log-pomer jako PM2,5; teplota, vlhkost a tlak rozdil od medianu stanic minus klouzavy
    6h zaklad (stale posuny senzoru i nadmorske vysky odecte zaklad). Absolutni prah = 99,9% kvantil |rezidua|
    zaokrouhleny nahoru; minimalni skala = typicka skala rezidui.
  * D4 zamrzla hodnota: 30 stejnych vzorku (5 min) pro vsechny veliciny; prirozene behy stejnych hodnot maji nejvyse 5 vzorku.

Spusteni (ze slozky analysis):  python -m ukazka_web.parametry_velicin <slozka_s_exporty> <vystup> [--from ...]
Vystup: parametry_velicin.csv, prahy_d2_citlivost.csv, pocty_segmentu.csv (ocekavane hodnoty pro testy C#).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from detekce import data as ddata
from detekce.parametry import OK, SAMPLE_SECONDS
from detekce.segmenty import segments

CHANNELS = {  # kod: (sloupec, stav senzoru, rozsah D1, rezim D3)
    "pm1": ("Pm1", "Sps30Status", (0, 1000), "log"),
    "pm25": ("Pm25", "Sps30Status", (0, 1000), "log"),
    "pm4": ("Pm4", "Sps30Status", (0, 1000), "log"),
    "pm10": ("Pm10", "Sps30Status", (0, 1000), "log"),
    "temperature": ("TemperatureCelsius", "Sht40Status", (-40, 70), "diff"),
    "humidity": ("HumidityPercent", "Sht40Status", (0, 100), "diff"),
    "pressure": ("PressureHpa", "Bmp280Status", (850, 1100), "diff"),
}
WINDOW, K2, K3, FLAT = 31, 4.0, 6.0, 30
PM_FLOOR, PM_REL, PM_ABS3, PM_MINSCALE = 0.5, 0.05, 5.0, 0.03
METEO_ABS3 = {"temperature": 1.0, "humidity": 5.0, "pressure": 0.5}      # 99,9% kvantil |rezidua| zaokrouhleny nahoru
METEO_MINSCALE = {"temperature": 0.05, "humidity": 0.3, "pressure": 0.025}  # typicka skala rezidui


def grid(samples, code):
    column, sensor = CHANNELS[code][:2]
    s = samples[samples[sensor].fillna("").isin(OK)]
    full = pd.date_range(samples.MeasuredAt.min(), samples.MeasuredAt.max(), freq=f"{SAMPLE_SECONDS}s", tz="UTC")
    w = s.pivot_table(index="MeasuredAt", columns="StationCode", values=column, aggfunc="mean").sort_index()
    return w.reindex(index=full, columns=sorted(samples.StationCode.unique()))


def local_scale(s):
    med = s.rolling(WINDOW, center=True, min_periods=WINDOW // 2 + 1).median()
    return (s - med).abs().rolling(WINDOW, center=True, min_periods=WINDOW // 2 + 1).median() * 1.4826


def hampel(s, floor, rel):
    med = s.rolling(WINDOW, center=True, min_periods=WINDOW // 2 + 1).median()
    mad = (s - med).abs().rolling(WINDOW, center=True, min_periods=WINDOW // 2 + 1).median() * 1.4826
    return ((s - med).abs() > K2 * np.maximum(mad, np.maximum(floor, rel * med.abs()))) & s.notna()


def cross(g, mode, abs3, minscale):
    m1 = g.resample("1min").median()
    center = m1.median(axis=1, skipna=False)
    flags = {}
    for st in m1.columns:
        if mode == "log":
            r = np.log((m1[st] + 1) / (center + 1))
            base = r.rolling("6h", center=True, min_periods=30).median()
            res = r - base
            dev = (m1[st] - ((center + 1) * np.exp(base) - 1)).abs()
        else:
            r = m1[st] - center
            res = r - r.rolling("6h", center=True, min_periods=30).median()
            dev = res.abs()
        sc = 1.4826 * np.nanmedian(np.abs(res - np.nanmedian(res)))
        sc = minscale if np.isnan(sc) else max(sc, minscale)
        flags[st] = (res.abs() > K3 * sc) & (dev > abs3)
    return pd.DataFrame(flags).reindex(g.index, method="ffill").fillna(False).astype(bool)


def flatline(g):
    out = {}
    for st in g.columns:
        s = g[st]
        same = s.diff().eq(0)
        rid = (~same).cumsum()
        run = same.groupby(rid).transform("sum") + 1
        out[st] = same.groupby(rid).transform("any") & (run >= FLAT) & s.notna()
    return pd.DataFrame(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder"); ap.add_argument("out"); ap.add_argument("--from", dest="date_from")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    samples, _, _ = ddata.load(Path(a.folder), a.date_from, None)
    for c in ("PressureHpa", "Pm4", "Pm10"):
        samples[c] = pd.to_numeric(samples[c].replace("", np.nan), errors="coerce")
    G = {c: grid(samples, c) for c in CHANNELS}
    days = (G["pm25"].index[-1] - G["pm25"].index[0]).total_seconds() / 86400
    n_st = G["pm25"].shape[1]

    pm_scale = pd.concat([local_scale(G["pm25"][st]) for st in G["pm25"].columns]).dropna()
    q = float((pm_scale < PM_FLOOR).mean())
    pm_rate = len(segments(G["pm25"].apply(lambda s: hampel(s, PM_FLOOR, PM_REL)), G["pm25"], "D2")) / days / n_st

    params, sens = [], []
    for code, (column, sensor, rng, mode) in CHANNELS.items():
        g = G[code]
        if code.startswith("pm"):
            floor, rel, abs3, minscale = PM_FLOOR, PM_REL, PM_ABS3, PM_MINSCALE
        else:
            base = float(pd.concat([local_scale(g[st]) for st in g.columns]).dropna().quantile(q))
            floor, rel, abs3, minscale = None, 0.0, METEO_ABS3[code], METEO_MINSCALE[code]
            for mult in (1, 2, 3, 4):
                f = round(base * mult, 3)
                rate = len(segments(g.apply(lambda s: hampel(s, f, 0.0)), g, "D2")) / days / n_st
                sens.append({"velicina": code, "nasobek": mult, "min_sum": f, "useku_D2_za_den_na_stanici": round(rate, 2)})
                if floor is None and rate <= pm_rate:
                    floor = f
            floor = floor if floor is not None else round(base * 4, 3)
        params.append({"velicina": code, "sloupec": column, "senzor": sensor, "D1_min": rng[0], "D1_max": rng[1],
                       "D2_okno": WINDOW, "D2_k": K2, "D2_min_sum": floor, "D2_min_sum_rel": rel, "D3_rezim": mode,
                       "D3_k": K3, "D3_abs": abs3, "D3_min_skala": minscale, "D4_vzorku": FLAT})

    counts = []
    for p in params:
        code, g = p["velicina"], G[p["velicina"]]
        flags = {"D1": (g < p["D1_min"]) | (g > p["D1_max"]),
                 "D2": g.apply(lambda s: hampel(s, p["D2_min_sum"], p["D2_min_sum_rel"])),
                 "D3": cross(g, p["D3_rezim"], p["D3_abs"], p["D3_min_skala"]),
                 "D4": flatline(g)}
        for method, f in flags.items():
            seg = segments(f, g, method)
            for st in g.columns:
                counts.append({"velicina": code, "metoda": method, "stanice": st, "segmentu": int((seg["stanice"] == st).sum())})

    pd.DataFrame(params).to_csv(out / "parametry_velicin.csv", index=False)
    pd.DataFrame(sens).to_csv(out / "prahy_d2_citlivost.csv", index=False)
    pd.DataFrame(counts).to_csv(out / "pocty_segmentu.csv", index=False)
    print(f"kvantil skaly pro minimalni sum: {q:.3f}; useku D2 PM2,5 za den na stanici: {pm_rate:.2f}")
    print(pd.DataFrame(params)[["velicina", "D2_min_sum", "D3_abs", "D3_min_skala"]].to_string(index=False))
    print(pd.DataFrame(counts).pivot_table(index="velicina", columns="metoda", values="segmentu", aggfunc="sum").to_string())


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Detekce anomalii v surovych 10s vzorcich (SensorSamples) a vyhodnoceni detektoru.

Vstup:  slozka s exporty tabulek PostgreSQL (SensorSamples*, Stations*, DeviceEvents*,
        volitelne StationAnnotations* pro referencni anotace).
Vystup: tabulky (CSV), grafy (SVG + PNG 300 dpi), vysledky.json.

Detektory (PM2,5, kazda stanice zvlast; parametry v PARAMS):
  D1 rozsah        hodnota mimo merici rozsah senzoru (PM 0-1000 ug/m3, RH 0-100 %, ...)
  D2 Hampel        |x - klouzavy median| > k * max(1,4826*MAD, minimalni sum); okno centrovane, liche
  D3 mezi stanicemi  (1min mediany) log-pomer stanice proti medianu vsech stanic se odchyli od sveho klouzaveho
                   zakladu o vic nez k robustnich smerodatnych odchylek a zaroven o vic nez dany
                   absolutni rozdil (lokalni nebo technicka anomalie jedne stanice)
  D4 zamrzla hodnota  stejna hodnota N po sobe jdoucich vzorku
  D5 CUSUM         oboustranny CUSUM hodinovych medianu log-pomeru proti ostatnim po odecteni
                   vztahu na koncentraci z treninkove poloviny dat (drift, zmena urovne jedne stanice)
  D6 Isolation Forest  10min priznaky (uroven, rozdil od ostatnich, variabilita, RH, pomer PM1/PM2,5,
                   typicka velikost); uceni jen na chronologicky prvni casti dat
  D7 vypadky a zpozdeni  mezera ve 10s mrizce > 60 s, doruceni pozdeji nez 60 s

Klasifikace segmentu D2: soucasne u >= 2 stanic a bez priznaku D3 => "spolecna udalost"
(pravdepodobne skutecna zmena ovzdusi); jen u jedne stanice nebo s priznakem D3 => "lokalni/technicka".
Detekovana odlehla hodnota neni automaticky chybne mereni.

Referencni anotace (pro precision, recall, zpozdeni detekce):
  - StationAnnotations kategorie InducedAnomaly a SensorFault (rucne zapsane zasahy),
  - technicke stavy doložene udalostmi v DeviceEvents (napajeni z baterie s podpetim).
Bez anotaci se metriky presnosti nepocitaji; vypise se jen pocet a shoda detekci.

Pouziti:
  python anomaly_detection.py "C:\\...\\Databaze_csv" vysledky_detekce --from 2026-11-18T19:40:00
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from prepare_db_export import (EVENT_COLUMNS, SAMPLE_COLUMNS, STATION_COLUMNS, power_windows, read_table,  # noqa: E402
                               single)

SAMPLE_SECONDS = 10
LOCAL_TZ = "Europe/Prague"
OK = {"OK", "None", ""}
STYLES = [("#4A90D9", "-", "o"), ("#EF8B3B", "--", "s"), ("#D2609A", ":", "^")]

PARAMS = {
    "rozsah_pm": (0.0, 1000.0),
    "hampel_okno_vzorku": 31,          # 5 min (liche, centrovane)
    "hampel_k": 4.0,                   # k = 3 dava u 10s dat mnoho jednovzorkovych spicek ze sumu (viz citlivost)
    "hampel_min_sum": 0.5,             # ug/m3: dolni mez skaly (pri cistem vzduchu je MAD ~ 0)
    "hampel_min_sum_rel": 0.05,        # nebo 5 % klouzaveho medianu
    "mezi_stanicemi_zaklad": "6h",     # klouzavy zaklad log-pomeru (pomale rozdily mezi senzory)
    "mezi_stanicemi_k": 6.0,
    "mezi_stanicemi_abs": 5.0,
    "mezi_stanicemi_min_skala": 0.03,  # dolni mez robustni skaly log-pomeru (asi 3 %)         # ug/m3: minimalni absolutni rozdil proti ocekavani
    "zamrzla_vzorku": 30,              # 5 min stejne hodnoty
    "cusum_trenink_podil": 0.5,       # chronologicky prvni polovina dat
    "cusum_k": 0.5,
    "cusum_h": 5.0,
    "iforest_podil": 0.005,
    "iforest_trenink": 0.6,
    "slouceni_segmentu_s": 60,
}


# ----------------------------------------------------------------------------------- data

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


def reference_labels(folder: Path, events: pd.DataFrame, code: dict, guid: dict, samples: pd.DataFrame) -> pd.DataFrame:  # noqa: ARG001
    """Referencni anomalie: technicke stavy z DeviceEvents + rucni anotace (InducedAnomaly, SensorFault)."""
    rows = []
    stations = sorted(samples["StationCode"].dropna().unique())
    for station_id, start, end in power_windows(events):
        rows.append({"stanice": code.get(station_id), "od": start, "do": min(end, samples["MeasuredAt"].max()),
                     "zdroj": "DeviceEvents", "typ": "podpeti_napajeni"})
    files = sorted(folder.glob("StationAnnotations*.csv"))
    if files and files[-1].stat().st_size > 0:
        first = files[-1].read_text(encoding="utf-8", errors="ignore")[:3]
        if first == "Id,":
            # export z API /api/annotations/export.csv (se zahlavim, kod stanice, casy UTC)
            ann = pd.read_csv(files[-1], keep_default_na=False).rename(
                columns={"StartsAtUtc": "StartsAt", "EndsAtUtc": "EndsAt"})
        else:
            # export tabulky z databaze bez zahlavi (poradi podle migrace AddUploadDiagnosticsAndAnnotations)
            ann = pd.read_csv(files[-1], header=None, keep_default_na=False,
                              names=["Id", "StationId", "StartsAt", "EndsAt", "Category", "Title", "Description",
                                     "AffectedChannels", "IsAnomaly", "Author", "CreatedAt", "UpdatedAt"])
            ann["StationCode"] = ann["StationId"].map(code).fillna("")
        ann = ann[ann["Category"].isin(["InducedAnomaly", "SensorFault"])]
        for _, a in ann.iterrows():
            start = pd.Timestamp(a["StartsAt"])
            start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
            if a.get("EndsAt"):
                end = pd.Timestamp(a["EndsAt"])
                end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
            else:
                end = start + pd.Timedelta("10min")
            target = a.get("StationCode") or None
            for station in ([target] if target else stations):
                rows.append({"stanice": station, "od": start, "do": end, "zdroj": "StationAnnotations",
                             "typ": a["Category"] + ": " + str(a.get("Title", ""))})
    return pd.DataFrame(rows, columns=["stanice", "od", "do", "zdroj", "typ"])


def grid(samples: pd.DataFrame, column: str) -> pd.DataFrame:
    ok = samples["Sps30Status"].isin(OK) if column.startswith(("Pm", "Number", "Typical")) else True
    s = samples[ok]
    w = s.pivot_table(index="MeasuredAt", columns="StationCode", values=column, aggfunc="mean").sort_index()
    full = pd.date_range(w.index.min(), w.index.max(), freq=f"{SAMPLE_SECONDS}s", tz="UTC")
    return w.reindex(full)


# ----------------------------------------------------------------------------------- detektory

def d1_range(pm: pd.DataFrame) -> pd.DataFrame:
    low, high = PARAMS["rozsah_pm"]
    return (pm < low) | (pm > high)


def hampel(series: pd.Series, window: int, k: float) -> pd.Series:
    med = series.rolling(window, center=True, min_periods=window // 2 + 1).median()
    mad = (series - med).abs().rolling(window, center=True, min_periods=window // 2 + 1).median() * 1.4826
    floor = np.maximum(PARAMS["hampel_min_sum"], PARAMS["hampel_min_sum_rel"] * med.abs())
    scale = np.maximum(mad, floor)
    return ((series - med).abs() > k * scale) & series.notna()


def d2_hampel(pm: pd.DataFrame, window: int | None = None, k: float | None = None) -> pd.DataFrame:
    window = window or PARAMS["hampel_okno_vzorku"]
    k = k or PARAMS["hampel_k"]
    return pm.apply(lambda s: hampel(s, window, k))


def log_ratio(pm: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """1min mediany; log((y+1)/(c+1)) proti medianu VSECH stanic c (pri 3 stanicich odolny vuci
    odchylce jedne z nich - median dvou ostatnich by byl jejich prumer a odchylka jedne stanice by se
    prenesla do reference ostatnich). Od log-pomeru se odecte klouzavy zaklad (pomale rozdily senzoru)."""
    pm1 = pm.resample("1min").median()
    center = pm1.median(axis=1, skipna=False)
    ratios, expected = {}, {}
    for station in pm1.columns:
        r = np.log((pm1[station] + 1) / (center + 1))
        base = r.rolling(PARAMS["mezi_stanicemi_zaklad"], center=True, min_periods=30).median()
        ratios[station] = r - base
        expected[station] = (center + 1) * np.exp(base) - 1
    return pd.DataFrame(ratios), pd.DataFrame(expected)


def d3_cross(pm: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    resid, expected = log_ratio(pm)
    pm1 = pm.resample("1min").median()
    flags, scales = {}, {}
    for station in pm.columns:
        r = resid[station]
        # Stanice, ktera lezi uprostred, je casto sama medianem (r = 0) a jeji MAD vychazi 0;
        # proto dolni mez robustni skaly.
        scale = max(1.4826 * np.nanmedian(np.abs(r - np.nanmedian(r))), PARAMS["mezi_stanicemi_min_skala"])
        scales[station] = float(scale)
        flags[station] = (r.abs() > PARAMS["mezi_stanicemi_k"] * scale) & \
                         ((pm1[station] - expected[station]).abs() > PARAMS["mezi_stanicemi_abs"])
    # zpet na 10s mrizku (cela minuta)
    flags = pd.DataFrame(flags).reindex(pm.index, method="ffill").fillna(False).astype(bool)
    return flags, resid, scales


def d4_flatline(pm: pd.DataFrame) -> pd.DataFrame:
    n = PARAMS["zamrzla_vzorku"]
    out = {}
    for station in pm.columns:
        s = pm[station]
        same = s.diff().eq(0)
        run_id = (~same).cumsum()
        run_len = same.groupby(run_id).transform("sum") + 1
        out[station] = same.groupby(run_id).transform("any") & (run_len >= n) & s.notna()
    return pd.DataFrame(out)


def d5_cusum(pm: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """CUSUM hodinovych medianu log-pomeru stanice proti medianu OSTATNICH stanic.
    Pomer stanic zavisi na koncentraci (ruzna odezva senzoru), proto se od nej nejdriv odecte ocekavany
    log-pomer jako funkce koncentrace, odhadnuty jen z treninkove (chronologicky prvni) casti dat
    po pasmech koncentrace. CUSUM pak hleda zmenu mimo tento vztah (drift, posun urovne)."""
    hourly_r, hourly_c = {}, {}
    for station in pm.columns:
        others = pm.drop(columns=station).median(axis=1, skipna=False)
        hourly_r[station] = np.log((pm[station] + 1) / (others + 1)).resample("1h").median()
        hourly_c[station] = np.log1p(others).resample("1h").median()
    r, c = pd.DataFrame(hourly_r), pd.DataFrame(hourly_c)
    train_end = r.index[0] + (r.index[-1] - r.index[0]) * PARAMS["cusum_trenink_podil"]
    edges = np.linspace(np.nanmin(c.to_numpy()), np.nanmax(c.to_numpy()), 9)
    stats_out, cusum = {}, {}
    for station in r.columns:
        train = pd.DataFrame({"r": r[station], "c": c[station]})[r.index < train_end].dropna()
        bands = pd.cut(train["c"], edges, include_lowest=True)
        centers = train.groupby(bands, observed=True)["c"].median()
        levels = train.groupby(bands, observed=True)["r"].median()
        expected = np.interp(c[station], centers.to_numpy(), levels.to_numpy())  # mimo rozsah: krajni hodnota
        resid = r[station] - expected
        train_resid = resid[r.index < train_end].dropna()
        sd = float(1.4826 * np.median(np.abs(train_resid - train_resid.median()))) or 1e-6
        z = (resid / sd).fillna(0)
        up, down, up_v, down_v = 0.0, 0.0, [], []
        for when, v in zip(z.index, z):
            if when == z.index[z.index >= train_end][0]:
                up, down = 0.0, 0.0  # CUSUM bezi od zacatku testovaci casti
            up = max(0.0, up + v - PARAMS["cusum_k"])
            down = min(0.0, down + v + PARAMS["cusum_k"])
            up_v.append(up)
            down_v.append(down)
        cusum[station + "_plus"] = up_v
        cusum[station + "_minus"] = down_v
        alarms = [t for t, u, d in zip(r.index, up_v, down_v) if t >= train_end and (u > PARAMS["cusum_h"] or -d > PARAMS["cusum_h"])]
        stats_out[station] = {"konec_treninku_utc": f"{train_end:%Y-%m-%d %H:%M}", "rozptyl_treninku_MAD": sd,
                              "prvni_alarm_v_testu_utc": f"{alarms[0]:%Y-%m-%d %H:%M}" if alarms else None,
                              "hodin_v_alarmu_v_testu": len(alarms),
                              "koncentrace_mimo_rozsah_treninku_hodin": int((c[station][r.index >= train_end]
                                                                           > train["c"].max()).sum())}
    return pd.DataFrame(cusum, index=r.index), stats_out


def d6_iforest(samples: pd.DataFrame, pm: pd.DataFrame, resid: pd.DataFrame) -> pd.DataFrame:
    from sklearn.ensemble import IsolationForest

    frames = []
    for station in pm.columns:
        g = samples[samples["StationCode"] == station].set_index("MeasuredAt")
        f = pd.DataFrame({
            "log_pm25": np.log1p(pm[station].resample("10min").mean()),
            "rozdil_od_ostatnich": resid[station].resample("10min").mean(),  # 1min rezidua -> 10min
            "variabilita": np.log1p(pm[station].resample("10min").std()),
            "rh": g["HumidityPercent"].resample("10min").mean(),
            "pm1_pm25": (g["Pm1"] / g["Pm25"].where(g["Pm25"] > 0.5)).resample("10min").median(),
            "velikost": g["TypicalParticleSize"].resample("10min").median(),
        }).dropna()
        f["stanice"] = station
        frames.append(f)
    data = pd.concat(frames)
    features = data.drop(columns="stanice")
    cut = data.index.min() + (data.index.max() - data.index.min()) * PARAMS["iforest_trenink"]
    model = IsolationForest(n_estimators=300, contamination=PARAMS["iforest_podil"], random_state=20261203)
    model.fit(features[data.index < cut])
    data["skore"] = -model.score_samples(features)
    data["anomalie"] = model.predict(features) == -1
    data["cast"] = np.where(data.index < cut, "trenink", "test")
    return data


def d7_gaps(samples: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for station, g in samples.groupby("StationCode"):
        t = g["MeasuredAt"].drop_duplicates().sort_values().reset_index(drop=True)
        d = t.diff().dt.total_seconds()
        for i in np.flatnonzero(d.to_numpy() > 60):
            rows.append({"stanice": station, "metoda": "D7 výpadek", "od": t[i - 1], "do": t[i],
                         "trvani_s": d[i], "max_hodnota": np.nan})
        delay = (g["CreatedAt"] - g["MeasuredAt"]).dt.total_seconds()
        late = g[delay > 60]
        if len(late):
            for _, part in late.groupby((late["MeasuredAt"].diff().dt.total_seconds() > 60).cumsum()):
                rows.append({"stanice": station, "metoda": "D7 pozdní doručení", "od": part["MeasuredAt"].min(),
                             "do": part["MeasuredAt"].max(), "trvani_s": (part["MeasuredAt"].max() - part["MeasuredAt"].min()).total_seconds(),
                             "max_hodnota": float(delay[late.index].max())})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------- segmenty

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
    return pd.DataFrame(rows)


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
        documented = len(labels) and bool(((labels["od"] <= e["do"]) & (labels["do"] >= e["od"])).any())
        if documented or "D1" in e["metody"]:
            kind = "technická (doložená)"
        elif len(e["stanice"]) == 1:
            kind = "jedna stanice (podezřelá, k ověření)"
        else:
            kind = "společná událost (≥ 2 stanice)"
        out.append({"od": e["od"], "do": e["do"], "trvani_min": round((e["do"] - e["od"]).total_seconds() / 60 + 1 / 6, 1),
                    "stanice": ", ".join(sorted(e["stanice"])), "metody": ", ".join(sorted(e["metody"])),
                    "max_pm25": round(float(e["max"]), 1), "klasifikace": kind})
    return pd.DataFrame(out)


def evaluate(seg: pd.DataFrame, labels: pd.DataFrame, days: float) -> pd.DataFrame:
    """Udalostni hodnoceni: detekovana referencni anomalie = prekryv s alespon jednim segmentem metody.
    Precision = podil segmentu, ktere se prekryvaji s referencni anomalii (jen pokud jsou anotace)."""
    rows = []
    for method, part in seg.groupby("metoda"):
        tp_labels, delays = 0, []
        for _, lab in labels.iterrows():
            hit = part[(part["stanice"] == lab["stanice"]) & (part["od"] <= lab["do"]) & (part["do"] >= lab["od"])]
            if len(hit):
                tp_labels += 1
                delays.append(max(0.0, (hit["od"].min() - lab["od"]).total_seconds()))
        matched = 0
        for _, s in part.iterrows():
            lab = labels[(labels["stanice"] == s["stanice"]) & (labels["od"] <= s["do"]) & (labels["do"] >= s["od"])]
            matched += int(len(lab) > 0)
        row = {"metoda": method, "segmentu": len(part), "segmentu_za_den": round(len(part) / days, 2),
               "z_toho_jeden_vzorek": int((part["trvani_s"] <= SAMPLE_SECONDS).sum()),
               "referencnich_anomalii": len(labels)}
        if len(labels):
            recall = tp_labels / len(labels)
            precision = matched / len(part) if len(part) else np.nan
            row.update({"zachyceno": tp_labels, "recall": round(recall, 3),
                        # Jen orientacne: bez uplnych anotaci nejde odlisit falesny poplach od nezapsane skutecne udalosti.
                        "podil_segmentu_na_znamych": round(precision, 3),
                        "zpozdeni_detekce_s_median": float(np.median(delays)) if delays else np.nan})
        rows.append(row)
    return pd.DataFrame(rows)


def hampel_sensitivity(pm: pd.DataFrame, labels: pd.DataFrame, days: float) -> pd.DataFrame:
    rows = []
    for minutes in (1, 3, 5, 15, 30):
        window = 6 * minutes + 1
        for k in (3.0, 4.0, 5.0):
            seg = segments(d2_hampel(pm, window, k), pm, "Hampel")
            row = {"okno_min": minutes, "okno_vzorku": window, "k": k,
                   "segmentu_za_den_na_stanici": round(len(seg) / days / pm.shape[1], 2)}
            for _, lab in labels.iterrows():
                hit = seg[(seg["stanice"] == lab["stanice"]) & (seg["od"] <= lab["do"]) & (seg["do"] >= lab["od"])]
                row[f"zachyceno_{lab['typ']}_{lab['od']:%d.%m.}"] = bool(len(hit))
            rows.append(row)
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------- grafy

def save(fig, out: Path, name: str) -> None:
    fig.savefig(out / "Grafy" / f"{name}.svg")
    fig.savefig(out / "Grafy" / f"{name}.png", dpi=300)
    plt.close(fig)


def plot_zoom(pm: pd.DataFrame, seg: pd.DataFrame, start: str, end: str, title: str, name: str, out: Path,
              log: bool = False) -> None:
    part = pm.loc[pd.Timestamp(start, tz="UTC"): pd.Timestamp(end, tz="UTC")]
    if part.empty:
        return
    fig, ax = plt.subplots(figsize=(10, 4))
    markers = {"D1 rozsah": ("X", 60), "D2 Hampel": ("o", 22), "D3 mezi stanicemi": ("D", 26)}
    for i, station in enumerate(part.columns):
        color, style, _ = STYLES[i % 3]
        local = part[station].tz_convert(LOCAL_TZ)
        ax.plot(local.index, local.to_numpy(), color=color, linestyle=style, linewidth=1.2, label=station)
        for method, (marker, size) in markers.items():
            s = seg[(seg["stanice"] == station) & (seg["metoda"] == method)]
            mask = pd.Series(False, index=part.index)
            for _, row in s.iterrows():
                mask |= (part.index >= row["od"]) & (part.index <= row["do"])
            pts = part.loc[mask, station].tz_convert(LOCAL_TZ)
            if len(pts):
                ax.scatter(pts.index, pts.to_numpy(), marker=marker, s=size, facecolors="none", edgecolors=color,
                           linewidths=0.9, label=f"{station}: {method}")
    if log:
        ax.set_yscale("log")
    ax.set_title(title)
    ax.set_ylabel("PM2,5 [µg/m³]" + (" (log. osa)" if log else ""))
    ax.set_xlabel("Čas (SEČ)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, name)


def plot_cross(resid: pd.DataFrame, scales: dict, out: Path) -> None:
    fig, axes = plt.subplots(len(resid.columns), 1, figsize=(11, 2.4 * len(resid.columns)), sharex=True)
    for ax, (i, station) in zip(np.atleast_1d(axes), enumerate(resid.columns)):
        color, style, _ = STYLES[i % 3]
        r = resid[station].resample("1min").median().tz_convert(LOCAL_TZ)
        limit = PARAMS["mezi_stanicemi_k"] * scales[station]
        ax.plot(r.index, r.to_numpy(), color=color, linewidth=0.6)
        ax.axhline(limit, color="black", linestyle="--", linewidth=0.8, label=f"±{PARAMS['mezi_stanicemi_k']:g} σ (robustní)")
        ax.axhline(-limit, color="black", linestyle="--", linewidth=0.8)
        ax.set_ylabel("log-poměr\n− základ")
        ax.set_title(station, fontsize=9, loc="left")
        ax.grid(alpha=0.3)
    np.atleast_1d(axes)[0].legend(fontsize=7)
    np.atleast_1d(axes)[-1].set_xlabel("Čas (SEČ)")
    fig.suptitle("PM2,5: odchylka stanice od mediánu všech stanic po odečtení 6h základu (1min mediány)")
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, "03_odchylka_od_ostatnich")


def plot_cusum(cusum: pd.DataFrame, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 3.8))
    stations = sorted({c.rsplit("_", 1)[0] for c in cusum.columns})
    local = cusum.tz_convert(LOCAL_TZ)
    for i, station in enumerate(stations):
        color, style, _ = STYLES[i % 3]
        ax.plot(local.index, local[station + "_plus"], color=color, linestyle=style, label=f"{station} C⁺")
        ax.plot(local.index, local[station + "_minus"], color=color, linestyle=style, alpha=0.5, label=f"{station} C⁻")
    split = local.index[0] + (local.index[-1] - local.index[0]) * PARAMS["cusum_trenink_podil"]
    ax.axvline(split, color="grey", linewidth=1, label="konec tréninku")
    ax.axhline(PARAMS["cusum_h"], color="black", linewidth=0.8, linestyle="--", label=f"práh h = ±{PARAMS['cusum_h']:g}")
    ax.axhline(-PARAMS["cusum_h"], color="black", linewidth=0.8, linestyle="--")
    ax.set_title("CUSUM odchylky od vztahu stanice–ostatní z tréninkové poloviny (drift, posun úrovně)")
    ax.set_ylabel("CUSUM [σ]")
    ax.set_xlabel("Čas (SEČ)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, "04_cusum")


def plot_methods(evaluation: pd.DataFrame, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 3.6))
    e = evaluation.sort_values("segmentu_za_den")
    bars = ax.barh(e["metoda"], e["segmentu_za_den"], color="#4A90D9")
    for bar, value in zip(bars, e["segmentu_za_den"]):
        ax.text(bar.get_width(), bar.get_y() + bar.get_height() / 2, f" {value:g}", va="center", fontsize=8)
    ax.set_xlabel("Počet detekovaných segmentů za den (všechny stanice)")
    ax.set_title("Četnost detekcí podle metody")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    save(fig, out, "05_cetnost_detekci")


def plot_iforest(data: pd.DataFrame, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 3.8))
    for i, (station, g) in enumerate(data.groupby("stanice")):
        color, style, marker = STYLES[i % 3]
        local = g["skore"].tz_convert(LOCAL_TZ)
        ax.plot(local.index, local.to_numpy(), color=color, linestyle=style, linewidth=0.8, label=station)
        an = g[g["anomalie"]]
        ax.scatter(an.index.tz_convert(LOCAL_TZ), an["skore"], marker=marker, color=color, s=18, zorder=3)
    cut = data[data["cast"] == "test"].index.min()
    ax.axvline(cut.tz_convert(LOCAL_TZ), color="black", linestyle="--", linewidth=0.8, label="konec tréninku")
    ax.set_title("Isolation Forest – skóre anomálie 10min intervalů (body = označené)")
    ax.set_ylabel("Skóre (vyšší = neobvyklejší)")
    ax.set_xlabel("Čas (SEČ)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7)
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, "06_isolation_forest")


# ----------------------------------------------------------------------------------- hlavni

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from", dest="date_from")
    parser.add_argument("--to", dest="date_to")
    args = parser.parse_args()
    for sub in ("Tabulky", "Grafy"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    samples, events, labels = load(args.folder, args.date_from, args.date_to)
    pm = grid(samples, "Pm25")
    days = (pm.index.max() - pm.index.min()).total_seconds() / 86400

    cross, resid, scales = d3_cross(pm)
    seg = pd.concat([
        segments(d1_range(pm), pm, "D1 rozsah"),
        segments(d2_hampel(pm), pm, "D2 Hampel"),
        segments(cross, pm, "D3 mezi stanicemi"),
        segments(d4_flatline(pm), pm, "D4 zamrzlá hodnota"),
        d7_gaps(samples),
    ], ignore_index=True)
    cusum, cusum_stats = d5_cusum(pm)
    iforest = d6_iforest(samples, pm, resid)
    if_seg = iforest[iforest["anomalie"]].reset_index().rename(columns={"index": "od"})
    if_rows = pd.DataFrame({"stanice": if_seg["stanice"], "metoda": "D6 Isolation Forest", "od": if_seg["od"],
                            "do": if_seg["od"] + pd.Timedelta("10min"), "trvani_s": 600.0,
                            "max_hodnota": np.expm1(if_seg["log_pm25"])})
    seg = pd.concat([seg, if_rows], ignore_index=True).sort_values(["od", "stanice"])

    classified = classify(seg, cross)
    episode_table = episodes(seg, labels)
    evaluation = evaluate(seg, labels, days)
    sensitivity = hampel_sensitivity(pm, labels, days)

    fmt = lambda f: f.assign(**{c: f[c].dt.tz_convert(LOCAL_TZ).dt.strftime("%Y-%m-%d %H:%M:%S")  # noqa: E731
                                for c in ("od", "do") if c in f})
    fmt(seg).round(3).to_csv(args.out / "Tabulky" / "detekce_segmenty.csv", index=False)
    fmt(classified).round(3).to_csv(args.out / "Tabulky" / "hampel_klasifikace.csv", index=False)
    evaluation.to_csv(args.out / "Tabulky" / "hodnoceni_metod.csv", index=False)
    fmt(episode_table).to_csv(args.out / "Tabulky" / "epizody.csv", index=False)
    sensitivity.to_csv(args.out / "Tabulky" / "citlivost_hampel.csv", index=False)
    fmt(labels).to_csv(args.out / "Tabulky" / "referencni_anomalie.csv", index=False)
    iforest.assign(cas=iforest.index.tz_convert(LOCAL_TZ).strftime("%Y-%m-%d %H:%M")).round(4).to_csv(
        args.out / "Tabulky" / "isolation_forest_10min.csv", index=False)
    cusum.round(3).to_csv(args.out / "Tabulky" / "cusum_hodinove.csv")

    plot_zoom(pm, seg, "2026-11-19T06:30", "2026-11-19T07:15",
              "Technická anomálie: podpětí napájení stanice 001 (19. 11.)", "01_podpeti_19-11", args.out, log=True)
    plot_zoom(pm, seg, "2026-11-30T16:20", "2026-11-30T18:10",
              "Společná událost všech stanic (30. 11.)", "02_spolecna_udalost_30-11", args.out)
    plot_zoom(pm, seg, "2026-12-02T18:30", "2026-12-02T22:30",
              "Opakované krátké odchylky jen u stanice 002 (2. 12.)", "07_odchylky_002_2-12", args.out)
    plot_cross(resid, scales, args.out)
    plot_cusum(cusum, args.out)
    plot_methods(evaluation, args.out)
    plot_iforest(iforest, args.out)

    result = {"parametry": PARAMS, "obdobi_dni": round(days, 2), "robustni_rozptyl_logpomeru": scales,
              "cusum": cusum_stats, "hodnoceni": evaluation.to_dict("records"),
              "klasifikace_hampel": classified["klasifikace"].value_counts().to_dict(),
              "epizody": episode_table["klasifikace"].value_counts().to_dict() if len(episode_table) else {},
              "referencni_anomalie": len(labels)}
    (args.out / "vysledky.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(evaluation.to_string(index=False))
    print(f"Hotovo: {args.out}")


if __name__ == "__main__":
    main()

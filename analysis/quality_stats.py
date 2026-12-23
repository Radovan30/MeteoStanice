#!/usr/bin/env python3
"""
Kontrola kvality dat a popisna statistika surovych 10s vzorku (tabulka SensorSamples).

Vstup:  slozka s exporty tabulek PostgreSQL (SensorSamples*, Stations*, DeviceEvents*, SampleUploadBatches*)
Vystup: slozka s tabulkami (CSV), grafy (SVG + PNG 300 dpi) a vysledky.json.

Kroky:
  1. Kontrola kvality: uplnost 10s mrizky, mezery a jejich pricina podle udalosti, restarty, napajeni,
     zpozdeni doruceni, opakovane doruceni, hodnoty mimo rozsah senzoru, vzorky vyloucene pri podpeti.
  2. Popisna statistika po stanicich a velicinach (vsechna platna data i spolecne obdobi vsech stanic):
     n, uplnost, prumer, median, SD, min, max, Q1, Q3, IQR, MAD (skalovany 1,4826), P5, P95, sikmost.
  3. Casova analyza: denni chod (median a IQR podle hodiny mistniho casu), denni mediany,
     klouzavy median s ruznou delkou okna (citlivost na okno), korelace velicin, pomery PM.

Puvodni vzorky se nemeni; neplatne (stav senzoru, podpeti) se jen vynechaji z vypoctu.

Pouziti:
  python quality_stats.py "C:\\...\\Databaze_csv" vysledky_kvalita --from 2026-11-18T19:40:00
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from prepare_db_export import (EVENT_COLUMNS, SAMPLE_COLUMNS, STATION_COLUMNS, read_table, undervoltage_windows,  # noqa: E402
                               single)

SAMPLE_SECONDS = 10
LOCAL_TZ = "Europe/Prague"
OK = {"OK", "None", ""}

# Velicina -> (popis, jednotka, stav senzoru, fyzikalni/merici rozsah senzoru podle datasheetu)
QUANTITIES = {
    "Pm1": ("PM1", "µg/m³", "Sps30Status", (0, 1000)),
    "Pm25": ("PM2,5", "µg/m³", "Sps30Status", (0, 1000)),
    "Pm4": ("PM4", "µg/m³", "Sps30Status", (0, 1000)),
    "Pm10": ("PM10", "µg/m³", "Sps30Status", (0, 1000)),
    "NumberPm05": ("NC0,5", "#/cm³", "Sps30Status", (0, 3000)),
    "NumberPm1": ("NC1,0", "#/cm³", "Sps30Status", (0, 3000)),
    "NumberPm25": ("NC2,5", "#/cm³", "Sps30Status", (0, 3000)),
    "NumberPm4": ("NC4,0", "#/cm³", "Sps30Status", (0, 3000)),
    "NumberPm10": ("NC10", "#/cm³", "Sps30Status", (0, 3000)),
    "TypicalParticleSize": ("Typická velikost částic", "µm", "Sps30Status", (0, 10)),
    "TemperatureCelsius": ("Teplota (SHT40)", "°C", "Sht40Status", (-40, 125)),
    "HumidityPercent": ("Relativní vlhkost (SHT40)", "%", "Sht40Status", (0, 100)),
    "PressureHpa": ("Tlak staniční (BMP280)", "hPa", "Bmp280Status", (300, 1100)),
    "Bmp280TemperatureCelsius": ("Teplota (BMP280)", "°C", "Bmp280Status", (-40, 85)),
    "BatteryVoltage": ("Napětí baterie", "V", None, (0, 5)),
}
STYLES = [("#4A90D9", "-", "o"), ("#EF8B3B", "--", "s"), ("#D2609A", ":", "^")]


def load(folder: Path, date_from: str | None, date_to: str | None):
    samples = read_table(single(folder, "SensorSamples"), SAMPLE_COLUMNS)
    stations = read_table(single(folder, "Stations"), STATION_COLUMNS)
    events = read_table(single(folder, "DeviceEvents"), EVENT_COLUMNS)
    code = dict(zip(stations["Id"], stations["StationCode"]))
    samples["StationCode"] = samples["StationId"].map(code)
    events["StationCode"] = events["StationId"].map(code)
    for frame, column in ((samples, "MeasuredAt"), (samples, "CreatedAt"), (events, "OccurredAt")):
        frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601")
    for column in QUANTITIES:
        samples[column] = pd.to_numeric(samples[column].replace("", np.nan), errors="coerce")
    samples["ReceiveCount"] = pd.to_numeric(samples["ReceiveCount"], errors="coerce")
    samples["Excluded"] = False
    for station, start, end in undervoltage_windows(samples):
        mask = (samples["StationId"] == station) & samples["MeasuredAt"].between(start, end)
        samples.loc[mask, "Excluded"] = True
    if date_from:
        samples = samples[samples["MeasuredAt"] >= pd.Timestamp(date_from, tz="UTC")]
    if date_to:
        samples = samples[samples["MeasuredAt"] < pd.Timestamp(date_to, tz="UTC")]
    return samples.sort_values(["StationCode", "MeasuredAt"]).reset_index(drop=True), events


def valid_mask(samples: pd.DataFrame, quantity: str) -> pd.Series:
    status = QUANTITIES[quantity][2]
    ok = samples[status].isin(OK) if status else pd.Series(True, index=samples.index)
    return ok & ~samples["Excluded"] & samples[quantity].notna()


# ----------------------------------------------------------------------------------- kvalita

def quality(samples: pd.DataFrame, events: pd.DataFrame, out: Path) -> dict:
    start, end = samples["MeasuredAt"].min(), samples["MeasuredAt"].max()
    expected = int((end - start).total_seconds() // SAMPLE_SECONDS) + 1
    rows, gaps = [], []
    for station, g in samples.groupby("StationCode"):
        t = g["MeasuredAt"]
        delay = (g["CreatedAt"] - t).dt.total_seconds()
        rows.append({
            "stanice": station,
            "prvni_vzorek_utc": f"{t.min():%Y-%m-%d %H:%M:%S}",
            "posledni_vzorek_utc": f"{t.max():%Y-%m-%d %H:%M:%S}",
            "vzorku": len(g),
            "ocekavano": expected,
            "uplnost_pct": round(100 * t.nunique() / expected, 3),
            "duplicit_cas": int(t.duplicated().sum()),
            "mimo_mrizku_10s": int((t.dt.second % SAMPLE_SECONDS != 0).sum()),
            "prijato_vicekrat": int((g["ReceiveCount"] > 1).sum()),
            "zpozdeni_median_s": round(float(delay.median()), 1),
            "zpozdeni_P99_s": round(float(delay.quantile(0.99)), 1),
            "zpozdeni_max_s": round(float(delay.max()), 1),
            "doruceno_pozde_nad_60s": int((delay > 60).sum()),
            "sps30_neOK": int((~g["Sps30Status"].isin(OK)).sum()),
            "sht40_neOK": int((~g["Sht40Status"].isin(OK)).sum()),
            "bmp280_neOK": int((~g["Bmp280Status"].isin(OK)).sum()),
            "napajeni_BAT": int((g["PowerSource"] == "BAT").sum()),
            "status_BATTERY_LOW": int((g["Status"] == "BATTERY_LOW").sum()),
            "vylouceno_podpeti": int(g["Excluded"].sum()),
            "pm25_nad_rozsahem_1000": int((g["Pm25"] > 1000).sum()),
        })
        times = t.drop_duplicates().sort_values().reset_index(drop=True)
        diff = times.diff().dt.total_seconds()
        for i in np.flatnonzero(diff.to_numpy() > 60):
            gap_start, gap_end = times[i - 1], times[i]
            ev = events[(events["StationCode"] == station)
                        & events["OccurredAt"].between(gap_start - pd.Timedelta(minutes=2), gap_end + pd.Timedelta(minutes=2))]
            gaps.append({
                "stanice": station,
                "od_utc": f"{gap_start:%Y-%m-%d %H:%M:%S}",
                "do_utc": f"{gap_end:%Y-%m-%d %H:%M:%S}",
                "delka_min": round((gap_end - gap_start).total_seconds() / 60 - SAMPLE_SECONDS / 60, 1),
                "chybi_vzorku": int((gap_end - gap_start).total_seconds() // SAMPLE_SECONDS) - 1,
                "udalosti_v_okoli": ", ".join(ev["Code"].astype(str).unique()),
            })
    q = pd.DataFrame(rows)
    q.to_csv(out / "Tabulky" / "kvalita_po_stanicich.csv", index=False)
    g = pd.DataFrame(gaps)
    g.to_csv(out / "Tabulky" / "mezery_nad_1min.csv", index=False)
    ev = events.sort_values("OccurredAt")[["OccurredAt", "StationCode", "Severity", "Category", "Code", "Message"]]
    ev.assign(OccurredAt=ev["OccurredAt"].dt.strftime("%Y-%m-%d %H:%M:%S")).to_csv(
        out / "Tabulky" / "udalosti_stanic.csv", index=False)
    plot_completeness(samples, out)
    return {"obdobi_utc": [f"{start:%Y-%m-%d %H:%M}", f"{end:%Y-%m-%d %H:%M}"],
            "dni": round((end - start).total_seconds() / 86400, 2), "ocekavano_vzorku_na_stanici": expected}


def plot_completeness(samples: pd.DataFrame, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 2.8))
    stations = sorted(samples["StationCode"].unique())
    for i, station in enumerate(stations):
        t = samples.loc[samples["StationCode"] == station, "MeasuredAt"]
        per_hour = t.dt.floor("1h").value_counts().sort_index() / 360 * 100
        idx = pd.date_range(t.min().floor("1h"), t.max().floor("1h"), freq="1h", tz="UTC")
        per_hour = per_hour.reindex(idx, fill_value=0).tz_convert(LOCAL_TZ)
        color, style, _ = STYLES[i % 3]
        ax.step(per_hour.index, per_hour.to_numpy() - i * 0.0, where="post", color=color, linestyle=style,
                linewidth=1.2, label=station)
    ax.set_ylim(-5, 105)
    ax.set_ylabel("Úplnost za hodinu [%]")
    ax.set_xlabel("Čas (SEČ)")
    ax.set_title("Úplnost 10s vzorků po hodinách")
    ax.grid(alpha=0.3)
    ax.legend(loc="lower left", fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, "01_uplnost_po_hodinach")


# ----------------------------------------------------------------------------------- statistika

def describe(values: np.ndarray, expected: int) -> dict:
    q1, med, q3 = np.percentile(values, [25, 50, 75])
    return {
        "n": len(values),
        "uplnost_pct": round(100 * len(values) / expected, 2) if expected else np.nan,
        "prumer": values.mean(),
        "median": med,
        "SD": values.std(ddof=1),
        "min": values.min(),
        "max": values.max(),
        "Q1": q1,
        "Q3": q3,
        "IQR": q3 - q1,
        "MAD": 1.4826 * np.median(np.abs(values - med)),
        "P5": np.percentile(values, 5),
        "P95": np.percentile(values, 95),
        "sikmost": stats.skew(values),
    }


def descriptive(samples: pd.DataFrame, out: Path) -> pd.DataFrame:
    start, end = samples["MeasuredAt"].min(), samples["MeasuredAt"].max()
    expected = int((end - start).total_seconds() // SAMPLE_SECONDS) + 1
    rows = []
    for quantity, (label, unit, _, _) in QUANTITIES.items():
        mask = valid_mask(samples, quantity)
        for station, g in samples[mask].groupby("StationCode"):
            rows.append({"velicina": label, "jednotka": unit, "stanice": station,
                         **describe(g[quantity].to_numpy(), expected)})
    table = pd.DataFrame(rows)
    table.round(3).to_csv(out / "Tabulky" / "popisna_statistika_10s.csv", index=False)
    return table


def wide(samples: pd.DataFrame, quantity: str, rule: str | None = None) -> pd.DataFrame:
    s = samples[valid_mask(samples, quantity)]
    w = s.pivot_table(index="MeasuredAt", columns="StationCode", values=quantity, aggfunc="mean").sort_index()
    if rule:
        counts = w.resample(rule).count()
        expected = pd.Timedelta(rule).total_seconds() / SAMPLE_SECONDS
        w = w.resample(rule).mean().where(counts >= 0.75 * expected)
    return w


def diurnal(samples: pd.DataFrame, out: Path) -> None:
    rows = []
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
    for ax, quantity in zip(axes, ["Pm25", "TemperatureCelsius", "HumidityPercent"]):
        label, unit, _, _ = QUANTITIES[quantity]
        w = wide(samples, quantity, "10min")
        local = w.tz_convert(LOCAL_TZ)
        for i, station in enumerate(local.columns):
            by_hour = local[station].groupby(local.index.hour)
            med, q1, q3 = by_hour.median(), by_hour.quantile(0.25), by_hour.quantile(0.75)
            color, style, marker = STYLES[i % 3]
            ax.plot(med.index, med.to_numpy(), color=color, linestyle=style, marker=marker, markersize=3, label=station)
            ax.fill_between(med.index, q1.to_numpy(), q3.to_numpy(), color=color, alpha=0.12)
            for hour in med.index:
                rows.append({"velicina": label, "stanice": station, "hodina": hour, "median": med[hour],
                             "Q1": q1[hour], "Q3": q3[hour]})
        ax.set_title(f"{label} – denní chod")
        ax.set_xlabel("Hodina (SEČ)")
        ax.set_ylabel(f"{label} [{unit}]")
        ax.set_xticks(range(0, 24, 3))
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    fig.suptitle("Medián a mezikvartilové rozpětí 10min průměrů podle hodiny dne")
    fig.tight_layout()
    save(fig, out, "03_denni_chod")
    pd.DataFrame(rows).round(3).to_csv(out / "Tabulky" / "denni_chod.csv", index=False)


def daily(samples: pd.DataFrame, out: Path) -> None:
    w = wide(samples, "Pm25").tz_convert(LOCAL_TZ)
    days = w.resample("1D").median()
    counts = w.resample("1D").count() / 8640 * 100
    table = days.round(2).join(counts.round(1), rsuffix="_uplnost_pct")
    table.index = table.index.strftime("%Y-%m-%d")
    table.to_csv(out / "Tabulky" / "denni_mediany_pm25.csv")


def timeseries(samples: pd.DataFrame, out: Path) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(11, 8), sharex=True)
    for ax, quantity in zip(axes, ["Pm25", "TemperatureCelsius", "HumidityPercent"]):
        label, unit, _, _ = QUANTITIES[quantity]
        w = wide(samples, quantity, "10min").tz_convert(LOCAL_TZ)
        for i, station in enumerate(w.columns):
            color, style, _ = STYLES[i % 3]
            ax.plot(w.index, w[station].to_numpy(), color=color, linestyle=style, linewidth=1, label=station)
        ax.set_ylabel(f"{label} [{unit}]")
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    axes[0].set_title("Časový průběh (10min průměry platných 10s vzorků)")
    axes[-1].set_xlabel("Čas (SEČ)")
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, "02_casovy_prubeh")


def rolling_window(samples: pd.DataFrame, out: Path) -> None:
    """Citlivost klouzaveho medianu na delku okna: jak se meni vyhlazena krivka a podil hodnot
    vzdalenych od medianu vic nez 3 skalovane MAD (pro volbu okna detektoru)."""
    w = wide(samples, "Pm25")
    station = w.columns[0]
    s = w[station].dropna()
    rows = []
    windows = {"1 min": 7, "5 min": 31, "15 min": 91, "60 min": 361}
    fig, ax = plt.subplots(figsize=(11, 4))
    day = s.loc[s.index[-1] - pd.Timedelta("2D"): s.index[-1]].tz_convert(LOCAL_TZ)
    ax.plot(day.index, day.to_numpy(), color="#999999", linewidth=0.5, label="10s vzorky")
    for (name, n), (color, style, _) in zip(windows.items(), STYLES + [("#2E7D32", "-.", "D")]):
        med = s.rolling(n, center=True, min_periods=n // 2 + 1).median()
        mad = (s - med).abs().rolling(n, center=True, min_periods=n // 2 + 1).median() * 1.4826
        resid = (s - med).abs()
        rows.append({"okno": name, "vzorku": n, "MAD_median": float(mad.median()),
                     "podil_nad_3MAD_pct": float(100 * (resid > 3 * mad.clip(lower=0.1)).mean())})
        part = med.loc[day.index.tz_convert("UTC")].tz_convert(LOCAL_TZ)
        ax.plot(part.index, part.to_numpy(), color=color, linestyle=style, linewidth=1.3, label=f"klouzavý medián {name}")
    ax.set_title(f"PM2,5 – klouzavý medián s různou délkou okna ({station}, poslední 2 dny)")
    ax.set_ylabel("PM2,5 [µg/m³]")
    ax.set_xlabel("Čas (SEČ)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, "04_klouzavy_median_okna")
    pd.DataFrame(rows).round(3).to_csv(out / "Tabulky" / "citlivost_okna_klouzavy_median.csv", index=False)


def relations(samples: pd.DataFrame, out: Path) -> None:
    """Korelace velicin (Spearman, 10min prumery, vsechny stanice) a pomery PM."""
    cols = ["Pm1", "Pm25", "Pm4", "Pm10", "NumberPm05", "TypicalParticleSize", "TemperatureCelsius",
            "HumidityPercent", "PressureHpa"]
    frames = []
    for station, g in samples[~samples["Excluded"]].groupby("StationCode"):
        frames.append(g.set_index("MeasuredAt")[cols].resample("10min").mean())
    data = pd.concat(frames).dropna()
    corr = data.corr(method="spearman")
    labels = [QUANTITIES[c][0] for c in cols]
    corr.index, corr.columns = labels, labels
    corr.round(3).to_csv(out / "Tabulky" / "korelace_velicin_spearman.csv")
    fig, ax = plt.subplots(figsize=(7.5, 6.2))
    im = ax.imshow(corr.to_numpy(), cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f"{corr.iat[i, j]:.2f}", ha="center", va="center", fontsize=7)
    fig.colorbar(im, ax=ax, label="Spearmanův ρ")
    ax.set_title("Korelace veličin (10min průměry, všechny stanice)")
    fig.tight_layout()
    save(fig, out, "05_korelacni_matice")

    ratios = []
    for station, g in samples[valid_mask(samples, "Pm25") & (samples["Pm10"] > 0)].groupby("StationCode"):
        ratios.append({"stanice": station,
                       "PM1/PM2,5_median": float((g["Pm1"] / g["Pm25"]).median()),
                       "PM2,5/PM10_median": float((g["Pm25"] / g["Pm10"]).median()),
                       "porusene_poradi_PM": int(((g["Pm1"] > g["Pm25"] + 1e-6) | (g["Pm25"] > g["Pm4"] + 1e-6)
                                                  | (g["Pm4"] > g["Pm10"] + 1e-6)).sum())})
    pd.DataFrame(ratios).round(4).to_csv(out / "Tabulky" / "pomery_pm.csv", index=False)

    # PM2,5 proti vlhkosti (pasma RH)
    bins = [0, 60, 70, 80, 85, 90, 100]
    rh_rows = []
    for station, g in samples[valid_mask(samples, "Pm25") & valid_mask(samples, "HumidityPercent")].groupby("StationCode"):
        agg = g.set_index("MeasuredAt")[["Pm25", "HumidityPercent"]].resample("10min").mean().dropna()
        agg["pasmo_RH"] = pd.cut(agg["HumidityPercent"], bins)
        for band, part in agg.groupby("pasmo_RH", observed=True):
            rh_rows.append({"stanice": station, "pasmo_RH_pct": str(band), "n_10min": len(part),
                            "PM25_median": float(part["Pm25"].median())})
    pd.DataFrame(rh_rows).round(2).to_csv(out / "Tabulky" / "pm25_podle_vlhkosti.csv", index=False)


def histograms(samples: pd.DataFrame, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    w = wide(samples, "Pm25", "10min")
    bins = np.logspace(np.log10(0.5), np.log10(max(2.0, float(np.nanmax(w.to_numpy())))), 50)
    for i, station in enumerate(w.columns):
        color, style, _ = STYLES[i % 3]
        axes[0].hist(w[station].dropna(), bins=bins, histtype="step", color=color, linestyle=style, linewidth=1.5,
                     label=station)
    axes[0].set_xscale("log")
    axes[0].set_xlabel("PM2,5 [µg/m³] (log. osa)")
    axes[0].set_ylabel("Počet 10min intervalů")
    axes[0].set_title("Rozdělení PM2,5")
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.3)
    data = [w[c].dropna().to_numpy() for c in w.columns]
    axes[1].boxplot(data, tick_labels=list(w.columns), showfliers=True, flierprops={"markersize": 2})
    axes[1].set_yscale("log")
    axes[1].set_ylabel("PM2,5 [µg/m³] (log. osa)")
    axes[1].set_title("Boxploty PM2,5 (10min průměry)")
    axes[1].grid(alpha=0.3)
    fig.tight_layout()
    save(fig, out, "06_rozdeleni_pm25")


def save(fig, out: Path, name: str) -> None:
    fig.savefig(out / "Grafy" / f"{name}.svg")
    fig.savefig(out / "Grafy" / f"{name}.png", dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from", dest="date_from")
    parser.add_argument("--to", dest="date_to")
    args = parser.parse_args()
    for sub in ("Tabulky", "Grafy"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    samples, events = load(args.folder, args.date_from, args.date_to)
    result = {"kvalita": quality(samples, events, args.out)}
    table = descriptive(samples, args.out)
    timeseries(samples, args.out)
    diurnal(samples, args.out)
    daily(samples, args.out)
    rolling_window(samples, args.out)
    relations(samples, args.out)
    histograms(samples, args.out)
    result["popisna_statistika_pm25"] = table[table["velicina"] == "PM2,5"].round(3).to_dict("records")
    (args.out / "vysledky.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Hotovo: {args.out}")


if __name__ == "__main__":
    main()

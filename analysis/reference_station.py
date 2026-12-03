#!/usr/bin/env python3
"""
Porovnani stanic pri soubeznem mereni (kolokaci) a vyber referencni (hlavni) stanice.

Vstup:  CSV export surovych 10s vzorku z API  GET /api/samples/export.csv?from=...&to=...
Vystup: slozka s tabulkami (CSV), grafy (SVG + PNG) a souhrnem (souhrn.md).

Postup (kazdy krok se zapisuje do vystupu, puvodni data se nemeni):
  1. Kontrola integrity: duplicity, casova mrizka 10 s, uplnost, platnost vzorku podle stavu senzoru.
  2. Platne vzorky (senzor hlasi "None" = bez chyby) se seskupi do spolecnych casovych kroku
     (vychozi 1 min, 10 min, 1 h); krok se pouzije jen pri dostatecnem pokryti (vychozi 75 %).
  3. Kazda stanice se porovna s "virtualni referenci" = medianem OSTATNICH stanic ve stejnem kroku
     (bez sebe sama, aby se stanice neporovnavala sama se sebou). Pri 3 stanicich je to prumer dvou ostatnich.
  4. Metriky shody: bias, MAE, RMSE, Pearson, Spearman, R2, Linuv koeficient shody (CCC),
     Demingova (ortogonalni) regrese s intervaly spolehlivosti z blokoveho bootstrapu,
     Blandova-Altmanova systematicka odchylka a meze shody, sum stanice z 10s dat.
  5. Poradi stanic podle predem stanovenych kriterii (soucet poradi), viz CRITERIA.

Dulezite: bez referencniho pristroje je vysledkem VZAJEMNE SJEDNOCENI stanic, ne absolutni kalibrace.
Vysledek plati jen pro stanice umistene vedle sebe (kolokace); u stanic na ruznych mistech
by se do rozdilu promitlo i umisteni.

Pouziti:
  python reference_station.py vzorky.csv --out vysledky
  python reference_station.py vzorky.csv --from 2026-11-20 --to 2026-11-27 --main Pm25
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# --------------------------------------------------------------------------------------
# Konfigurace
# --------------------------------------------------------------------------------------

SAMPLE_SECONDS = 10

# Velicina -> (cesky popis, jednotka, sloupec se stavem senzoru)
QUANTITIES: dict[str, tuple[str, str, str]] = {
    "Pm1": ("PM1", "µg/m³", "Sps30Status"),
    "Pm25": ("PM2,5", "µg/m³", "Sps30Status"),
    "Pm4": ("PM4", "µg/m³", "Sps30Status"),
    "Pm10": ("PM10", "µg/m³", "Sps30Status"),
    "TemperatureCelsius": ("Teplota", "°C", "Sht40Status"),
    "HumidityPercent": ("Relativní vlhkost", "%", "Sht40Status"),
    "PressureHpa": ("Tlak (staniční)", "hPa", "Bmp280Status"),
}

# Stav senzoru bez chyby (FirmwareStatusCatalog.SensorErrorCode.None).
OK_STATUSES = {"None", "", "OK"}

# Kriteria vyberu referencni stanice: (sloupec metriky, True = vyssi je lepsi, popis). Stanovena PRED vyhodnocenim.
# Bez referencniho pristroje nejde urcit, ktera stanice ma "spravnou" uroven: medián ostatnich vzdy zvyhodni
# stanici, ktera lezi uprostred (i kdyz je hlucna). Systematickou odchylku (bias, zesileni) lze navic pozdeji
# korigovat, sum a drift ne. Poradi proto stoji na PRESNOSTI a STABILITE; bias a CCC se jen vykazuji.
CRITERIA: list[tuple[str, bool, str]] = [
    ("noise_ref_scale", False, "šum z 10s dat přepočtený na měřítko reference (÷ směrnice)"),
    ("pearson_r", True, "korelace s ostatními (nezávisí na zesílení ani posunu)"),
    ("abs_drift_per_day", False, "|drift| reziduí po odečtení lineárního vztahu, za den"),
    ("completeness", True, "podíl platných vzorků"),
]

MIN_RECOMMENDED_DAYS = 5.0

STATION_STYLES = [
    {"color": "#4A90D9", "linestyle": "-", "marker": "o"},
    {"color": "#EF8B3B", "linestyle": "--", "marker": "s"},
    {"color": "#D2609A", "linestyle": ":", "marker": "^"},
    {"color": "#2E7D32", "linestyle": "-.", "marker": "D"},
]


# --------------------------------------------------------------------------------------
# Nacteni a integrita
# --------------------------------------------------------------------------------------

def load_samples(paths: list[Path], date_from: str | None, date_to: str | None) -> pd.DataFrame:
    frames = [pd.read_csv(path, dtype={"StationCode": str, "Sps30Status": str, "Sht40Status": str,
                                       "Bmp280Status": str, "Status": str, "ExcludedReason": str}, keep_default_na=False,
                          na_values={c: [""] for c in QUANTITIES}) for path in paths]
    df = pd.concat(frames, ignore_index=True)
    df["MeasuredAtUtc"] = pd.to_datetime(df["MeasuredAtUtc"], utc=True, format="ISO8601")
    if date_from:
        df = df[df["MeasuredAtUtc"] >= pd.Timestamp(date_from, tz="UTC")]
    if date_to:
        df = df[df["MeasuredAtUtc"] < pd.Timestamp(date_to, tz="UTC")]
    for column in QUANTITIES:
        if column in df:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    if df.empty:
        sys.exit("Ve zvolenem obdobi nejsou zadne vzorky.")
    return df.sort_values(["StationCode", "MeasuredAtUtc"]).reset_index(drop=True)


def integrity_report(df: pd.DataFrame) -> pd.DataFrame:
    """Jeden radek na stanici: pocty, duplicity, mrizka 10 s, mezery, platnost senzoru."""
    rows = []
    start, end = df["MeasuredAtUtc"].min(), df["MeasuredAtUtc"].max()
    expected = int((end - start).total_seconds() // SAMPLE_SECONDS) + 1
    for station, group in df.groupby("StationCode"):
        times = group["MeasuredAtUtc"]
        duplicates = int(times.duplicated().sum())
        off_grid = int(((times.dt.second % SAMPLE_SECONDS) != 0).sum())
        unique_times = times.drop_duplicates().sort_values()
        gaps = unique_times.diff().dt.total_seconds().dropna()
        long_gaps = gaps[gaps > 60]
        row = {
            "stanice": station,
            "vzorku": len(group),
            "duplicit": duplicates,
            "mimo_mrizku_10s": off_grid,
            "ocekavano_za_obdobi": expected,
            "uplnost_vzorku_pct": round(100 * len(unique_times) / expected, 2),
            "mezer_nad_1min": len(long_gaps),
            "nejdelsi_mezera_min": round(long_gaps.max() / 60, 1) if len(long_gaps) else 0.0,
            "prijato_vicekrat": int((pd.to_numeric(group.get("ReceiveCount", 1), errors="coerce") > 1).sum()),
            "vylouceno_technicky_stav": int(group["ExcludedReason"].ne("").sum()) if "ExcludedReason" in group else 0,
        }
        for status_column in ("Sps30Status", "Sht40Status", "Bmp280Status"):
            if status_column in group:
                ok = group[status_column].isin(OK_STATUSES)
                row[f"{status_column}_platne_pct"] = round(100 * ok.mean(), 2)
                row[f"{status_column}_chyby"] = int((~ok).sum())
        rows.append(row)
    return pd.DataFrame(rows)


def valid_series(df: pd.DataFrame, quantity: str) -> pd.DataFrame:
    """Tabulka cas (10s mrizka) x stanice, jen platne vzorky dane veliciny."""
    status_column = QUANTITIES[quantity][2]
    ok = df[status_column].isin(OK_STATUSES) if status_column in df else True
    included = df["ExcludedReason"].eq("") if "ExcludedReason" in df else True
    valid = df[ok & included & df[quantity].notna()].copy()
    valid["t"] = valid["MeasuredAtUtc"].dt.floor(f"{SAMPLE_SECONDS}s")
    return valid.pivot_table(index="t", columns="StationCode", values=quantity, aggfunc="mean").sort_index()


def resample(wide10: pd.DataFrame, step_seconds: int, min_coverage: float) -> pd.DataFrame:
    """Prumer do kroku; krok s mene nez min_coverage ocekavanych vzorku se zahodi (NaN)."""
    if step_seconds <= SAMPLE_SECONDS:
        return wide10
    rule = f"{step_seconds}s"
    means = wide10.resample(rule).mean()
    counts = wide10.resample(rule).count()
    expected = step_seconds / SAMPLE_SECONDS
    return means.where(counts >= min_coverage * expected)


# --------------------------------------------------------------------------------------
# Metriky
# --------------------------------------------------------------------------------------

def deming(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Demingova regrese s pomerem rozptylu chyb 1 (ortogonalni): y = a + b*x."""
    mx, my = x.mean(), y.mean()
    sxx = np.mean((x - mx) ** 2)
    syy = np.mean((y - my) ** 2)
    sxy = np.mean((x - mx) * (y - my))
    if abs(sxy) < 1e-12:
        return float("nan"), float("nan")
    slope = (syy - sxx + np.sqrt((syy - sxx) ** 2 + 4 * sxy ** 2)) / (2 * sxy)
    return float(my - slope * mx), float(slope)


def ccc(x: np.ndarray, y: np.ndarray) -> float:
    """Linuv koeficient shody (concordance correlation coefficient)."""
    mx, my = x.mean(), y.mean()
    vx, vy = x.var(), y.var()
    cov = np.mean((x - mx) * (y - my))
    denominator = vx + vy + (mx - my) ** 2
    return float(2 * cov / denominator) if denominator > 0 else float("nan")


def block_bootstrap(times: pd.DatetimeIndex, x: np.ndarray, y: np.ndarray, block: str,
                    repeats: int, rng: np.random.Generator) -> dict[str, tuple[float, float]]:
    """95% intervaly spolehlivosti (bias, smernice, posun) z bootstrapu celych casovych bloku,
    protoze sousedni hodnoty casove rady nejsou nezavisle."""
    labels = pd.Series(times).dt.floor(block).to_numpy()
    unique = np.unique(labels)
    if len(unique) < 5:
        return {}
    indices = [np.flatnonzero(labels == label) for label in unique]
    biases, slopes, intercepts = [], [], []
    for _ in range(repeats):
        chosen = rng.integers(0, len(indices), len(indices))
        idx = np.concatenate([indices[i] for i in chosen])
        xb, yb = x[idx], y[idx]
        biases.append(np.mean(yb - xb))
        intercept, slope = deming(xb, yb)
        slopes.append(slope)
        intercepts.append(intercept)
    ci = lambda values: (float(np.nanpercentile(values, 2.5)), float(np.nanpercentile(values, 97.5)))  # noqa: E731
    return {"bias": ci(biases), "slope": ci(slopes), "intercept": ci(intercepts)}


def robust_noise(wide10: pd.DataFrame) -> pd.Series:
    """Odhad bileho sumu z 10s dat: MAD prvnich diferenci sousednich vzorku / sqrt(2) (x 1,4826 => SD).
    Pomale zmeny prostredi se v diferencich 10 s temer neprojevi, proto jde hlavne o sum senzoru."""
    result = {}
    for station in wide10.columns:
        series = wide10[station].dropna()
        consecutive = series.index.to_series().diff() == pd.Timedelta(seconds=SAMPLE_SECONDS)
        diffs = series.diff()[consecutive].to_numpy()
        if len(diffs) < 30:
            result[station] = float("nan")
            continue
        mad = np.median(np.abs(diffs - np.median(diffs)))
        result[station] = float(1.4826 * mad / np.sqrt(2))
    return pd.Series(result)


def drift_per_day(c: "Comparison", intercept: float, slope: float) -> dict[str, float]:
    """Theiluv-Senuv odhad trendu REZIDUI stanice po odecteni stale linearni zavislosti na referenci
    (y - (a + b*x)), jednotka veliciny za den, z hodinovych medianu.
    Rezidua se pouzivaji misto prosteho rozdilu y - x: pri ruznem zesileni stanic a koncentraci,
    ktera se v case meni, by prosty rozdil ukazoval "drift" i u stabilni stanice."""
    if not np.isfinite(slope):
        return {"drift_per_day": float("nan"), "abs_drift_per_day": float("nan")}
    residual = c.y - (intercept + slope * c.x)
    diff = pd.Series(residual, index=c.times).resample("1h").median().dropna()
    if len(diff) < 24:
        return {"drift_per_day": float("nan"), "abs_drift_per_day": float("nan")}
    days = (diff.index - diff.index[0]).total_seconds().to_numpy() / 86400
    slope, _, low, high = stats.theilslopes(diff.to_numpy(), days)
    return {"drift_per_day": float(slope), "drift_ci95_dolni": float(low), "drift_ci95_horni": float(high),
            "abs_drift_per_day": abs(float(slope))}


@dataclass
class Comparison:
    station: str
    x: np.ndarray   # virtualni reference (median ostatnich)
    y: np.ndarray   # stanice
    times: pd.DatetimeIndex


def compare_to_others(wide: pd.DataFrame) -> list[Comparison]:
    comparisons = []
    for station in wide.columns:
        others = wide.drop(columns=station)
        reference = others.median(axis=1, skipna=False)  # vsechny ostatni musi mit hodnotu
        pair = pd.DataFrame({"x": reference, "y": wide[station]}).dropna()
        comparisons.append(Comparison(station, pair["x"].to_numpy(), pair["y"].to_numpy(), pair.index))
    return comparisons


def metrics_for(comparisons: list[Comparison], noise: pd.Series, completeness: pd.Series,
                repeats: int, block: str, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for c in comparisons:
        n = len(c.x)
        row: dict[str, object] = {"stanice": c.station, "n": n}
        if n:
            row["obdobi_dni"] = (c.times.max() - c.times.min()).total_seconds() / 86400
        if n < 10:
            rows.append(row)
            continue
        diff = c.y - c.x
        level = float(np.median(c.x))
        intercept, slope = deming(c.x, c.y)
        pearson = stats.pearsonr(c.x, c.y)[0]
        row.update({
            "median_reference": level,
            "median_stanice": float(np.median(c.y)),
            "bias": float(diff.mean()),
            "bias_rel_pct": 100 * float(diff.mean()) / level if level else float("nan"),
            "abs_bias_rel": abs(float(diff.mean()) / level) if level else float("nan"),
            "mae": float(np.mean(np.abs(diff))),
            "rmse": float(np.sqrt(np.mean(diff ** 2))),
            "pearson_r": float(pearson),
            "spearman_rho": float(stats.spearmanr(c.x, c.y)[0]),
            "r2": float(pearson ** 2),
            "ccc": ccc(c.x, c.y),
            "deming_smernice": slope,
            "deming_posun": intercept,
            "ba_bias": float(diff.mean()),
            "ba_dolni_mez": float(diff.mean() - 1.96 * diff.std(ddof=1)),
            "ba_horni_mez": float(diff.mean() + 1.96 * diff.std(ddof=1)),
            "noise_sd": float(noise.get(c.station, np.nan)),
            "completeness": float(completeness.get(c.station, np.nan)),
        })
        row.update(drift_per_day(c, intercept, slope))
        # Sum prepocteny na meritko reference (deleno zesilenim): stanice s nizsim zesilenim
        # by jinak mela nizsi absolutni sum jen proto, ze meri nizsi hodnoty.
        row["noise_ref_scale"] = row["noise_sd"] / slope if np.isfinite(slope) and slope > 0 else float("nan")
        ci = block_bootstrap(c.times, c.x, c.y, block, repeats, rng)
        for key, (low, high) in ci.items():
            row[f"{key}_ci95_dolni"] = low
            row[f"{key}_ci95_horni"] = high
        rows.append(row)
    return pd.DataFrame(rows)


def rank_stations(metrics: pd.DataFrame) -> pd.DataFrame:
    """Soucet poradi podle CRITERIA (1 = nejlepsi). Shoda se rozhodne vyssim CCC."""
    ranking = metrics[["stanice"]].copy()
    total = np.zeros(len(metrics))
    for column, higher_better, _ in CRITERIA:
        ranks = metrics[column].rank(ascending=not higher_better, method="min")
        ranking[f"poradi_{column}"] = ranks
        total += ranks.fillna(len(metrics)).to_numpy()
    ranking["soucet_poradi"] = total
    ranking["ccc"] = metrics["ccc"]
    return ranking.sort_values(["soucet_poradi", "ccc"], ascending=[True, False]).reset_index(drop=True)


# --------------------------------------------------------------------------------------
# Grafy
# --------------------------------------------------------------------------------------

def style_for(index: int) -> dict:
    return STATION_STYLES[index % len(STATION_STYLES)]


def save(fig, out: Path, name: str) -> None:
    fig.savefig(out / f"{name}.svg")
    fig.savefig(out / f"{name}.png", dpi=200)
    plt.close(fig)


def plot_timeseries(wide: pd.DataFrame, quantity: str, step_label: str, out: Path) -> None:
    label, unit, _ = QUANTITIES[quantity]
    fig, ax = plt.subplots(figsize=(10, 4))
    for i, station in enumerate(wide.columns):
        s = style_for(i)
        local = wide[station].tz_convert("Europe/Prague")
        ax.plot(local.index, local.to_numpy(), color=s["color"], linestyle=s["linestyle"], linewidth=1.1, label=station)
    ax.set_title(f"{label} – souběžné měření stanic ({step_label} průměry)")
    ax.set_xlabel("Čas (SEČ/SELČ)")
    ax.set_ylabel(f"{label} [{unit}]")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, f"casova_rada_{quantity}_{step_label}")


def plot_scatter(comparisons: list[Comparison], metrics: pd.DataFrame, quantity: str, step_label: str, out: Path) -> None:
    label, unit, _ = QUANTITIES[quantity]
    fig, axes = plt.subplots(1, len(comparisons), figsize=(4.2 * len(comparisons), 4.2), squeeze=False)
    for i, (ax, c) in enumerate(zip(axes[0], comparisons)):
        s = style_for(i)
        ax.scatter(c.x, c.y, s=6, alpha=0.35, color=s["color"], marker=s["marker"], label="hodnoty")
        lo = float(min(c.x.min(), c.y.min())) if len(c.x) else 0
        hi = float(max(c.x.max(), c.y.max())) if len(c.x) else 1
        grid = np.linspace(lo, hi, 50)
        ax.plot(grid, grid, color="black", linewidth=1, linestyle="--", label="1 : 1")
        m = metrics[metrics["stanice"] == c.station]
        if not m.empty and pd.notna(m["deming_smernice"].iloc[0]):
            b, a = m["deming_smernice"].iloc[0], m["deming_posun"].iloc[0]
            ax.plot(grid, a + b * grid, color=s["color"], linewidth=1.6,
                    label=f"Deming: y = {a:.2f} + {b:.3f}x")
            ax.set_title(f"{c.station}\nCCC = {m['ccc'].iloc[0]:.3f}, RMSE = {m['rmse'].iloc[0]:.2f}")
        ax.set_xlabel(f"Medián ostatních stanic [{unit}]")
        ax.set_ylabel(f"{label} stanice [{unit}]")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    fig.suptitle(f"{label}: stanice proti mediánu ostatních ({step_label})")
    fig.tight_layout()
    save(fig, out, f"bodovy_graf_{quantity}_{step_label}")


def plot_bland_altman(comparisons: list[Comparison], quantity: str, step_label: str, out: Path) -> None:
    label, unit, _ = QUANTITIES[quantity]
    fig, axes = plt.subplots(1, len(comparisons), figsize=(4.2 * len(comparisons), 4), squeeze=False)
    for i, (ax, c) in enumerate(zip(axes[0], comparisons)):
        if len(c.x) < 3:
            continue
        s = style_for(i)
        mean = (c.x + c.y) / 2
        diff = c.y - c.x
        bias, sd = diff.mean(), diff.std(ddof=1)
        ax.scatter(mean, diff, s=6, alpha=0.35, color=s["color"], marker=s["marker"])
        ax.axhline(bias, color="black", linewidth=1.2, label=f"odchylka {bias:.2f}")
        ax.axhline(bias + 1.96 * sd, color="black", linewidth=1, linestyle="--", label="meze shody ±1,96 SD")
        ax.axhline(bias - 1.96 * sd, color="black", linewidth=1, linestyle="--")
        ax.set_title(c.station)
        ax.set_xlabel(f"Průměr stanice a reference [{unit}]")
        ax.set_ylabel(f"Stanice − reference [{unit}]")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    fig.suptitle(f"{label}: Blandův–Altmanův graf ({step_label})")
    fig.tight_layout()
    save(fig, out, f"bland_altman_{quantity}_{step_label}")


def plot_difference_trend(comparisons: list[Comparison], quantity: str, step_label: str, out: Path) -> None:
    """Rozdil stanice proti referenci v case s 24h klouzavym medianem (naznak driftu)."""
    label, unit, _ = QUANTITIES[quantity]
    fig, ax = plt.subplots(figsize=(10, 4))
    for i, c in enumerate(comparisons):
        if len(c.x) < 3:
            continue
        s = style_for(i)
        diff = pd.Series(c.y - c.x, index=c.times).tz_convert("Europe/Prague")
        rolling = diff.rolling("24h", min_periods=max(3, len(diff) // 50)).median()
        ax.plot(diff.index, diff.to_numpy(), color=s["color"], alpha=0.2, linewidth=0.6)
        ax.plot(rolling.index, rolling.to_numpy(), color=s["color"], linestyle=s["linestyle"], linewidth=1.8,
                label=f"{c.station} (24h klouzavý medián)")
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title(f"{label}: rozdíl stanice proti mediánu ostatních v čase ({step_label})")
    ax.set_xlabel("Čas (SEČ/SELČ)")
    ax.set_ylabel(f"Rozdíl [{unit}]")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, out, f"rozdil_v_case_{quantity}_{step_label}")


# --------------------------------------------------------------------------------------
# Hlavni beh
# --------------------------------------------------------------------------------------

def step_label(seconds: int) -> str:
    return f"{seconds // 3600}h" if seconds % 3600 == 0 else f"{seconds // 60}min" if seconds % 60 == 0 else f"{seconds}s"


def period_check(wide10: pd.DataFrame, main: str) -> dict[str, object]:
    """Je obdobi dost dlouhe a pestre? Pocet dni se soubeznymi daty, pokryti hodin dne, rozsah hodnot."""
    common = wide10.dropna()
    if common.empty:
        return {"spolecnych_dni": 0.0}
    days = len(common) * SAMPLE_SECONDS / 86400
    local_hours = common.index.tz_convert("Europe/Prague").hour
    median = common.median(axis=1)
    return {
        "spolecnych_dni": round(days, 2),
        "hodin_dne_pokryto": int(pd.Series(local_hours).nunique()),
        f"{main}_P5": round(float(median.quantile(0.05)), 2),
        f"{main}_P95": round(float(median.quantile(0.95)), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="+", type=Path, help="CSV export z /api/samples/export.csv")
    parser.add_argument("--out", type=Path, default=Path("vysledky_reference"), help="vystupni slozka")
    parser.add_argument("--from", dest="date_from", help="zacatek obdobi (UTC), napr. 2026-11-20")
    parser.add_argument("--to", dest="date_to", help="konec obdobi (UTC, bez nej)")
    parser.add_argument("--main", default="Pm25", choices=list(QUANTITIES), help="velicina pro vyber stanice")
    parser.add_argument("--steps", default="60,600,3600", help="casove kroky v sekundach (citlivost na delku okna)")
    parser.add_argument("--min-coverage", type=float, default=0.75, help="min. podil vzorku v kroku")
    parser.add_argument("--bootstrap", type=int, default=300, help="pocet opakovani bootstrapu (0 = vypnuto)")
    parser.add_argument("--seed", type=int, default=20261119, help="seed nahodneho generatoru (reprodukovatelnost)")
    args = parser.parse_args()

    out = args.out / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    figures = out / "grafy"
    figures.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    steps = [int(s) for s in args.steps.split(",")]

    df = load_samples(args.csv, args.date_from, args.date_to)
    stations = sorted(df["StationCode"].unique())
    if len(stations) < 3:
        print("Upozorneni: pro median ostatnich stanic jsou potreba alespon 3 stanice.", file=sys.stderr)

    integrity = integrity_report(df)
    integrity.to_csv(out / "integrita.csv", index=False)

    all_metrics = []
    period = {}
    for quantity in QUANTITIES:
        if quantity not in df:
            continue
        wide10 = valid_series(df, quantity).reindex(columns=stations)
        if wide10.dropna(how="all").empty:
            continue
        if quantity == args.main:
            period = period_check(wide10, quantity)
        expected = (df["MeasuredAtUtc"].max() - df["MeasuredAtUtc"].min()).total_seconds() / SAMPLE_SECONDS + 1
        completeness = wide10.count() / expected
        noise = robust_noise(wide10)
        for step in steps:
            label = step_label(step)
            wide = resample(wide10, step, args.min_coverage)
            comparisons = compare_to_others(wide)
            block = "1h" if step < 3600 else "6h"
            metrics = metrics_for(comparisons, noise, completeness, args.bootstrap, block, rng)
            metrics.insert(0, "krok", label)
            metrics.insert(0, "velicina", quantity)
            all_metrics.append(metrics)
            if quantity == args.main or step == 600:
                plot_scatter(comparisons, metrics, quantity, label, figures)
                plot_bland_altman(comparisons, quantity, label, figures)
            if step == 600:
                plot_timeseries(wide, quantity, label, figures)
                plot_difference_trend(comparisons, quantity, label, figures)

    metrics_all = pd.concat(all_metrics, ignore_index=True)
    metrics_all.to_csv(out / "metriky.csv", index=False)

    rankings = []
    for step in steps:
        subset = metrics_all[(metrics_all["velicina"] == args.main) & (metrics_all["krok"] == step_label(step))]
        if len(subset) and "ccc" in subset:
            ranking = rank_stations(subset.reset_index(drop=True))
            ranking.insert(0, "krok", step_label(step))
            rankings.append(ranking)
    ranking_all = pd.concat(rankings, ignore_index=True) if rankings else pd.DataFrame()
    ranking_all.to_csv(out / "poradi_stanic.csv", index=False)

    write_summary(out, args, df, integrity, metrics_all, ranking_all, period)
    print(f"Hotovo: {out}")


def close_call_notes(main_metrics: pd.DataFrame, tolerance: float = 0.05) -> list[str]:
    """Upozorni, kdyz se prvni dve stanice lisi ve vsech kriteriich o mene nez `tolerance` (relativne):
    poradi je pak nahodne a nema se vykladat jako rozdil v kvalite."""
    notes = []
    for step, group in main_metrics.groupby("krok", sort=False):
        ranked = rank_stations(group.reset_index(drop=True))
        if len(ranked) < 2:
            continue
        first, second = ranked["stanice"].iloc[0], ranked["stanice"].iloc[1]
        a = group[group["stanice"] == first].iloc[0]
        b = group[group["stanice"] == second].iloc[0]
        close = True
        for column, _, _ in CRITERIA:
            va, vb = float(a[column]), float(b[column])
            if column == "pearson_r":
                differs = abs(va - vb) > 0.005  # korelace blizko 1: absolutni rozdil
            elif column == "completeness":
                differs = abs(va - vb) > 0.005  # do 0,5 procentniho bodu
            elif column == "abs_drift_per_day":
                # Prakticky vyznam: rozdil driftu za cele obdobi mensi nez 2 % medianu reference.
                # (Interval spolehlivosti Theilova-Senova odhadu z hodinovych hodnot je kvuli autokorelaci
                # prilis uzky, proto se nepouziva jako test.)
                days = float(a.get("obdobi_dni", np.nan))
                level = float(a.get("median_reference", np.nan))
                differs = abs(va - vb) * days > 0.02 * level
            else:
                differs = abs(va - vb) / max(abs(va), abs(vb), 1e-9) > tolerance
            if differs:
                close = False
        if close:
            notes.append(f"- Krok {step}: {first} a {second} jsou ve všech kritériích prakticky shodné "
                         f"(šum do {tolerance:.0%}, korelace do 0,005, úplnost do 0,5 p. b., rozdíl driftu za období pod 2 % úrovně); "
                         f"jejich pořadí je v mezích nejistoty.")
    return (["", "**Těsné výsledky:**", ""] + notes + [""]) if notes else []


def table(frame: pd.DataFrame) -> str:
    """Markdown tabulka (pri chybejicim balicku tabulate jako prosty text)."""
    try:
        return frame.to_markdown(index=False)
    except ImportError:
        return "```\n" + frame.to_string(index=False) + "\n```"


def write_summary(out: Path, args, df: pd.DataFrame, integrity: pd.DataFrame, metrics: pd.DataFrame,
                  ranking: pd.DataFrame, period: dict) -> None:
    main_label = QUANTITIES[args.main][0]
    lines = [
        "# Porovnání stanic a výběr referenční stanice",
        "",
        f"Vstup: {', '.join(str(p) for p in args.csv)}  ",
        f"Období (UTC): {df['MeasuredAtUtc'].min():%Y-%m-%d %H:%M} – {df['MeasuredAtUtc'].max():%Y-%m-%d %H:%M}  ",
        f"Hlavní veličina pro výběr: {main_label}; kroky: {args.steps} s; min. pokrytí kroku {args.min_coverage:.0%}; "
        f"bootstrap {args.bootstrap}×, seed {args.seed}.",
        "",
        "Výsledkem je vzájemné sjednocení stanic (reference = medián ostatních stanic), ne absolutní kalibrace. "
        "Platí jen pro stanice umístěné vedle sebe.",
        "",
        "## Délka a pestrost období",
        "",
    ]
    for key, value in period.items():
        lines.append(f"- {key}: {value}")
    days = period.get("spolecnych_dni", 0) or 0
    if days < MIN_RECOMMENDED_DAYS:
        lines.append(f"- **Upozornění:** souběžných dat je méně než {MIN_RECOMMENDED_DAYS:g} dní; výsledek je jen orientační.")
    if period.get("hodin_dne_pokryto", 24) < 24:
        lines.append("- **Upozornění:** data nepokrývají všechny hodiny dne.")
    lines += ["", "## Integrita dat", "", table(integrity), ""]
    lines += ["## Pořadí stanic", "",
              "Kritéria (stanovená předem, 1 = nejlepší, rozhoduje součet pořadí, při shodě vyšší CCC):", ""]
    lines += [f"- {text} (`{column}`, {'vyšší' if higher else 'nižší'} je lepší)" for column, higher, text in CRITERIA]
    lines += ["", table(ranking) if not ranking.empty else "(nedostatek dat)", ""]
    if not ranking.empty:
        lines += close_call_notes(metrics[metrics["velicina"] == args.main])
        winners = ranking.groupby("krok")["stanice"].first()
        if winners.nunique() == 1:
            lines.append(f"Ve všech časových krocích vychází nejlépe stanice **{winners.iloc[0]}**.")
        else:
            lines.append("Pořadí se liší podle délky časového kroku: " +
                         ", ".join(f"{k}: {v}" for k, v in winners.items()) + ". Výsledek není robustní.")
    main_metrics = metrics[metrics["velicina"] == args.main]
    columns = [c for c in ["krok", "stanice", "n", "bias", "bias_rel_pct", "mae", "rmse", "pearson_r", "ccc",
                           "deming_smernice", "deming_posun", "ba_dolni_mez", "ba_horni_mez", "noise_sd", "noise_ref_scale", "drift_per_day",
                           "completeness"] if c in main_metrics]
    lines += ["", "Bez referenčního přístroje nelze určit, která stanice má správnou úroveň (bias, zesílení): "
              "medián ostatních zvýhodňuje stanici ležící uprostřed. Systematickou odchylku lze korigovat, šum a drift ne, "
              "proto pořadí stojí na přesnosti a stabilitě. Bias a CCC jsou uvedené v metrikách.", ""]
    lines += ["", f"## Metriky – {main_label}", "", table(main_metrics[columns].round(3)), "",
              "Všechny veličiny a intervaly spolehlivosti: `metriky.csv`. Grafy: složka `grafy`.", ""]
    (out / "souhrn.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()

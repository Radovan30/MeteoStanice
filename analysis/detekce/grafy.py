"""Grafy detekce (SVG + PNG 300 dpi, ceske popisky, cas v SEC).

Popis vystupu: docs/metody/README.md (oddil Vystupy).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .parametry import LOCAL_TZ, PARAMS, STYLES  # noqa: E402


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

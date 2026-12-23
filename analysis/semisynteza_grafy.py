#!/usr/bin/env python3
"""Grafy semisyntetickeho experimentu (cte vystupy semisyntetika.py, nic nepocita znovu).

Pouziti (ze slozky analysis):
  python semisynteza_grafy.py vysledky_20261220_semisynteza

Vystup do <slozka>/Grafy (SVG + PNG 300 dpi, popisky cesky):
  01_zachyceni_metoda_typ   pocet zachycenych poruch podle metody a typu (z 20 vlozenych)
  02_d3_velikost_poruchy    D3: zachyceni posunu a driftu podle velikosti poruchy
"""
from __future__ import annotations

import argparse
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402

WIDTH_IN = 6.3  # sirka textu diplomove prace (A4, okraje) v palcich
plt.rcParams.update({"font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "xtick.labelsize": 7,
                     "ytick.labelsize": 7, "legend.fontsize": 8, "axes.spines.top": False, "axes.spines.right": False,
                     "svg.fonttype": "none", "savefig.bbox": "tight"})

METODY = [("D1 rozsah", "D1\nrozsah"), ("D2 Hampel", "D2\nHampel"), ("D3 mezi stanicemi", "D3 mezi\nstanicemi"),
          ("D4 zamrzla hodnota", "D4 zamrzlá\nhodnota"), ("D6 Isolation Forest", "D6 Isolation\nForest"),
          ("D7 celkem", "D7 výpadky\na zpoždění")]
TYPY = [("mimo_rozsah", "mimo rozsah"), ("spicka", "špička"), ("zamrznuti", "zamrznutí"), ("posun", "posun"),
        ("drift", "drift"), ("sum", "šum"), ("vypadek", "výpadek"), ("zpozdeni", "zpoždění")]
PROVOZ = {"vypadek", "zpozdeni"}


def ascii_(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def read(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    if "metoda" in frame:
        frame["metoda"] = frame.metoda.map(ascii_)  # tabulky mohou byt s diakritikou i bez ni
    return frame


def fig_heatmap(summary: pd.DataFrame):
    counts = np.full((len(TYPY), len(METODY)), np.nan)
    totals = np.zeros_like(counts)
    for i, (typ, _) in enumerate(TYPY):
        for j, (metoda, _) in enumerate(METODY):
            row = summary[(summary.metoda == metoda) & (summary.typ == typ)]
            if len(row) and (metoda.startswith("D7") == (typ in PROVOZ)):
                counts[i, j], totals[i, j] = row.zachyceno.iloc[0], row.poruch.iloc[0]
    fig, ax = plt.subplots(figsize=(WIDTH_IN, 3.9))
    cmap = ListedColormap(plt.get_cmap("Blues")(np.linspace(0.08, 0.9, 256)))
    cmap.set_bad("#EDEDED")
    image = ax.imshow(np.ma.masked_invalid(counts / np.where(totals > 0, totals, np.nan)), cmap=cmap, vmin=0, vmax=1,
                      aspect="auto")
    for i in range(len(TYPY)):
        for j in range(len(METODY)):
            if np.isnan(counts[i, j]):
                ax.text(j, i, "–", ha="center", va="center", fontsize=8, color="#6B6B6B")
            else:
                share = counts[i, j] / totals[i, j]
                ax.text(j, i, f"{int(counts[i, j])}/{int(totals[i, j])}", ha="center", va="center", fontsize=8,
                        color="white" if share > 0.6 else "black", fontweight="bold" if share >= 0.5 else "normal")
    ax.set_xticks(range(len(METODY)), [m[1] for m in METODY])
    ax.set_yticks(range(len(TYPY)), [t[1] for t in TYPY])
    ax.tick_params(length=0)
    ax.axhline(5.5, color="black", linewidth=0.8)
    ax.text(len(METODY) - 0.45, 2.5, "senzorové\nporuchy", rotation=90, va="center", ha="left", fontsize=7, color="#6B6B6B")
    ax.text(len(METODY) - 0.45, 6.5, "provozní", rotation=90, va="center", ha="left", fontsize=7, color="#6B6B6B")
    for side in ("left", "bottom"):
        ax.spines[side].set_visible(False)
    bar = fig.colorbar(image, ax=ax, fraction=0.035, pad=0.09)
    bar.set_label("Podíl zachycených poruch")
    ax.set_title("Zachycení vložených poruch podle metody (semisyntetická data, 20 poruch na typ)", loc="left")
    return fig


def fig_d3_size(hits: pd.DataFrame, faults: pd.DataFrame):
    d3 = hits[hits.metoda == "D3 mezi stanicemi"].merge(
        faults[["seed", "stanice", "typ", "od", "velikost", "trvani_s"]], on=["seed", "stanice", "typ", "od"],
        suffixes=("_z", ""))
    d3["velikost"] = d3["velikost"].astype(float)
    d3["trvani_h"] = d3["trvani_s"].astype(float) / 3600
    fig, axes = plt.subplots(1, 2, figsize=(WIDTH_IN, 2.6))
    panels = [("posun", d3.velikost, "Velikost posunu [µg/m³]", 5.0, "Posun: zachycení podle velikosti"),
              ("drift", d3.velikost / d3.trvani_h, "Rychlost driftu [µg/m³ za h]", None, "Drift: zachycení podle rychlosti")]
    rng = np.random.default_rng(0)
    for ax, (typ, value, label, threshold, title) in zip(axes, panels):
        part = d3.typ == typ
        for y, hit, marker, face, name in [(1, 1, "o", "#1F5FA8", "zachyceno"), (0, 0, "x", "#B03A2E", "nezachyceno")]:
            sel = part & (d3.zachyceno == hit)
            ax.scatter(value[sel], y + rng.uniform(-0.12, 0.12, int(sel.sum())), marker=marker, s=22,
                       color=face, linewidths=1.1, label=f"{name} ({int(sel.sum())})")
        if threshold:
            ax.axvline(threshold, color="#6B6B6B", linestyle="--", linewidth=0.9)
            ax.text(threshold, 1.42, " práh D3 5 µg/m³", fontsize=7, color="#6B6B6B", va="center")
        ax.set_yticks([0, 1], ["nezachyceno", "zachyceno"])
        ax.set_ylim(-0.5, 1.6)
        ax.set_xlabel(label)
        ax.set_title(title, loc="left")
        ax.margins(x=0.08)
    fig.text(0.0, -0.04, "D3 mezi stanicemi; 20 posunů a 20 driftů vložených do reálných dat (seedy 1–20).",
             fontsize=7, color="#6B6B6B")
    fig.tight_layout()
    return fig


def save(fig, out: Path, name: str) -> None:
    fig.savefig(out / f"{name}.svg")
    fig.savefig(out / f"{name}.png", dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="vystup semisyntetika.py")
    args = parser.parse_args()
    tables, out = args.folder / "Tabulky", args.folder / "Grafy"
    out.mkdir(exist_ok=True)
    save(fig_heatmap(read(tables / "souhrn_typy.csv")), out, "01_zachyceni_metoda_typ")
    save(fig_d3_size(read(tables / "zasahy.csv"), read(tables / "poruchy.csv")), out, "02_d3_velikost_poruchy")
    print(f"Hotovo: {out}")


if __name__ == "__main__":
    main()

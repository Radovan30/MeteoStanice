"""Semisynteticka data: poruchy vlozene do KOPIE realnych 10s vzorku.

Kazdy seed vlozi po jedne poruse kazdeho typu (TYPY) na nahodne zvolenou stanici, s nahodnou velikosti
a delkou. Poruchy se vkladaji jen do testovaci casti (od hranice testu + 3 h, aby se nezmenil trenink D5
ani D6 vcetne centrovaneho okna D3), mimo zname referencni udalosti (+-6 h), mimo useky, kde nemeri
vsechny tri stanice, a vzdy jen u jedne stanice naraz (s odstupem 6 h od jine vlozene poruchy).
Puvodni data se nemeni; vystupem je upravena kopie vzorku a tabulka vlozenych poruch.

Popis: docs/metody/semisynteticka_data.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import SAMPLE_SECONDS

# typ -> oblast hodnoceni (senzor = metody nad hodnotami D1-D6, provoz = D7)
TYPY = {"mimo_rozsah": "senzor", "spicka": "senzor", "zamrznuti": "senzor", "posun": "senzor",
        "drift": "senzor", "sum": "senzor", "vypadek": "provoz", "zpozdeni": "provoz"}
ODSTUP = pd.Timedelta("6h")
STEP = pd.Timedelta(seconds=SAMPLE_SECONDS)


def _duration(rng, kind):
    minutes = {"mimo_rozsah": lambda: rng.integers(1, 7) * SAMPLE_SECONDS / 60,
               "spicka": lambda: rng.integers(1, 4) * SAMPLE_SECONDS / 60,
               "zamrznuti": lambda: rng.uniform(15, 60),
               "posun": lambda: rng.uniform(60, 180),
               "drift": lambda: rng.uniform(360, 1440),
               "sum": lambda: rng.uniform(60, 180),
               "vypadek": lambda: rng.uniform(10, 60),
               "zpozdeni": lambda: rng.uniform(10, 60)}[kind]()
    return max(STEP, pd.Timedelta(minutes=float(minutes)).round("10s"))


def _allowed(pm, start, end, real_labels, placed):
    """Usek je pouzitelny, kdyz nezasahuje do znamych udalosti ani jinych vlozenych poruch a vsechny
    stanice v nem (+-1 h) maji aspon 90 % platnych PM2,5."""
    for lab in real_labels.itertuples():
        if start <= lab.do + ODSTUP and end >= lab.od - ODSTUP:
            return False
    for p in placed:
        if start <= p["do"] + ODSTUP and end >= p["od"] - ODSTUP:
            return False
    window = pm.loc[start - pd.Timedelta("1h"): end + pd.Timedelta("1h")]
    return len(window) > 0 and bool((window.notna().mean() >= 0.9).all())


def inject(samples: pd.DataFrame, pm: pd.DataFrame, real_labels: pd.DataFrame, cut: pd.Timestamp, seed: int, *, kinds=None):
    rng = np.random.default_rng(seed)
    stations = list(pm.columns)
    test = pm.loc[cut:]
    level = test.median()  # typicka uroven stanice v testu (ug/m3)
    first, last = cut + pd.Timedelta("3h"), pm.index[-1] - pd.Timedelta("6h")
    out = samples.copy()
    # Pandas 3 načítá čas z PostgreSQL v mikrosekundách. Náhodné zpoždění
    # má nanosekundovou přesnost, kterou musí pojmout i cílový sloupec.
    out["CreatedAt"] = out["CreatedAt"].dt.as_unit("ns")
    placed = []
    for kind in rng.permutation(list(TYPY if kinds is None else kinds)):
        duration = _duration(rng, kind)
        for _ in range(5000):
            start = (first + (last - duration - first) * rng.random()).floor("10s")
            end = start + duration - STEP
            if _allowed(pm, start, end, real_labels, placed):
                break
        else:
            raise RuntimeError(f"Nenalezen volny usek pro {kind} (seed {seed}).")
        station = stations[rng.integers(len(stations))]
        rows = (out.StationCode == station) & (out.MeasuredAt >= start) & (out.MeasuredAt <= end)
        valid = rows & out.Pm25.notna()
        old = out.loc[valid, "Pm25"].copy()
        n = int(valid.sum())
        if kind == "mimo_rozsah":
            magnitude = float(np.exp(rng.uniform(np.log(1100), np.log(25000))))
            new = pd.Series(magnitude, index=old.index)
        elif kind == "spicka":
            magnitude = float(max(30.0, rng.uniform(3, 10) * level[station]))
            new = old + magnitude
        elif kind == "zamrznuti":
            magnitude = float(old.iloc[0]) if n else np.nan
            new = pd.Series(magnitude, index=old.index)
        elif kind == "posun":
            magnitude = float(rng.uniform(0.2, 0.5) * level[station])
            new = old + magnitude
        elif kind == "drift":
            magnitude = float(rng.uniform(0.3, 1.0) * level[station])
            new = old + np.linspace(0, magnitude, n)
        elif kind == "sum":
            magnitude = float(rng.uniform(0.5, 1.5) * level[station])
            new = (old + rng.normal(0, magnitude, n)).clip(lower=0)
        elif kind == "vypadek":
            magnitude = duration.total_seconds() / 60
            out = out[~rows]
            new = None
        else:  # zpozdeni
            magnitude = float(rng.uniform(2, 30))
            out.loc[rows, "CreatedAt"] = out.loc[rows, "CreatedAt"] + pd.Timedelta(minutes=magnitude)
            new = None
        if new is not None:
            # PM1 se meni ve stejnem pomeru (porucha senzoru zasahne obe frakce)
            ratio = (new / old.where(old > 0)).fillna(1.0)
            out.loc[valid, "Pm25"] = new.to_numpy()
            out.loc[valid, "Pm1"] = (out.loc[valid, "Pm1"] * ratio).to_numpy()
        placed.append(dict(stanice=station, od=start, do=end, zdroj="SEMISYNTEZA", typ=kind, oblast=TYPY[kind],
                           seed=seed, velikost=round(magnitude, 3), uroven_stanice=round(float(level[station]), 3),
                           trvani_s=duration.total_seconds(), vzorku_zmeneno=n if new is not None else int(rows.sum())))
    labels = pd.DataFrame(placed).sort_values("od").reset_index(drop=True)
    return out.sort_values(["StationCode", "MeasuredAt"]).reset_index(drop=True), labels


def verify(original: pd.DataFrame, injected: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Kontrola, ze se v datech zmenilo presne to, co rika tabulka poruch."""
    rows = []
    for lab in labels.itertuples():
        def part(df):
            return df[(df.StationCode == lab.stanice) & (df.MeasuredAt >= lab.od) & (df.MeasuredAt <= lab.do)]
        a, b = part(original), part(injected)
        if lab.typ == "vypadek":
            ok = len(b) == 0 and len(a) > 0
            detail = f"{len(a)} -> {len(b)} vzorku"
        elif lab.typ == "zpozdeni":
            d = ((b.CreatedAt - b.MeasuredAt) - (a.CreatedAt - a.MeasuredAt).to_numpy()).dt.total_seconds()
            ok = bool(np.allclose(d, lab.velikost * 60, atol=1.0))  # velikost je zaokrouhlena na 0,001 min
            detail = f"pridano {d.median():.0f} s"
        else:
            diff = (b.Pm25.to_numpy() - a.Pm25.to_numpy())
            changed = int(np.nansum(np.abs(diff) > 1e-9))
            ok = changed > 0 or lab.typ == "zamrznuti"
            detail = f"zmeneno {changed}/{len(a)} vzorku, max |zmena| {np.nanmax(np.abs(diff)) if len(diff) else 0:.1f}"
        # mimo usek se data nesmi zmenit (u stejne stanice kontrola v okoli 1 h)
        around = lambda df: df[(df.StationCode == lab.stanice) & (((df.MeasuredAt >= lab.od - pd.Timedelta("1h")) & (df.MeasuredAt < lab.od))
                                                                   | ((df.MeasuredAt > lab.do) & (df.MeasuredAt <= lab.do + pd.Timedelta("1h"))))]
        x, y = around(original), around(injected)
        untouched = len(x) == len(y) and np.allclose(x.Pm25.fillna(-1).to_numpy(), y.Pm25.fillna(-1).to_numpy())
        rows.append(dict(typ=lab.typ, stanice=lab.stanice, ok=bool(ok), okoli_beze_zmeny=bool(untouched), detail=detail))
    return pd.DataFrame(rows)

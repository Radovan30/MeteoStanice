"""Srovnani delky okna pro D6 (Isolation Forest): 10 min, 1 min, klouzave 10 min s krokem 1 min,
10 min + priznaky z minutoveho meritka. Vsechny varianty z tychz 10s vzorku, stejny model (300 stromu,
pevny random_state), stejna treninkova a testovaci cast jako hodnotici model D6.

Srovnani pri stejnem poctu alarmu: prah kazde varianty se nastavi tak, aby na realnem testu (od 8. 12.)
vyslo dane mnozstvi alarmovych useku na stanici a den (navazujici nebo prekryvajici se oznacena okna = 1 usek).
Pri tomto prahu se pocita zachyceni 120 semisyntetickych senzorovych poruch (seedy 1-20, pravidlo noveho alarmu)
a zachyceni realnych senzorovych referenci v testu.

Ze slozky analysis:
  python okno_srovnani.py "C:\\cesta\\data_20.12.2026" vysledky_20261222_okno --from 2026-11-18T19:40:00
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from detekce.d3_mezi_stanicemi import d3_cross
from detekce.d6_isolation_forest import FEATURES, features
from detekce.data import OK, grid, load
from detekce.semisynteza import inject

TRAIN_END = pd.Timestamp("2026-12-07T20:00:00Z")   # konec uceni hodnoticiho modelu (bez 3h odstupu)
TEST_OD = pd.Timestamp("2026-12-07T23:00:00Z")
SENZ = ["mimo_rozsah", "spicka", "zamrznuti", "posun", "drift", "sum"]
RATES = [0.25, 0.5, 1.0, 2.0, 4.0]
VARIANTY = {"A_10min": "10 min (soucasny D6)", "B_1min": "1 min", "C_klouzave": "klouzave 10 min, krok 1 min",
            "D_10min_plus": "10 min + minutove priznaky"}


def grids(samples):
    def piv(col, ok_only):
        s = samples[samples["Sps30Status"].isin(OK)] if ok_only else samples
        w = s.pivot_table(index="MeasuredAt", columns="StationCode", values=col, aggfunc="mean").sort_index()
        full = pd.date_range(samples.MeasuredAt.min(), samples.MeasuredAt.max(), freq="10s", tz="UTC")
        return w.reindex(index=full, columns=sorted(samples.StationCode.unique()))
    pm25, pm1, size, rh = piv("Pm25", True), piv("Pm1", True), piv("TypicalParticleSize", True), piv("HumidityPercent", False)
    ratio = pm1 / pm25.where(pm25 > 0.5)
    return pm25, ratio, size, rh


def build(variant, samples, pm, resid):
    """Radky: index = zacatek okna (UTC), sloupce priznaky + stanice + konec."""
    if variant == "A_10min":
        f = features(samples, pm, resid); f["konec"] = f.index + pd.Timedelta("10min"); return f
    pm25, ratio, size, rh = grids(samples)
    frames = []
    if variant == "B_1min":
        for st in pm25.columns:
            f = pd.DataFrame({"log_pm25": np.log1p(pm25[st].resample("1min").mean()), "rozdil_od_ostatnich": resid[st],
                              "variabilita": np.log1p(pm25[st].resample("1min").std()), "rh": rh[st].resample("1min").mean(),
                              "pm1_pm25": ratio[st].resample("1min").median(), "velikost": size[st].resample("1min").median()}).dropna()
            f["stanice"] = st; f["konec"] = f.index + pd.Timedelta("1min"); frames.append(f)
    elif variant == "C_klouzave":
        for st in pm25.columns:
            r = lambda s: s.rolling(60, min_periods=2)
            g = pd.DataFrame({"log_pm25": np.log1p(r(pm25[st]).mean()), "variabilita": np.log1p(r(pm25[st]).std()),
                              "rh": r(rh[st]).mean(), "pm1_pm25": r(ratio[st]).median(), "velikost": r(size[st]).median()})
            g.index = g.index + pd.Timedelta("10s")                     # konec okna (vylucne)
            g = g[g.index == g.index.floor("1min")]
            g["rozdil_od_ostatnich"] = resid[st].rolling(10, min_periods=1).mean().shift(1).reindex(g.index)
            g = g.dropna(); g["stanice"] = st; g["konec"] = g.index; g.index = g.index - pd.Timedelta("10min")
            frames.append(g[FEATURES + ["stanice", "konec"]])
    elif variant == "D_10min_plus":
        base = features(samples, pm, resid)
        extra = []
        for st in pm25.columns:
            m1 = np.log1p(pm25[st].resample("1min").mean())
            e = pd.DataFrame({"max_skok_1min": m1.diff().abs().resample("10min").max(),
                              "max_odchylka_1min": resid[st].abs().resample("10min").max()})
            e["stanice"] = st; extra.append(e)
        extra = pd.concat(extra).reset_index(names="od").set_index(["stanice", "od"])
        f = base.reset_index(names="od").set_index(["stanice", "od"]).join(extra).dropna().reset_index("stanice")
        f["konec"] = f.index + pd.Timedelta("10min"); return f
    return pd.concat(frames)


def cols(variant):
    return FEATURES + (["max_skok_1min", "max_odchylka_1min"] if variant == "D_10min_plus" else [])


def segments_per_day(df, flag, days):
    n = 0
    for _, g in df[flag].groupby("stanice"):
        start = g.index.to_numpy(); end = g["konec"].to_numpy()
        order = np.argsort(start); start, end = start[order], end[order]
        run_end = np.maximum.accumulate(end)
        n += 1 + int((start[1:] > run_end[:-1]).sum()) if len(start) else 0
    return n / days


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--from", dest="date_from"); ap.add_argument("--to", dest="date_to")
    args = ap.parse_args()
    (args.out / "Tabulky").mkdir(parents=True, exist_ok=True)
    samples, _, labels = load(args.folder, args.date_from, args.date_to)
    pm = grid(samples, "Pm25"); _, resid, _ = d3_cross(pm)
    sensor = labels[(labels.oblast == "senzor") & (labels["do"] >= TEST_OD)]
    models, base, info = {}, {}, {}
    for v in VARIANTY:
        t0 = time.time()
        f = build(v, samples, pm, resid)
        tr = f[f["konec"] <= TRAIN_END]
        m = IsolationForest(n_estimators=300, contamination=0.005, random_state=20261203).fit(tr[cols(v)])
        f["skore"] = -m.score_samples(f[cols(v)])
        models[v], base[v] = m, f
        info[v] = dict(radku=len(f), uceni=len(tr), test=int((f.index >= TEST_OD).sum()), cas_s=round(time.time() - t0, 1))
        print(v, info[v], flush=True)
    # prahy pro dane mnozstvi alarmu na realnem testu
    thr = {}
    for v, f in base.items():
        test = f[f.index >= TEST_OD]
        days = (f["konec"].max() - TEST_OD).total_seconds() / 86400 * test.stanice.nunique()
        cand = np.unique(np.quantile(test.skore, np.linspace(0.90, 0.99999, 400)))
        rates = np.array([segments_per_day(test, test.skore > c, days) for c in cand])
        thr[v] = {r: float(cand[np.argmax(rates <= r)]) if (rates <= r).any() else float(cand[-1]) for r in RATES}
        thr[v]["_rates"] = {r: float(rates[np.argmax(rates <= r)]) for r in RATES}
        info[v]["stanice_dni_test"] = round(days, 2)
    # realne senzorove reference v testu
    real = []
    for v, f in base.items():
        for r in RATES:
            t = thr[v][r]; hit = 0
            for ref in sensor.itertuples():
                w = f[(f.stanice == ref.stanice) & (f["konec"] > ref.od) & (f.index < ref.do)]
                hit += int((w.skore > t).any())
            real.append(dict(varianta=v, alarmy_na_stanici_den=r, skutecne=thr[v]["_rates"][r], prah=t,
                             realne_zachyceno=hit, realnych=len(sensor)))
    pd.DataFrame(real).to_csv(args.out / "Tabulky" / "realne_reference.csv", index=False)
    # semisyntetika
    keyed = {v: f.reset_index(names="od").set_index(["stanice", "od"])["skore"] for v, f in base.items()}
    rows = []
    for seed in range(1, 21):
        inj, fl = inject(samples, pm, labels, TEST_OD, seed)
        pm_i = grid(inj, "Pm25"); _, resid_i, _ = d3_cross(pm_i)
        for v in VARIANTY:
            f = build(v, inj, pm_i, resid_i); f["skore"] = -models[v].score_samples(f[cols(v)])
            for row in fl[fl.typ.isin(SENZ)].itertuples():
                w = f[(f.stanice == row.stanice) & (f["konec"] > row.od) & (f.index <= row.do)]
                b = keyed[v].reindex(list(zip([row.stanice] * len(w), w.index))).to_numpy()
                s = w.skore.to_numpy()
                for r in RATES:
                    t = thr[v][r]
                    rows.append(dict(varianta=v, seed=seed, typ=row.typ, alarmy_na_stanici_den=r,
                                     zachyceno=bool(((s > t) & ~(b > t)).any())))
        print("seed", seed, flush=True)
    semi = pd.DataFrame(rows)
    semi.groupby(["varianta", "alarmy_na_stanici_den", "typ"]).zachyceno.sum().unstack("typ").assign(
        celkem=lambda d: d.sum(axis=1)).to_csv(args.out / "Tabulky" / "zachyceni_podle_okna.csv")
    (args.out / "vysledky.json").write_text(json.dumps({"varianty": VARIANTY, "info": info,
        "prahy": {v: {str(k): x for k, x in d.items()} for v, d in thr.items()}}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(pd.read_csv(args.out / "Tabulky" / "zachyceni_podle_okna.csv").to_string())
    print(pd.DataFrame(real).to_string())


if __name__ == "__main__":
    main()

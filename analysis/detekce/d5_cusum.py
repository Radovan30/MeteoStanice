"""D5 CUSUM: oboustranny CUSUM hodinovych medianu log-pomeru stanice proti medianu ostatnich stanic
po odecteni vztahu na koncentraci odhadnuteho z treninkove (chronologicky prvni) casti dat.
Hleda drift a trvalou zmenu urovne jedne stanice; vysledkem neni segment, ale prubeh C+ a C-.

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d5_cusum <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D5_cusum.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import PARAMS


def d5_cusum(pm: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """CUSUM hodinovych medianu log-pomeru stanice proti medianu OSTATNICH stanic.
    Pomer stanic zavisi na koncentraci (ruzna odezva senzoru), proto se od nej nejdriv odecte ocekavany
    log-pomer jako funkce koncentrace, odhadnuty jen z treninkove (chronologicky prvni) casti dat
    po pasmech koncentrace. CUSUM pak hleda zmenu mimo tento vztah (drift, posun urovne)."""
    hourly_r, hourly_c = {}, {}
    for station in pm.columns:
        others = pd.Series(np.median(pm.drop(columns=station).to_numpy(), axis=1), index=pm.index)
        hourly_r[station] = np.log((pm[station] + 1) / (others + 1)).resample("1h").median()
        hourly_c[station] = np.log1p(others).resample("1h").median()
    r, c = pd.DataFrame(hourly_r), pd.DataFrame(hourly_c)
    train_end = r.index[0] + (r.index[-1] - r.index[0]) * PARAMS["cusum_trenink_podil"]
    training = c.loc[c.index < train_end].to_numpy()
    lo, hi = np.nanmin(training), np.nanmax(training)
    edges = np.linspace(lo, hi if hi > lo else lo + 1, 9)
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
        alarms = [t for t, u, d in zip(r.index, up_v, down_v) if t >= train_end and pd.notna(resid[t]) and (u > PARAMS["cusum_h"] or -d > PARAMS["cusum_h"])]
        cusum[station + "_alarm"] = r.index.isin(alarms)
        active = set(alarms)
        starts = sum(t - pd.Timedelta("1h") not in active for t in alarms)
        valid = int(resid[r.index >= train_end].notna().sum())
        stats_out[station] = {"konec_treninku_utc": f"{train_end:%Y-%m-%d %H:%M}", "rozptyl_treninku_MAD": sd,
                              "prvni_alarm_v_testu_utc": f"{alarms[0]:%Y-%m-%d %H:%M}" if alarms else None,
                              "hodin_v_alarmu_v_testu": len(alarms),
                              "zacatku_alarmu": starts, "platnych_hodin": valid,
                              "procento_hodin_v_alarmu": 100 * len(alarms) / valid if valid else None,
                              "koncentrace_mimo_rozsah_treninku_hodin": int((c[station][r.index >= train_end]
                                                                           > train["c"].max()).sum())}
    return pd.DataFrame(cusum, index=r.index), stats_out


def drift_onsets(cusum, labels):
    """Only a new alarm after drift onset counts, not a persistent high level."""
    rows = []
    for lab in labels[labels.typ == "drift"].itertuples():
        active = cusum[lab.stanice + "_alarm"]
        starts = active & ~active.shift(fill_value=False)
        # A median for the full hour is available only at its end.
        times = starts.index[starts] + pd.Timedelta("1h")
        hit = times[(times >= lab.od) & (times <= lab.do)]
        rows.append(dict(stanice=lab.stanice, od=lab.od, do=lab.do,
                         novy_alarm=bool(len(hit)), prvni_alarm=hit.min(),
                         posun_s=(hit.min() - lab.od).total_seconds() if len(hit) else np.nan))
    return pd.DataFrame(rows)


from . import samostatne


def main() -> None:
    args, samples, labels, pm = samostatne.prepare("D5 CUSUM")
    cusum, stats = d5_cusum(pm)
    cusum.round(3).to_csv(args.out / "cusum_hodinove.csv")
    samostatne.write_json(args.out / "cusum.json", {"parametry": {k: v for k, v in PARAMS.items() if k.startswith("cusum")},
                                                   "stanice": stats})
    for station, s in stats.items():
        print(station, s)
    print(f"Hotovo: {args.out}")


if __name__ == "__main__":
    main()

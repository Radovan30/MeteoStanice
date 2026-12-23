"""D6 Isolation Forest (strojove uceni bez ucitele) nad 10min priznaky: uroven PM2,5, odchylka od
ostatnich stanic, variabilita, relativni vlhkost, pomer PM1/PM2,5, typicka velikost castic.
Model se uci jen na chronologicky prvni casti dat (PARAMS["iforest_trenink"]); predpokladany podil
anomalii PARAMS["iforest_podil"]; pevny random_state => opakovatelny vysledek.
Model se neuklada: pri kazdem behu se natrenuje znovu ze stejnych dat se stejnym vysledkem.

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d6_isolation_forest <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D6_isolation_forest.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import PARAMS, SAMPLE_SECONDS


def partition(index):
    cut = (index.min() + (index.max() - index.min()) * PARAMS["iforest_trenink"]).ceil("10min")
    margin = pd.Timedelta(PARAMS["mezi_stanicemi_zaklad"]) / 2
    train = index + pd.Timedelta("10min") <= cut - margin
    if not train.any():
        raise ValueError("Prilis kratka rada pro trenink D6 s ochrannym odstupem.")
    return np.where(train, "trenink", np.where(index < cut, "odstup", "test"))


FEATURES = ["log_pm25", "rozdil_od_ostatnich", "variabilita", "rh", "pm1_pm25", "velikost"]


def features(samples: pd.DataFrame, pm: pd.DataFrame, resid: pd.DataFrame) -> pd.DataFrame:
    """10min priznaky vsech stanic (sloupce FEATURES + 'stanice'); intervaly s chybejicim priznakem vynechany."""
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
    return pd.concat(frames)


def new_model():
    from sklearn.ensemble import IsolationForest
    return IsolationForest(n_estimators=300, contamination=PARAMS["iforest_podil"], random_state=20261203)


def d6_iforest(samples: pd.DataFrame, pm: pd.DataFrame, resid: pd.DataFrame) -> pd.DataFrame:
    data = features(samples, pm, resid)
    X = data[FEATURES]
    data["cast"] = partition(data.index)
    model = new_model()
    model.fit(X[data["cast"] == "trenink"])
    data["skore"] = -model.score_samples(X)
    data["anomalie"] = model.predict(X) == -1
    return data


def iforest_segments(data: pd.DataFrame) -> pd.DataFrame:
    """Oznacene 10min intervaly jako segmenty (stejne sloupce jako u ostatnich detektoru)."""
    if_seg = data[data["anomalie"]].reset_index().rename(columns={"index": "od"})
    return pd.DataFrame({"stanice": if_seg["stanice"], "metoda": "D6 Isolation Forest", "od": if_seg["od"],
                         "do": if_seg["od"] + pd.Timedelta(seconds=600-SAMPLE_SECONDS), "trvani_s": 600.0,
                         "max_hodnota": np.expm1(if_seg["log_pm25"])})


from . import samostatne


def main() -> None:
    from .d3_mezi_stanicemi import log_ratio

    args, samples, labels, pm = samostatne.prepare("D6 Isolation Forest")
    resid, _ = log_ratio(pm)
    data = d6_iforest(samples, pm, resid)
    data.assign(cas=data.index.tz_convert(samostatne.LOCAL_TZ).strftime("%Y-%m-%d %H:%M")).round(4).to_csv(
        args.out / "isolation_forest_10min.csv", index=False)
    samostatne.finish(args, iforest_segments(data), labels, pm, "D6 Isolation Forest")


if __name__ == "__main__":
    main()
